# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Write normalised extractions into a single Relate file (case.rl) and enrich it."""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import relate

from .payment_refs import as_text
from .private import refuse_locked
from .schema import DDL, EVENT_KINDS, PHYSICAL_ROLES, PIPELINE_PROPS, RELATION_TYPES, RULE_VALUES, SCHEMA_VERSION, label_for_id


def connect(path: str | Path, read_only: bool = False):
    refuse_locked(path)
    return relate.connect(str(path), read_only=read_only)       # a new file is made readable by its owner only


def q(db, cypher: str, params: dict | None = None) -> list[dict]:
    return db.execute(cypher, params or {}).data()


@contextmanager
def transaction(db):
    """Every write inside the block lands in the case file together, or none does.

    Relate 1.5 (checked in reports/audit/g0/tx_probe*.py): with autocommit off, the same connection
    reads its own uncommitted writes; rollback() discards them; after a failed statement only
    rollback() is accepted; closing without commit discards them too. A failure anywhere in the block
    is re-raised after the rollback, so the caller still sees it."""
    db.autocommit = False
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.autocommit = True


# --- version of the case file ---
class NewerCase(RuntimeError):
    """The case file was made by a newer version; writing to it could lose what this one does not know."""


def schema_version(db) -> int:
    rows = q(db, "MATCH (m:CaseMeta {id: 'meta'}) RETURN m.schema_version AS v")
    return int(rows[0]["v"]) if rows and rows[0]["v"] is not None else 1


def require_known_schema(db) -> None:
    v = schema_version(db)
    if v > SCHEMA_VERSION:
        raise NewerCase(f"this case file has layout version {v}, this program knows up to {SCHEMA_VERSION}: "
                        "it can be read but not changed. Update the program first.")


def mark_schema(db) -> None:
    db.execute("MERGE (m:CaseMeta {id: 'meta'}) SET m.schema_version = $v", {"v": SCHEMA_VERSION})


# --- read-only questions (Ask the case, the Cypher box) ---
WRITE_PATTERN = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD|CALL\s+db\.|FOREACH|INSERT)\b", re.I)
QUERY_TIMEOUT_S = 10.0
QUERY_MAX_ROWS = 200
HELD_BACK_NOTE = ("The answer reads items held back for review (:Quarantine): facts a model proposed that their "
                  "documents do not support. They are not evidence.")


def read_query(path, cypher: str, params: dict | None = None, timeout_s: float = QUERY_TIMEOUT_S,
               max_rows: int = QUERY_MAX_ROWS) -> dict:
    """Run a query that must not change the case: refused if it contains a write clause, run on a
    read-only connection with a time budget, at most `max_rows` rows returned.
    Returns {rows, truncated, reads_held_back}."""
    if WRITE_PATTERN.search(cypher):
        raise ValueError(f"Refusing non read-only query: {cypher}")
    db = connect(path, read_only=True)
    try:
        db.statement_timeout = timeout_s
        rows = q(db, cypher, params)
    finally:
        db.close()
    return {"rows": rows[:max_rows], "truncated": len(rows) > max_rows,
            "reads_held_back": bool(re.search(r"\bQuarantine\b", cypher))}


def _iso_date(v) -> bool:
    try:
        datetime.strptime(str(v), "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _clean_props(d: dict, own: frozenset = frozenset()) -> dict:
    """Relate properties must be scalars or lists of scalars. Names the writer sets itself (`own`)
    are left out: normalise() has already dropped them from model output with a warning. The result
    goes into the query as one map parameter (SET n += $props), so no property name from a model
    ever becomes query text."""
    out = {}
    for k, v in (d or {}).items():
        if k in own or v is None or isinstance(v, dict):
            continue
        if isinstance(v, list):
            v = [x for x in v if isinstance(x, (str, int, float, bool))]
        out[k] = v
    return out


def init_schema(db) -> None:
    """Every statement says IF NOT EXISTS, so running this again is a no-op. Any error is real (a
    statement Relate does not accept, an old case file whose data breaks a constraint) and is raised:
    the case must not be built on a schema that silently failed."""
    for stmt in DDL:
        db.execute(stmt)


def write_locations(db, gaz: dict) -> None:
    rows = [{"id": l["id"], "name": l["name"], "city": l.get("city"), "lat": l.get("lat"), "lon": l.get("lon"),
             "access_controlled": bool(l.get("access_controlled")), "aliases": l.get("aliases", [])}
            for l in gaz["locations"]]
    db.execute("""
        UNWIND $rows AS r
        MERGE (l:Location {id: r.id})
        SET l.name = r.name, l.city = r.city, l.lat = r.lat, l.lon = r.lon,
            l.access_controlled = r.access_controlled, l.aliases = r.aliases, l.kind = 'site'
    """, {"rows": rows})


LEDGER_BATCH = 256


def _chunks(rows, size=LEDGER_BATCH):
    for i in range(0, len(rows), size):
        yield rows[i:i + size]


def write_entities(db, registry_entities: dict, *, batch_accounts=False) -> None:
    by_label = defaultdict(list)
    by_hand = {r["id"] for label in ("Person", "Organization") for r in q(db, f"MATCH (n:{label}) WHERE n.by_hand IS NOT NULL RETURN n.id AS id")}
    for e in registry_entities.values():
        label = label_for_id(e["id"])
        if label is None:
            continue
        props = _clean_props(e.get("props", {}), PIPELINE_PROPS["entity"] | (set(RULE_VALUES) if e["id"] in by_hand else set()))
        if not _iso_date(props.get("registered_on")):
            props.pop("registered_on", None)       # date() below must not fail on 'YYYY-MM-DD' or 'unknown'
        by_label[label].append({"id": e["id"], "name": e.get("name") or e["id"],
                                "aliases": e.get("aliases", []), "props": props})
    for label, rows in by_label.items():
        # The structured format only creates simple account entities. Preserve the
        # general writer for entities with properties or other labels.
        if batch_accounts and label == "Account" and all(not r["props"] and not r["aliases"] for r in rows):
            for chunk in _chunks(rows):
                db.execute("UNWIND $rows AS row MERGE (n:Account {id: row.id}) "
                           "SET n.name = coalesce(n.name, row.name), n.aliases = row.aliases",
                           {"rows": [{"id": r["id"], "name": r["name"], "aliases": r["aliases"]} for r in chunk]})
            continue
        # props go in as one map parameter: no property name becomes query text
        for r in rows:
            db.execute(f"MERGE (n:{label} {{id: $id}}) SET n += $props, n.name = coalesce(n.name, $name), "
                       f"n.aliases = $aliases", r)
    # typed conversions
    db.execute("MATCH (o:Organization) WHERE o.registered_on IS NOT NULL AND o.registered_on <> '' "
               "SET o.registered_on = date(toString(o.registered_on))")
    db.execute("MATCH (p:Person) WHERE p.approval_limit_usd IS NOT NULL "
               "SET p.approval_limit_usd = toFloat(p.approval_limit_usd)")
    db.execute("MATCH (p:Person) WHERE p.approval_limit IS NOT NULL SET p.approval_limit = toFloat(p.approval_limit)")
    db.execute("MATCH (l:Location) WHERE l.id STARTS WITH 'flight:' "
               "SET l.kind = 'aircraft', l.name = 'flight ' + toUpper(substring(l.id, 7))")


def _ensure_nodes(db, ids: set[str]) -> None:
    by_label = defaultdict(list)
    for i in ids:
        if i and label_for_id(i):
            by_label[label_for_id(i)].append(i)
    for label, rows in by_label.items():
        db.execute(f"UNWIND $ids AS i MERGE (n:{label} {{id: i}}) ON CREATE SET n.name = i", {"ids": rows})
    db.execute("MATCH (l:Location) WHERE l.id STARTS WITH 'flight:' "
               "SET l.kind = 'aircraft', l.name = 'flight ' + toUpper(substring(l.id, 7))")


REPO_ROOT = Path(__file__).resolve().parent.parent


def portable_path(path: Path) -> str:
    """Path relative to the repo (case_files/...), not absolute."""
    try:
        return Path(path).resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return Path(path).name


def write_document(db, doc_id: str, path: Path, text: str, norm: dict, extraction: str = "",
                   provenance: dict | None = None) -> None:
    """`extraction` says where the facts came from: 'llm:<model>', 'cache', or 'reference'
    (written with the demo case and stored with it; not a live model run). `norm` must come from
    extract.normalise(): it is validated first, nothing is defaulted."""
    from .extract import validate_normalised
    validate_normalised(norm)
    prov = provenance or {}
    sha = hashlib.sha256(text.encode()).hexdigest()
    db.execute("""
        MERGE (d:Document {id: $id})
        SET d.path = $path, d.title = $title, d.doc_type = $doc_type, d.sha256 = $sha,
            d.lines = $lines, d.text = $text, d.extraction = $extraction,
            d.file_sha256 = $file_sha, d.parser = $parser, d.model = $model, d.prompt_sha256 = $prompt,
            d.extracted_at = $extracted_at, d.page_starts = $page_starts, d.unread_lines = $unread,
            d.read_as = $read_as, d.scan_doubts = $doubts
    """, {"id": doc_id, "path": portable_path(path), "title": norm["title"], "doc_type": norm["doc_type"],
          "sha": sha, "lines": len(text.splitlines()), "text": text, "extraction": extraction,
          "file_sha": prov.get("file_sha256"), "parser": prov.get("parser"), "model": prov.get("model"),
          "prompt": prov.get("prompt_sha256"), "extracted_at": prov.get("extracted_at"),
          "page_starts": prov.get("page_starts"), "unread": norm.get("unread") or None,
          "read_as": [f"{a} = {b}" for a, b in norm.get("read_as") or ()] or None, "doubts": norm.get("doubts")})
    write_facts(db, doc_id, norm, extraction)


def write_facts(db, doc_id: str, norm: dict, extraction: str = "") -> None:
    """The facts of a document that is in the case: what a reader found when it was added, or a person later (by_hand.py)."""
    # mentions
    mentioned = {e["id"] for e in norm["entities"]}
    _ensure_nodes(db, mentioned)
    for label in {label_for_id(i) for i in mentioned if label_for_id(i)}:
        ids = [i for i in mentioned if label_for_id(i) == label]
        db.execute(f"UNWIND $ids AS i MATCH (n:{label} {{id: i}}), (d:Document {{id: $doc}}) "
                   f"MERGE (n)-[:MENTIONED_IN]->(d)", {"ids": ids, "doc": doc_id})

    # relations with provenance; a fact the document does not support goes to the review zone
    for r in norm["relations"]:
        if not r["admissible"]:
            write_quarantine(db, doc_id, "relation", r["type"], r.get("quote"), r.get("line"),
                             r.get("quarantine") or ["quote not found in the document"],
                             f"{r.get('from')} -> {r.get('to')}", r.get("field_status"))
            continue
        fl, tl = label_for_id(r["from"]), label_for_id(r["to"])
        if not fl or not tl:
            continue
        _ensure_nodes(db, {r["from"], r["to"]})
        if r["type"] not in RELATION_TYPES:          # the type is query text; normalise() admits no other
            raise ValueError(f"relation type {r['type']!r} is not in schema.RELATION_TYPES")
        params = {"a": r["from"], "b": r["to"], "doc": doc_id, "quote": r.get("quote") or "",
                  "line": r.get("line"), "grounded": bool(r.get("grounded")),
                  "fs": _status_json(r.get("field_status")), "by": r.get("entered_by"),
                  "props": _clean_props(r.get("props", {}), PIPELINE_PROPS["relation"])}
        db.execute(f"MATCH (a:{fl} {{id: $a}}), (b:{tl} {{id: $b}}) "
                   f"MERGE (a)-[rel:{r['type']} {{doc: $doc}}]->(b) "
                   f"SET rel += $props, rel.quote = $quote, rel.line = $line, rel.grounded = $grounded, "
                   f"rel.field_status_json = $fs, rel.entered_by = $by, rel.admissible = true", params)

    # rows an exact reader recognised but could not take as a booked transfer: shown, never used
    for h in norm.get("held") or []:
        write_quarantine(db, doc_id, "event", h["kind"], h["quote"], h["line"], [h["reason"]], h.get("account") or f"line {h['line']}")

    # A narrow, validated fast path. General extraction and quarantine keep the
    # original writer. This mode never admits an additional fact.
    if extraction == "structured:alibi-ledger-v1" and not norm["relations"] and all(
            _simple_ledger_event(ev) for ev in norm["events"]):
        _write_ledger_events(db, doc_id, norm["events"])
        return
    # events: only admissible ones become :Event nodes (admissible = true), the only label the rules read
    for ev in norm["events"]:
        if ev["admissible"]:
            write_event(db, doc_id, ev)
        else:
            write_quarantine(db, doc_id, "event", ev["kind"], ev.get("quote"), ev.get("line"),
                             ev.get("quarantine") or ["quote not found in the document"],
                             f"{ev['at']} {ev.get('summary') or ''}".strip(), ev.get("field_status"))


def forget_document(db, doc_id: str) -> dict:
    """Remove what an earlier version of a document contributed, before its new version is written.

    Events sourced only from this document are deleted, with what was derived from them (PAID edges,
    on-site intervals); an event another document also records only loses this source. Relations,
    review-zone records and mentions from this document go too. The old SHA-256 is kept in
    d.previous_sha256 as the document's history."""
    gone = q(db, """MATCH (e:Event)-[:SOURCED_FROM]->(:Document {id: $d})
                    WHERE NOT EXISTS { (e)-[:SOURCED_FROM]->(o:Document) WHERE o.id <> $d }
                    RETURN collect(e.id) AS ids""", {"d": doc_id})[0]["ids"]
    by_hand = q(db, """MATCH (:Event)-[s:SOURCED_FROM]->(:Document {id: $d}) WHERE s.entered_by IS NOT NULL RETURN count(s) AS n""", {"d": doc_id})[0]["n"] \
        + q(db, "MATCH ()-[r]->() WHERE r.doc = $d AND r.entered_by IS NOT NULL RETURN count(r) AS n", {"d": doc_id})[0]["n"]
    _delete_events(db, gone)
    db.execute("MATCH (:Event)-[s:SOURCED_FROM]->(:Document {id: $d}) DELETE s", {"d": doc_id})
    rels = q(db, "MATCH ()-[r]->() WHERE r.doc = $d RETURN count(r) AS n", {"d": doc_id})[0]["n"]
    db.execute("MATCH ()-[r]->() WHERE r.doc = $d DELETE r", {"d": doc_id})
    held = q(db, "MATCH (x:Quarantine {doc: $d}) RETURN count(x) AS n", {"d": doc_id})[0]["n"]
    db.execute("MATCH (x:Quarantine {doc: $d}) DELETE x", {"d": doc_id})
    db.execute("MATCH ()-[m:MENTIONED_IN]->(:Document {id: $d}) DELETE m", {"d": doc_id})
    db.execute("MATCH (d:Document {id: $d}) SET d.previous_sha256 = coalesce(d.previous_sha256, []) + [d.sha256], d.read_by_hand = NULL",
               {"d": doc_id})
    return {"events": len(gone), "relations": rels, "quarantine": held, **({"by_hand": by_hand} if by_hand else {})}


def _delete_events(db, ids: list[str]) -> None:
    """Events with what was derived from them: PAID edges and on-site intervals."""
    db.execute("MATCH (:Account)-[p:PAID]->(:Account) WHERE p.event_id IN $ids DELETE p", {"ids": ids})
    db.execute("MATCH (s:Event)-[:DERIVED_FROM]->(e:Event) WHERE e.id IN $ids DETACH DELETE s", {"ids": ids})
    db.execute("MATCH (e:Event) WHERE e.id IN $ids DETACH DELETE e", {"ids": ids})


def facts_of_line(db, doc_id: str, line: int) -> list[dict]:
    """The events and relations read from one line of a document: {item, id, kind, text, quote, shared}. `shared`: another
    document records the same event, e.g. the other bank's statement of one payment."""
    events = q(db, """MATCH (e:Event)-[s:SOURCED_FROM]->(:Document {id: $d}) WHERE s.line = $line
                      RETURN 'event' AS item, e.id AS id, e.kind AS kind, toString(e.at) + ' ' + coalesce(e.summary, '') AS text, s.quote AS quote,
                             EXISTS { (e)-[:SOURCED_FROM]->(o:Document) WHERE o.id <> $d } AS shared ORDER BY id""", {"d": doc_id, "line": line})
    return events + q(db, """MATCH (a)-[r]->(b) WHERE type(r) IN $types AND r.doc = $d AND r.line = $line
                             RETURN 'relation' AS item, NULL AS id, type(r) AS kind, a.id + ' -> ' + b.id AS text, r.quote AS quote, false AS shared
                             ORDER BY kind, text""", {"d": doc_id, "line": line, "types": sorted(RELATION_TYPES)})


def set_aside(db, doc_id: str, line: int, reason: str) -> int:
    """A person found wrong what was read from this line: it goes to the review zone, with the reason, and no rule uses it.
    An event that another document records too only loses this source."""
    facts = facts_of_line(db, doc_id, line)
    for x in facts:
        write_quarantine(db, doc_id, x["item"], x["kind"], x["quote"], line, [reason], x["text"].strip())
    _delete_events(db, [x["id"] for x in facts if x["item"] == "event" and not x["shared"]])
    db.execute("MATCH (:Event)-[s:SOURCED_FROM]->(:Document {id: $d}) WHERE s.line = $line DELETE s", {"d": doc_id, "line": line})
    db.execute("MATCH ()-[r]->() WHERE type(r) IN $types AND r.doc = $d AND r.line = $line DELETE r", {"d": doc_id, "line": line, "types": sorted(RELATION_TYPES)})
    return len(facts)


def write_values(db, values: list[dict], note: str) -> None:
    """Values of a person or a company that somebody entered by hand (an approval limit, a day of registration), in place of
    what was read before. `note` says who and from where; the rules that use such a value print it."""
    for v in values:
        value = v["value"]
        db.execute(f"MATCH (n:{label_for_id(v['id'])} {{id: $id}}) SET n += $props, n.by_hand = $note",
                   {"id": v["id"], "note": note, "props": {v["key"]: value}})
    if any(v["key"] == "registered_on" for v in values):
        db.execute("MATCH (o:Organization) WHERE o.registered_on IS NOT NULL SET o.registered_on = date(toString(o.registered_on))")


def settle_line(db, doc_id: str, line: int, by: str, note: str) -> None:
    """A person has read this line: it leaves the list of lines to read, and what was held on it is marked as dealt with."""
    db.execute("""MATCH (d:Document {id: $d})
                  WITH d, [n IN coalesce(d.unread_lines, []) WHERE n <> $line] AS rest
                  SET d.unread_lines = CASE WHEN size(rest) > 0 THEN rest END,
                      d.read_by_hand = [n IN coalesce(d.read_by_hand, []) WHERE n <> $line] + [$line]""", {"d": doc_id, "line": line})
    db.execute("MATCH (x:Quarantine {doc: $d, line: $line}) SET x.settled_by = $by, x.settled_note = $note",
               {"d": doc_id, "line": line, "by": by, "note": note or None})


def settle_holders(db) -> None:
    """A note that no document says whose an account is (unread.without_holder) is dealt with once a document, or a person,
    says it; and is open again if that document has been taken out of the case."""
    for x in q(db, """MATCH (x:Quarantine {kind: 'HOLDS'}) WHERE x.detail STARTS WITH 'acct:'
                      OPTIONAL MATCH ()-[r:HOLDS {admissible: true}]->(a:Account {id: x.detail})
                      RETURN x.id AS id, x.settled_by AS by, min(r.doc) AS doc"""):
        by = f"document {x['doc']}" if x["doc"] else None
        if (x["by"] is None or x["by"].startswith("document ")) and by != x["by"]:
            db.execute("MATCH (x:Quarantine {id: $id}) SET x.settled_by = $by", {"id": x["id"], "by": by})


def _status_json(fs: dict | None) -> str | None:
    return json.dumps(fs, sort_keys=True) if fs else None


def write_quarantine(db, doc_id: str, item: str, kind: str, quote, line, reasons: list[str], detail: str,
                     field_status: dict | None = None) -> None:
    """Review zone: what a model proposed but the document does not support. Kept for the investigator
    to look at; it has no edges to people, places or accounts, so no rule can use it. `field_status`
    says which fields failed their check (None for items moved here by the rules' guard)."""
    qid = "q:" + hashlib.sha1(f"{doc_id}|{item}|{kind}|{detail}|{quote}".encode()).hexdigest()[:12]
    db.execute("""
        MERGE (x:Quarantine {id: $id})
        SET x.item = $item, x.kind = $kind, x.quote = $quote, x.line = $line, x.reasons = $reasons,
            x.detail = $detail, x.doc = $doc, x.field_status_json = $fs
    """, {"id": qid, "item": item, "kind": kind, "quote": quote or "", "line": line, "reasons": list(reasons),
          "detail": detail, "doc": doc_id, "fs": _status_json(field_status)})


def _event_params(doc_id: str, ev: dict) -> dict:
    physical, scope = EVENT_KINDS.get(ev["kind"], (False, None))
    return {"id": ev["id"], "kind": ev["kind"], "at": ev["at"], "end_at": ev.get("end_at"),
            "basis": ev["basis"], "summary": ev.get("summary", ""), "prec": ev.get("precision_min", 0),
            "topic": ev.get("topic"), "physical": physical, "scope": scope,
            "amount": float(ev["amount"]) if ev.get("amount") is not None else None,
            "currency": ev.get("currency"), "grounded": bool(ev.get("grounded")),
            "unverified": list(ev.get("unverified") or []), "review": ev.get("review"),
            "doc": doc_id, "quote": ev.get("quote", ""), "line": ev.get("line"),
            "reference": as_text(ev.get("references")), "fs": _status_json(ev.get("field_status")),
            "bounds": True if ev.get("day_bounds") else None, "by": ev.get("entered_by")}


_EVENT_WRITE = """
        MERGE (e:Event {id: $id})
        ON CREATE SET e.kind = $kind, e.at = datetime($at), e.basis = $basis, e.summary = $summary,
                      e.precision_min = $prec, e.topic = $topic, e.physical = $physical,
                      e.interval_scope = $scope, e.amount = $amount, e.currency = $currency,
                      e.derived = false, e.grounded = $grounded, e.unverified = $unverified, e.review = $review,
                      e.day_bounds = $bounds
        SET e.admissible = true,
            e.end_at = CASE WHEN $end_at IS NULL THEN e.end_at ELSE datetime($end_at) END,
            e.grounded = (e.grounded OR $grounded),
            e.review = coalesce(e.review, $review)
        WITH e
        MATCH (d:Document {id: $doc})
        MERGE (e)-[s:SOURCED_FROM]->(d)
        SET s.quote = $quote, s.line = $line, s.grounded = $grounded, s.admissible = true,
            s.field_status_json = $fs, s.reference = $reference, s.entered_by = $by
    """


# Generate the batch statement from the same fixed source as the row writer.
# Parameters become fields of a bound row, not interpolated user text.
_BATCH_EVENT_WRITE = ("UNWIND $rows AS row\n" +
                      re.sub(r"\$([a-z_]+)", r"row.\1", _EVENT_WRITE).replace("WITH e\n", "WITH e, row\n"))


def _simple_ledger_event(ev: dict) -> bool:
    return (ev["admissible"] and ev["grounded"] and ev["kind"] == "PAYMENT" and ev["basis"] == "record"
            and label_for_id(ev.get("from_account") or "") == "Account"
            and label_for_id(ev.get("to_account") or "") == "Account"
            and not any(ev.get(k) for k in ("participants", "devices", "location", "file", "contract", "claimant", "denies")))


def _write_ledger_events(db, doc_id: str, events: list[dict]) -> None:
    """Bounded batches of already-normalized payments; same source and event properties."""
    if not all(_simple_ledger_event(ev) for ev in events):
        raise ValueError("Batch writer requires admitted structured payments")
    for chunk in _chunks(events):
        # Ensure the same endpoint nodes as the row writer. No extra facts.
        _ensure_nodes(db, {ev[k] for ev in chunk for k in ("from_account", "to_account")})
        rows = [_event_params(doc_id, ev) for ev in chunk]
        db.execute(_BATCH_EVENT_WRITE, {"rows": rows})
        links = [{"id": ev["id"], "src": ev["from_account"], "dst": ev["to_account"]} for ev in chunk]
        db.execute("UNWIND $rows AS row MATCH (e:Event {id: row.id}), "
                   "(a:Account {id: row.src}) MERGE (e)-[:FROM_ACCOUNT]->(a)", {"rows": links})
        db.execute("UNWIND $rows AS row MATCH (e:Event {id: row.id}), "
                   "(a:Account {id: row.dst}) MERGE (e)-[:TO_ACCOUNT]->(a)", {"rows": links})


def write_event(db, doc_id: str, ev: dict) -> None:
    db.execute(_EVENT_WRITE, _event_params(doc_id, ev))

    ids = {p["id"] for p in ev["participants"]} | set(ev.get("devices") or [])
    ids |= {x for x in (ev.get("location"), ev.get("file"), ev.get("contract"), ev.get("from_account"),
                        ev.get("to_account"), ev.get("claimant")) if x}
    if ev.get("denies"):
        ids.add(ev["denies"]["target"])
    _ensure_nodes(db, ids)

    for p in ev["participants"]:
        lab = label_for_id(p["id"])
        if lab:
            db.execute(f"MATCH (e:Event {{id: $e}}), (x:{lab} {{id: $x}}) MERGE (e)-[r:INVOLVES {{role: $role}}]->(x) "
                       f"SET r.physical = $phys",
                       {"e": ev["id"], "x": p["id"], "role": p["role"], "phys": p["role"] in PHYSICAL_ROLES})
    links = [("location", "AT", "Location"), ("file", "TOUCHES", "File"), ("contract", "CONCERNS", "Contract"),
             ("from_account", "FROM_ACCOUNT", "Account"), ("to_account", "TO_ACCOUNT", "Account"),
             ("claimant", "CLAIMED_BY", "Person")]
    for field, rel, lab in links:
        v = ev.get(field)
        if v and label_for_id(v) == lab:
            db.execute(f"MATCH (e:Event {{id: $e}}), (x:{lab} {{id: $x}}) MERGE (e)-[:{rel}]->(x)",
                       {"e": ev["id"], "x": v})
    for dev in ev.get("devices") or []:
        if label_for_id(dev) == "Device":
            db.execute("MATCH (e:Event {id: $e}), (x:Device {id: $x}) MERGE (e)-[:ON_DEVICE]->(x)",
                       {"e": ev["id"], "x": dev})
    if ev.get("denies") and label_for_id(ev["denies"]["target"]):
        lab = label_for_id(ev["denies"]["target"])
        db.execute(f"MATCH (e:Event {{id: $e}}), (x:{lab} {{id: $x}}) MERGE (e)-[r:DENIES]->(x) SET r.relation = $rel",
                   {"e": ev["id"], "x": ev["denies"]["target"], "rel": ev["denies"]["relation"]})


# --- enrichment (pure Cypher) ---
ENRICH = [
    # 0. workstation events get the workstation's location if none is given
    ("device_location", """
        MATCH (e:Event)-[:ON_DEVICE]->(d:Device {kind: 'workstation'})-[:LOCATED_IN]->(l:Location)
        WHERE NOT EXISTS { (e)-[:AT]->(:Location) }
        MERGE (e)-[:AT]->(l)
        RETURN count(e) AS n
    """),
    # 1. one PAID edge per payment
    ("paid_projection", """
        MATCH (e:Event {kind: 'PAYMENT'})-[:FROM_ACCOUNT]->(a:Account),
              (e)-[:TO_ACCOUNT]->(b:Account)
        MERGE (a)-[p:PAID {event_id: e.id}]->(b)
        SET p.amount = e.amount, p.at = e.at, p.currency = e.currency
        RETURN count(p) AS n
    """),
    # 2. ON_SITE interval: BADGE_IN -> next BADGE_OUT, same person, site and day.
    #    Assumes clean in/out pairs: a badge-in with no exit that day produces no interval
    #    (nothing is inferred), so a forgotten exit swipe weakens R2 for that day.
    #    A report that prints only the first entry and the last exit of a day ('day_bounds') places the person there
    #    early and late, not all the time between: such an interval supports a claim of presence, and nothing is
    #    taken to be impossible because of it (no interval_scope, not physical).
    ("on_site_intervals", """
        MATCH (i:Event {kind: 'BADGE_IN', basis: 'record'})-[:INVOLVES]->(p:Person),
              (i)-[:AT]->(l:Location {access_controlled: true})
        MATCH (o:Event {kind: 'BADGE_OUT', basis: 'record'})-[:INVOLVES]->(p), (o)-[:AT]->(l)
        WHERE o.at > i.at AND date(o.at) = date(i.at)
        WITH p, l, i, o ORDER BY o.at
        WITH p, l, i, collect(o)[0] AS o
        WITH p, l, o, i ORDER BY i.at
        WITH p, l, o, collect(i)[0] AS i
        MERGE (s:Event {id: 'onsite:' + p.id + ':' + toString(i.at)})
        SET s.kind = 'ON_SITE', s.at = i.at, s.end_at = o.at, s.basis = 'record', s.derived = true,
            s.physical = NOT coalesce(i.day_bounds, false), s.precision_min = 0, s.grounded = true,
            s.interval_scope = CASE WHEN coalesce(i.day_bounds, false) THEN null ELSE 'site' END,
            s.admissible = i.admissible AND o.admissible,
            s.summary = p.name + ' inside ' + l.name
                        + CASE WHEN coalesce(i.day_bounds, false) THEN ' (first entry and last exit of the day)' ELSE ' (badge in/out)' END
        MERGE (s)-[:INVOLVES {role: 'holder', physical: true}]->(p)
        MERGE (s)-[:AT]->(l)
        MERGE (s)-[:DERIVED_FROM]->(i)
        MERGE (s)-[:DERIVED_FROM]->(o)
        RETURN count(DISTINCT s) AS n
    """),
]


def forget_intervals(db, persons: list[str] | None = None) -> None:
    """On-site intervals are derived anew from all the badge events of the case: an entry or an exit that came later
    makes another interval, and the earlier one must not stay beside it or keep its old exit as a source."""
    if persons is None:
        db.execute("MATCH (s:Event {kind: 'ON_SITE'}) WHERE s.derived = true DETACH DELETE s")
    else:
        db.execute("UNWIND $persons AS i MATCH (s:Event {kind: 'ON_SITE'})-[:INVOLVES]->(:Person {id: i}) WHERE s.derived = true DETACH DELETE s", {"persons": persons})


def enrich(db) -> dict:
    out = {}
    forget_intervals(db)
    for name, cypher in ENRICH:
        rows = q(db, cypher)
        out[name] = rows[0]["n"] if rows else 0
    return out


def stats(db) -> dict:
    nodes = q(db, "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY n DESC")
    rels = q(db, "MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n ORDER BY n DESC")
    return {"nodes": {r["label"]: r["n"] for r in nodes}, "relationships": {r["type"]: r["n"] for r in rels}}


def dump_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
