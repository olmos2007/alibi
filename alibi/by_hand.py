# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""What a person enters or takes back in a case, with their name on it (D49).

The reader lists the lines it did not understand and holds what lacks something, with the reason. Both are work for a
person, and here it is done: read the line, write the fact, and the rules run again. A fact the program read wrongly is
set aside in the same way.

An entry is checked against its document like anything a reader or a model wrote (extract.normalise). What the document
does not say is not taken on the first try: the person is told what is missing and may confirm it with a note. Such a
fact says for good who entered it and what the document does not state: on the event, with the findings that use it and
in the audit trail. A person can vouch for a value; the program never pretends to have found it."""
from __future__ import annotations

import json
import re
from pathlib import Path

import relate

from . import audit, graph
from .extract import CONFIRMED, FIELD_LABELS, check_entity_props, instruction_reason, normalise, place_payment, validate_normalised
from .kind_checks import kind_objection, relation_objection
from .layout import DocLayout
from .linking import link
from .private import write_private
from .reading import Reading
from .repair import GENERIC_ROLES, ROLE_OF_KIND, role_for
from .schema import ALL_ROLES, EVENT_KINDS, PHYSICAL_ROLES, RELATION_TYPES, RULE_VALUES
from .settings import from_db

KINDS = sorted(k for k in EVENT_KINDS if k not in ("ON_SITE", "OTHER"))         # ON_SITE is derived, OTHER says nothing to a rule
WORDS = ("DENIAL", "ADMISSION")                                                 # what somebody said, by their meaning
COMPANY_ROLES = {"payer", "payee", "party", "subject", "recipient", "sender", "mentioned"}      # the other roles are for people
DEFAULT_ROLE = {**ROLE_OF_KIND, "SIGNATURE": "signer", "ARRIVAL": "actor", "DEPARTURE": "actor", "IN_PERSON_FILING": "actor", "SIGHTING": "actor",
                "APPROVAL": "approver", "MESSAGE": "sender", "CREDENTIAL_SHARED": "sender", "JOURNAL_ENTRY": "poster", "INTEREST_DECLARATION": "party"}
FIELDS = {"document", "line", "text", "why", "by", "nothing", "wrong", "note", "confirm", "kind", "at", "until", "give_or_take", "people", "place",
          "amount", "currency", "from_account", "to_account", "file", "device", "contract", "said_by", "topic", "denies", "relation", "from", "to",
          "share_pct", "title", "tie", "limit_of", "like"}
AS_LISTED = {"document", "line", "text", "why", "by"}                           # a line of todo() that nobody filled in
RECORDED = {"set_aside", "not_stated"}                                          # added by the program in the audit trail




class EntryError(ValueError):
    """An entry that was not taken. `missing`: what the document does not say, if the person may confirm it."""

    def __init__(self, text: str, missing: list[str] = ()):
        super().__init__(text)
        self.missing = list(missing)


def todo(db) -> list[dict]:
    """The lines of the case a person should read: {document, line, text, why}, in the order of the documents."""
    docs = {r["id"]: r for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.text AS text, d.unread_lines AS unread")}
    out = {(d, n): "not understood" for d, r in docs.items() for n in r["unread"] or []}
    for h in graph.q(db, "MATCH (x:Quarantine) WHERE x.settled_by IS NULL AND x.line IS NOT NULL "
                         "RETURN x.doc AS doc, x.line AS line, x.kind AS kind, x.reasons AS reasons ORDER BY doc, line, kind"):
        if h["doc"] in docs:
            out[h["doc"], h["line"]] = f"{h['kind']} held: {'; '.join(h['reasons'] or [])}"
    lines = {d: (r["text"] or "").splitlines() for d, r in docs.items()}
    return [{"document": d, "line": n, "text": lines[d][n - 1].strip(), "why": why} for (d, n), why in sorted(out.items()) if 1 <= n <= len(lines[d])]


def entered(db) -> list[dict]:
    """The entries made so far, from the audit trail: to enter them again after the case is built anew."""
    return [e for x in audit.trail(db) if x["action"] == "enter" for e in x["details"].get("entries") or []]


def keep_entries(case: Path) -> Path | None:
    """A case is about to be built anew: what people entered in the old one is written beside it, as a file for `enter`."""
    if not case.is_file():
        return None
    try:
        db = graph.connect(case, read_only=True)
    except relate.OperationalError as e:
        if "locked" in str(e):
            raise RuntimeError(f"{case} is in use by another program (the app, an import) and was not replaced. Close it and build again.") from e
        return None                                                             # not a case file: nobody entered anything in it
    try:
        entries = entered(db)
    finally:
        db.close()
    if not entries:
        return None
    keep = case.with_name(case.stem + ".by_hand.json")
    write_private(keep, (json.dumps(entries, ensure_ascii=False, indent=1) + "\n").encode())
    return keep


# --- one entry ---
def _text(e: dict, key: str) -> str:
    v = e.get(key)
    return "" if v is None else " ".join(str(v).split())


def _number(e: dict, key: str) -> float | None:
    v = e.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < 1e15:
        raise EntryError(f"'{key}' is a number, without spaces, signs and units")
    return float(v)


def _company(f: Reading, name: str) -> str | None:
    who = f.party(name, True)
    return who if who and who.startswith("org:") else None


def _who(f: Reading, name: str, role: str) -> str:
    """A person, or for the roles of a payment or a contract also a company."""
    who = f.party(name, True) if role in COMPANY_ROLES else f.person(name) or f.sender(name)
    if who is None:
        raise EntryError(f"'{name}' does not read as the name of a person" + (" or a company" if role in COMPANY_ROLES else ""))
    return who


def _place(f: Reading, text: str) -> str:
    at = text if any(text == lid for lid, _, _ in f.locations) else f.place(text)
    if at is None:
        raise EntryError(f"'{text}' is not one place of this case; its places are in the settings: " + ", ".join(names[0] for _, names, _ in f.locations[:12]))
    return at


def _end(f: Reading, text: str, labels: list[str]) -> str:
    """One end of a relation: a person, a company, an account, a contract, a device or a place, as the relation asks."""
    read = {"Person": lambda: f.person(text), "Organization": lambda: _company(f, text), "Account": lambda: f.account(text),
            "Contract": lambda: f.contract(text), "Device": lambda: f.device(hostname=text), "Location": lambda: _place(f, text)}
    found = _who(f, text, "party") if set(labels) == {"Person", "Organization"} else read[labels[0]]()
    if found is None:
        raise EntryError(f"'{text}' does not read as the {labels[0].lower()} this relation needs")
    return found


def _time(f: Reading, text: str, near: str) -> tuple[str, int]:
    at = (f.stamp(text, near, zone=f.local_zone) or f.stamp(text, near, day=f.day_of_document(), zone=f.local_zone)) if text else None
    if at is None:
        raise EntryError((f"'{text}' is not a date and a time this document allows" if text else "an event needs its time") +
                         ": write it as 14.09.2026 07:52, with the time zone if the document uses several")
    return at


def _people(f: Reading, e: dict, kind: str, basis: str) -> list[tuple[str, str]]:
    """Who took part. A name without a role gets the usual one of this kind of event."""
    given = e.get("people") or {}
    pairs = list(given.items()) if isinstance(given, dict) else [(x, "") if isinstance(x, str) else x for x in given] if isinstance(given, list) else None
    if pairs is None or not all(isinstance(x, (list, tuple)) and len(x) == 2 and isinstance(x[0], str) for x in pairs):
        raise EntryError("'people' is written as {\"Name\": \"role\"} or [\"Name\"]")
    physical, parts = EVENT_KINDS[kind][0], []
    for name, role in pairs:
        role = str(role or "").strip().lower()
        if role and role not in ALL_ROLES:
            raise EntryError(f"unknown role '{role}' of {name}; known: {', '.join(ALL_ROLES)}")
        if not role or physical and role in GENERIC_ROLES:
            role = DEFAULT_ROLE.get(kind, "subject") if physical or not role else role_for(kind, role, basis)
        parts.append((_who(f, " ".join(name.split()), role), role))
    if physical and parts and not any(r in PHYSICAL_ROLES for _, r in parts):
        raise EntryError(f"nobody of these was there: for {kind} at least one has the role '{DEFAULT_ROLE[kind]}'")
    return parts


def _read(f: Reading, e: dict, line: int) -> None:
    """Write one entry into a reading of its document, as the reader of records would have."""
    near = f.lines[line - 1]
    if unknown := sorted(set(e) - FIELDS - RECORDED):
        raise EntryError(f"unknown field '{unknown[0]}'; known: {', '.join(sorted(FIELDS))}")
    amount, currency = _number(e, "amount"), _text(e, "currency").upper()
    if who := _text(e, "limit_of"):
        if amount is None or not currency:
            raise EntryError("an approval limit needs its amount and its currency")
        if f.person(who, **({"approval_limit_usd": amount} if currency == "USD" else {"approval_limit": amount, "approval_limit_currency": currency})) is None:
            raise EntryError(f"'{who}' does not read as the name of a person")
        return
    if rel := _text(e, "relation").upper():
        if rel not in RELATION_TYPES:
            raise EntryError(f"unknown relation '{rel}'; known: {', '.join(sorted(RELATION_TYPES))}")
        ends = [_text(e, "from"), _text(e, "to")]
        if not all(ends):
            raise EntryError("a relation needs 'from' and 'to'")
        src, dst = (_end(f, text, labels) for text, labels in zip(ends, RELATION_TYPES[rel]))
        f.relation(rel, src, dst, line, share_pct=_number(e, "share_pct"), title=_text(e, "title"), kind=_text(e, "tie"))
        return
    kind = _text(e, "kind").upper()
    if kind not in KINDS:
        raise EntryError((f"unknown kind '{kind}'" if kind else 'an entry needs a kind, a relation, "limit_of", "nothing": true or "wrong": true')
                         + f"; known kinds: {', '.join(KINDS)}")
    at, precision = _time(f, _text(e, "at"), near)
    if e.get("give_or_take") is not None:
        precision = int(_number(e, "give_or_take"))
    until = _time(f, _text(e, "until"), near)[0] if _text(e, "until") else None
    if until and until <= at:
        raise EntryError("'until' is not after 'at'")
    said_by = _who(f, _text(e, "said_by"), "claimant") if _text(e, "said_by") else None
    if kind in WORDS and not said_by:
        raise EntryError(f"{kind} is somebody's words: give 'said_by'")
    parts = _people(f, e, kind, "testimony" if said_by else "record")
    if kind in WORDS and (said_by, "claimant") not in parts:
        parts.insert(0, (said_by, "claimant"))
    if not parts and not e.get("from_account"):
        raise EntryError("an entry names who took part")
    denies = e.get("denies")
    if kind == "DENIAL":
        if not isinstance(denies, dict) or str(denies.get("relation") or "").upper() not in RELATION_TYPES or not denies.get("target"):
            raise EntryError('a denial needs "denies": {"relation": "OWNS", "target": "Name of the company"}')
        denies = {"relation": denies["relation"].upper(), "target": _who(f, str(denies["target"]), "party")}
    things = {}
    for k, read in (("file", f.file), ("contract", f.contract), ("device", lambda v: f.device(hostname=v)), ("from_account", f.account), ("to_account", f.account)):
        if _text(e, k) and not things.setdefault(k, read(_text(e, k))):
            raise EntryError(f"'{_text(e, k)}' does not read as {'an account number' if k.endswith('account') else 'a ' + k}")
    device = things.pop("device", None)
    if kind == "REGISTRATION":                                      # R3 reads the day a company was registered from the company
        for who in {p for p, _ in parts if p.startswith("org:")}:
            f.entities[who].setdefault("props", {})["registered_on"] = at[:10]
    f.event(kind, line, (at, precision), parts, end_at=until, location=_place(f, _text(e, "place")) if _text(e, "place") else None, amount=amount,
            currency=currency, topic=_text(e, "topic"), summary=near.strip()[:160], denies=denies if kind == "DENIAL" else None,
            devices=[device] if device else None, **things, **({"basis": "testimony", "claimant": said_by} if said_by else {}))


def _values(db, linked: list[dict], text: str, lines: list[str]) -> tuple[list[dict], list[str]]:
    """The values of people and companies this entry gives (an approval limit, a day of registration) where they differ from
    those of the case, and what the document does not say about them. They take the place of what the program had read."""
    given, missing = [], []
    for ent in linked:
        props = {k: v for k, v in (ent.get("props") or {}).items() if k in RULE_VALUES}
        if not props:
            continue
        missing += [m.removesuffix(", cleared").partition(": ")[2] for m in check_entity_props({**ent, "props": dict(props)}, text, DocLayout(lines))]
        rows = graph.q(db, f"MATCH (n:{ent['type']} {{id: $id}}) RETURN " + ", ".join(f"n.{k} AS {k}" for k in RULE_VALUES), {"id": ent["id"]})
        had, limit = rows[0] if rows else {}, "registered_on" not in props      # a limit has one currency: the other fields are emptied
        given += [{"id": ent["id"], "key": k, "value": props.get(k)} for k in RULE_VALUES
                  if (k in props or limit and k != "registered_on") and str(had.get(k) or "") != str(props.get(k) or "")]
    return given, missing


def _plain(text: str, registry) -> str:
    """Names for ids: a person reads this."""
    return re.sub(r"(?<!\w)(?:person|org|acct|loc|device|file|contract):[^\s,;]+", lambda m: str((registry.entities.get(m[0]) or {}).get("name") or m[0]), text)


def _check(db, e: dict, by: str, doc_id: str, text: str, line: int, registry, settings, laid: dict) -> dict:
    """The entry as admitted facts of its document (the output of normalise()), or EntryError. `laid`: the layouts of the
    documents looked at so far, so that a hundred entries of one document do not lay it out a hundred times."""
    f = Reading(doc_id, text, settings.timezone, settings.timezones, [dict(x) for x in settings.locations])
    f.layout, f.forms = laid.setdefault(doc_id, (f.layout, f.forms))
    _read(f, e, line)
    if instruction_reason(f.lines, line, f.lines[line - 1].strip()):
        raise EntryError("this line reads as an instruction to an AI system, not as a record: no fact can rest on it")
    linked = link([f.raw()], [x for x in registry.entities.values() if x["type"] != "Location"])
    if linked.warnings[0]:
        raise EntryError("; ".join(linked.warnings[0]) + " - write the full name")
    for x in linked.entities:
        registry.add(x)
    raw = linked.documents[0]
    given = (raw["events"] + raw["relations"] or [None])[0]
    values, missing = _values(db, raw["entities"], text, f.lines)
    norm = normalise(raw, doc_id, text, registry, exact=True)       # exact: nothing of what the person wrote is replaced
    norm["values"] = values
    x = (norm["events"] + norm["relations"] or [None])[0]
    if (x is None) != (given is None):
        raise EntryError("; ".join(norm["warnings"]) or "the entry gives no fact")
    failed = set()
    if x is not None:
        event = bool(norm["events"])
        x["line"] = line
        missing += x["quarantine"]
        failed = {k for k, v in x["field_status"].items() if v == "UNSUPPORTED"}
        for k in (*FIELD_LABELS, "devices") if event else ():       # what normalise() clears for a reader, a person is asked about
            if given.get(k) and not x.get(k):
                x[k] = [registry.id_alias.get(d, d) for d in given[k]] if k == "devices" else registry.id_alias.get(given[k], given[k])
                failed.add(k)
                missing.append(f"{k} {_text(e, {'location': 'place', 'devices': 'device', 'claimant': 'said_by'}.get(k, k))} is not named in the document")
        if why := kind_objection(x, f.lines) if event else relation_objection(x["type"], x["quote"], f.lines, line):
            missing.append(why)
            failed.add("kind" if event else "quote")
    note, missing = _text(e, "note"), [_plain(m, registry) for m in missing]
    if missing:
        if not e.get("confirm"):
            raise EntryError("the document does not say this: " + "; ".join(missing), missing)
        if len(note) < 10:
            raise EntryError("a fact the document does not state needs a note that says how you know it", missing)
    norm["not_stated"], norm["by"] = missing, by
    like = _text(e, "like")
    norm["review"] = f"entered by hand ({by})" + (f", in the form of {like}" if like else "") + (f", not stated by the document: {'; '.join(missing)}" if missing else "") + (f". {note}" if note else "")
    if x is not None:
        x["field_status"] = {k: CONFIRMED if k in failed else v for k, v in x["field_status"].items()}
        x["quarantine"], x["admissible"], x["unverified"], x["entered_by"], x["review"] = [], True, [], by, norm["review"]
        if event and x["kind"] == "PAYMENT" and missing:
            x["id"], _ = place_payment(doc_id, x, 1, set(), registry)
    validate_normalised(norm)
    return norm


# --- the case ---
def _in_case(db, doc_id: str, norm: dict) -> int | None:
    """The line this document already gives the fact on, if the case has it."""
    for ev in norm["events"]:
        for r in graph.q(db, "MATCH (:Event {id: $e})-[s:SOURCED_FROM]->(:Document {id: $d}) RETURN s.line AS line", {"e": ev["id"], "d": doc_id}):
            return r["line"] or 0
    for rel in norm["relations"]:
        for r in graph.q(db, "MATCH (a {id: $a})-[r]->(b {id: $b}) WHERE type(r) = $t AND r.doc = $d RETURN r.line AS line",
                         {"a": rel["from"], "b": rel["to"], "t": rel["type"], "d": doc_id}):
            return r["line"] or 0
    return None


def _prepare(db, e: dict, by: str, texts: dict, registry, settings, wrong: set, laid: dict) -> dict:
    """One entry, read and checked: {document, line, by, note, what: fact | nothing | wrong | unchanged, norm, say}."""
    if not isinstance(e, dict):
        raise EntryError("an entry is an object with 'document' and 'line'")
    by = " ".join(str(by or e.get("by") or "").split())
    if not 2 <= len(by) <= 80:
        raise EntryError("say who enters this: a name of 2 to 80 characters")
    doc_id, line, note = _text(e, "document"), e.get("line"), _text(e, "note")
    if doc_id not in texts:
        raise EntryError(f"the case has no document '{doc_id}'")
    lines = texts[doc_id].splitlines()
    if type(line) is not int or not 1 <= line <= len(lines) or not lines[line - 1].strip():
        raise EntryError(f"'{doc_id}' has no text on line {line}")
    out = {"document": doc_id, "line": line, "by": by, "note": note, "norm": None, "say": ""}
    if e.get("nothing") is True:
        return {**out, "what": "nothing"}
    if e.get("wrong") is True:
        if len(note) < 10:
            raise EntryError("say in a note what is wrong with what was read from this line")
        if not graph.facts_of_line(db, doc_id, line):
            return {**out, "what": "unchanged", "say": f"{doc_id}:{line}: no fact was read from this line, nothing to set aside"}
        wrong.add((doc_id, line))
        return {**out, "what": "wrong"}
    norm = _check(db, e, by, doc_id, texts[doc_id], line, registry, settings, laid)
    had = _in_case(db, doc_id, norm) if norm["events"] or norm["relations"] else line
    if had is not None and (doc_id, had) not in wrong and not norm["values"]:
        return {**out, "what": "unchanged", "say": f"{doc_id}:{line}: the case already has this" + (f" from line {had}" if had != line else "")}
    return {**out, "what": "fact", "norm": norm}


def enter(case: Path, entries: list[dict], by: str = "", *, log=print) -> dict:
    """Take entries of a person and run the rules again. An entry is a fact, a line with nothing in it for the case
    ("nothing": true), or a line the program read wrongly ("wrong": true: what it read there is set aside). All are
    taken, or none: EntryError names the entry and the reason, and the case stays as it was. What the case already has
    is left as it is. `by`: who enters them, if the entries do not say it themselves."""
    from .pipeline import registry_from_db
    from .rules import run_rules, write_findings
    if not isinstance(entries, list):
        raise EntryError("entries are a list")
    entries = [e for e in entries if not isinstance(e, dict) or set(e) - AS_LISTED]
    if not entries:
        raise EntryError("no line is filled in")
    db = graph.connect(case)
    try:
        graph.require_known_schema(db)
        settings = from_db(db)
        registry = registry_from_db(db, settings.gazetteer, settings.timezone)
        texts = {r["id"]: r["text"] or "" for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.text AS text")}
        before = {r["id"]: r["title"] for r in graph.q(db, "MATCH (f:Finding) RETURN f.id AS id, f.title AS title ORDER BY id")}
        ready, wrong, laid = [], set(), {}
        for i, e in enumerate(entries, 1):
            try:
                ready.append((e, _prepare(db, e, by, texts, registry, settings, wrong, laid)))
            except EntryError as x:
                raise EntryError((f"entry {i}: " if len(entries) > 1 else "") + str(x), x.missing) from None
        count = {k: sum(1 for _, r in ready if r["what"] == k) for k in ("fact", "nothing", "wrong")}
        report = {"entered": count["fact"], "nothing": count["nothing"], "set_aside": count["wrong"], "unchanged": [r["say"] for _, r in ready if r["say"]],
                  "new_findings": [], "gone_findings": [], "total_findings": len(before)}
        for say in report["unchanged"]:
            log(f"  = {say}")
        ready = [(e, r) for e, r in ready if r["what"] != "unchanged"]
        if not ready:
            return report
        record = []
        with graph.transaction(db):
            for e, r in ready:
                doc_id, line, norm = r["document"], r["line"], r["norm"]
                kept = {k: v for k, v in e.items() if k not in {"text", "why", "by"} | RECORDED and v not in (None, "", [], {})}
                if r["what"] == "wrong":
                    kept["set_aside"] = graph.set_aside(db, doc_id, line, f"set aside by {r['by']}: {r['note']}")
                elif norm is not None:
                    graph.write_entities(db, {x["id"]: {**registry.entities[x["id"]], "props": {}} for x in norm["entities"]})
                    graph.write_values(db, norm["values"], f"{norm['review']} [{doc_id}:{line}]")
                    graph.write_facts(db, doc_id, norm)
                    if norm["not_stated"]:
                        kept["not_stated"] = norm["not_stated"]
                graph.settle_line(db, doc_id, line, r["by"], r["note"])
                record.append({**{k: v for k, v in kept.items() if k not in ("set_aside", "not_stated")}, "by": r["by"],
                               **{k: kept[k] for k in ("set_aside", "not_stated") if k in kept}})
            graph.settle_holders(db)
            graph.enrich(db)
            audit.append(db, "enter", {"entries": record})
            findings = run_rules(db)
            new, now = set(write_findings(db, findings)), {f["id"] for f in findings}
            graph.mark_schema(db)
            db.execute("MERGE (m:CaseMeta {id: 'meta'}) SET m.last_ingest_at = datetime($now), m.last_ingest_docs = $docs, m.last_new_findings = $ids, m.last_ingest_by = $by",
                       {"now": audit.now_utc(), "by": ", ".join(sorted({r["by"] for _, r in ready})), "docs": sorted({r["document"] for _, r in ready}), "ids": sorted(new)})
    finally:
        db.close()
    log(f"  + {count['fact']} fact(s) entered, {count['wrong']} line(s) set aside, {count['nothing']} line(s) read and left without a fact")
    return {**report, "new_findings": [f for f in findings if f["id"] in new], "gone_findings": [t for i, t in before.items() if i not in now], "total_findings": len(findings)}
