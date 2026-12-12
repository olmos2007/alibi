# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Reactive re-check after `add`: re-derive and re-check only what the new documents can change.

A full `add` re-derives every projection (PAID edges, ON_SITE intervals, workstation locations) and
runs every rule query over the whole graph, whatever the new documents touched. Here the import
itself is the event that drives the work:

1. Delta. What the new documents wrote: their events (new ones and existing ones they record again),
   the relationships they state, and the properties they changed on entities already in the case.
2. Local enrichment. PAID edges only for the new payments, workstation locations only for the new
   events, ON_SITE intervals only for the people with new badge records.
3. Trigger index. Each rule query declares, in TRIGGERS, the facts it reads. A query that reads
   nothing the delta touched returns the rows it returned last time, so its stored findings are
   kept; the others run again.
4. Money neighbourhood. R4's round trip is a cycle of 3 to 6 payments. A new payment can only change
   cycles through the accounts it touches, and every account on such a cycle lies within 3 hops of
   one of them. The cycle search starts from those accounts only; the stored cycles elsewhere stay.
5. Seeded guard. The guard that keeps unsupported facts away from the rules checked the whole case
   on the last run; only the new facts are checked now.

The stored findings are reused only when they are what a full run on the case before this import
gives: the last rule run came after the last change to the facts, with the same rule queries and
the same code that words the findings. Anything outside this reasoning takes the full path and the
report says why: a replaced document, a changed place or device, a renamed entity, a new device
location, or new facts the guard would hold back.

tests/test_reactive.py removes each document of the bundled case, adds it back both ways and requires
the same findings with the same evidence, subjects, wording and R10 links.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from . import audit, graph
from .schema import label_for_id

BADGES = {"BADGE_IN", "BADGE_OUT"}
# R4's round-trip query and the on-site enrichment query, seeded: the same query, started from given nodes
R4_ROUND_TRIP_HEAD = "MATCH path = (a:Account)-[:PAID*3..6]->(a)"
R4_SEEDED_HEAD = ("UNWIND $seed_accounts AS seed_id MATCH (a:Account {id: seed_id}) "
                  "MATCH path = (a)-[:PAID*3..6]->(a)")
# every account on a cycle of at most 6 payments through a touched account (the rotation of the cycle
# that starts there is a cycle too), so these are the only places a changed cycle can start
R4_CYCLE_ACCOUNTS = """
    UNWIND $ids AS t MATCH (a:Account {id: t}) MATCH path = (a)-[:PAID*3..6]->(a)
    UNWIND nodes(path) AS n RETURN collect(DISTINCT n.id) AS ids"""
ON_SITE_HEAD = "MATCH (i:Event {kind: 'BADGE_IN', basis: 'record'})-[:INVOLVES]->(p:Person),"
ON_SITE_SEEDED_HEAD = ("UNWIND $persons AS pid MATCH (p:Person {id: pid}) "
                       "MATCH (i:Event {kind: 'BADGE_IN', basis: 'record'})-[:INVOLVES]->(p),")
PAID_HEAD = "MATCH (e:Event {kind: 'PAYMENT'})"
PAID_SEEDED_HEAD = "UNWIND $ids AS eid MATCH (e:Event {id: eid, kind: 'PAYMENT'})"
DEVICE_HEAD = "MATCH (e:Event)-[:ON_DEVICE]->"
DEVICE_SEEDED_HEAD = "UNWIND $ids AS eid MATCH (e:Event {id: eid})-[:ON_DEVICE]->"

# Entity properties a rule query reads. Names are read too: a renamed entity takes the full path.
READ_PROPS = {"Organization": {"registered_on"}, "Person": {"approval_limit_usd"}, "File": {"classification"}}
# places and devices feed the derived facts (AT from a workstation's location, ON_SITE from an access-
# controlled site) and the travel and presence rules: a change to one of them takes the full path
FULL_PATH_LABELS = {"Location", "Device"}
# audit actions that change the facts; the stored findings are current only if a rule run came after them
FACT_ACTIONS = ["build", "import", "quarantine"]


@dataclass
class Delta:
    docs: list[str]
    events: list[dict] = field(default_factory=list)       # {id, kind, basis, physical, interval_scope, org_linked}
    relations: list[dict] = field(default_factory=list)    # {type, a, b}
    changed: dict[str, set] = field(default_factory=dict)  # label -> properties changed on entities already there
    on_site_persons: list[str] = field(default_factory=list)  # people whose on-site intervals were rebuilt

    @property
    def rel_types(self) -> set[str]:
        return {r["type"] for r in self.relations}

    def has(self, pred) -> bool:
        return any(pred(e) for e in self.events)

    def changed_read(self, label: str) -> bool:
        return bool(self.changed.get(label, set()) & READ_PROPS.get(label, set()))


def _phys(e) -> bool:
    return e.get("physical") is not False      # unknown counts as physical: a trigger may fire too often, never too rarely


def _kind(*kinds):
    return lambda e: e["kind"] in kinds


# What each rule query reads, as a test on the delta: True means its rows may differ from last time.
# A query missing here always runs. Each line names the facts in the query's MATCH and WHERE clauses.
TRIGGERS = {
    # recorded physical point events of a person; recorded flights (a record made during one is R2's)
    ("R1", ""): lambda d: d.has(lambda e: (e["basis"] == "record" and _phys(e) and e.get("interval_scope") is None)
                                or e["kind"] == "FLIGHT"),
    # statements against the badge log: testimony, recorded badges, on-site intervals
    ("R2", "badge log"): lambda d: d.has(lambda e: e["basis"] == "testimony" or e["kind"] in BADGES | {"ON_SITE"}),
    # any physical event inside a recorded interval (flight, stay, on-site), and the intervals
    ("R2", "alibi interval"): lambda d: d.has(lambda e: _phys(e) or e.get("interval_scope") is not None),
    # recorded dealings with an organisation, directly or through an account it holds; its registration date
    ("R3", ""): lambda d: d.has(lambda e: e["basis"] == "record" and e.get("org_linked") is not False)
                          or "HOLDS" in d.rel_types or d.changed_read("Organization"),
    # PAID edges come from payments; HOLDS names the holders on the ring
    ("R4", "round trip"): lambda d: d.has(_kind("PAYMENT")) or "HOLDS" in d.rel_types,
    ("R4", "kickback"): lambda d: d.has(_kind("APPROVAL", "PAYMENT")) or "HOLDS" in d.rel_types,
    ("R5", ""): lambda d: d.has(lambda e: e["basis"] == "testimony"),
    ("R6", ""): lambda d: d.has(_kind("APPROVAL", "INTEREST_DECLARATION"))
                          or bool(d.rel_types & {"DIRECTOR_OF", "OWNS", "RELATED_TO"}),
    ("R7", ""): lambda d: d.has(_kind("APPROVAL")) or d.changed_read("Person"),
    ("R8", ""): lambda d: d.has(_kind("FILE_ACCESS", "USB_MOUNT", "FILE_COPY"))
                          or "ISSUED_TO" in d.rel_types or d.changed_read("File"),
    # a denial is checked against any stated relationship
    ("R9", ""): lambda d: d.has(_kind("DENIAL")) or bool(d.relations),
}


def rule_name(rule) -> str:
    return rule.id + (":" + rule.check if rule.check else "")


def baseline(db) -> dict:
    """What the stored findings were computed from, read before the import writes anything."""
    from .rules import active_rules
    run = graph.q(db, "MATCH (r:RuleRun) RETURN r.rules_sha256 AS sha, r.rules_source_sha256 AS source, "
                      "r.audit_seq AS seq ORDER BY r.audit_seq DESC LIMIT 1")
    fact = graph.q(db, "MATCH (a:AuditEntry) WHERE a.action IN $actions RETURN max(a.seq) AS seq",
                   {"actions": FACT_ACTIONS})
    return {"rules_sha256": run[0]["sha"] if run else None, "rules_source_sha256": run[0]["source"] if run else None,
            "run_seq": run[0]["seq"] if run else None, "fact_seq": fact[0]["seq"] if fact else None,
            "active": {rule_name(r) for r in active_rules(db)}}


def snapshot(db, entity_ids) -> dict:
    """Properties of the entities the new documents name, as they are before the import."""
    by_label: dict[str, list[str]] = {}
    for i in set(entity_ids):
        label = label_for_id(i)
        if label:
            by_label.setdefault(label, []).append(i)
    out = {}
    for label, ids in by_label.items():       # label comes from label_for_id: a fixed schema name
        for r in graph.q(db, f"UNWIND $ids AS i MATCH (n:{label} {{id: i}}) RETURN n.id AS id, properties(n) AS p",
                         {"ids": sorted(ids)}):
            out[r["id"]] = (label, r["p"])
    return out


def _changed(before: dict, after: dict) -> dict[str, set]:
    out: dict[str, set] = {}
    for i, (label, old) in before.items():
        new = after.get(i, (label, {}))[1]
        keys = {k for k in set(old) | set(new) if k != "aliases" and old.get(k) != new.get(k)}
        if keys:
            out.setdefault(label, set()).update(keys)
    return out


DELTA_EVENTS = """
    UNWIND $docs AS doc MATCH (e:Event)-[:SOURCED_FROM]->(:Document {id: doc})
    WITH DISTINCT e
    RETURN e.id AS id, e.kind AS kind, e.basis AS basis, e.physical AS physical, e.interval_scope AS interval_scope,
           EXISTS { (e)-[:INVOLVES]->(:Organization) }
           OR EXISTS { (e)-[:FROM_ACCOUNT|TO_ACCOUNT]->(:Account)<-[:HOLDS]-(:Organization) } AS org_linked"""


def delta(db, docs: list[str], before: dict, relations: list[dict]) -> Delta:
    """What the new documents wrote. `relations` are the admitted relations of their extractions,
    {type, a, b}: exactly the ones write_document() wrote. The events are every event the new
    documents are a source of, so an event already in the case that a new document records again
    (and may give a new participant, place or end) counts as touched."""
    events = graph.q(db, DELTA_EVENTS, {"docs": docs})
    return Delta(docs=list(docs), events=events, relations=list(relations),
                 changed=_changed(before, snapshot(db, before)))


def full_path_reason(d: Delta, replaced: list, base: dict) -> str | None:
    """Why the stored findings cannot be reused for this import, or None."""
    from .rules import RULES_SOURCE_SHA256, rules_sha256
    if replaced:
        return "a document was replaced: its old facts were removed"
    if base["run_seq"] is None:
        return "the case has no earlier rule run"
    if base["fact_seq"] is not None and base["fact_seq"] > base["run_seq"]:
        return "the facts changed after the last rule run: the stored findings may be out of date"
    if base["rules_sha256"] != rules_sha256():
        return "the rule queries changed since the last run"
    if base["rules_source_sha256"] != RULES_SOURCE_SHA256:
        return "the code that words the findings changed since the last run"
    if d.changed.keys() & FULL_PATH_LABELS:
        return "a place or device changed: derived locations and on-site intervals must be rebuilt"
    if any("name" in keys for keys in d.changed.values()):
        return "an entity was renamed: finding titles carry names"
    if "LOCATED_IN" in d.rel_types:
        return "a device was placed: events on it may gain a location"
    return None


def _seeded(query: str, head: str, seeded_head: str) -> str:
    out = query.replace(head, seeded_head, 1)
    if out == query:
        raise RuntimeError("an enrichment query changed: update alibi/reactive.py to seed it")
    return out


def enrich_local(db, d: Delta) -> dict:
    """graph.ENRICH restricted to what the delta can change: each query is the original, seeded."""
    queries = dict(graph.ENRICH)
    ids = [e["id"] for e in d.events]
    out = {"device_location": graph.q(db, _seeded(queries["device_location"], DEVICE_HEAD, DEVICE_SEEDED_HEAD),
                                      {"ids": ids})[0]["n"]}
    payments = [e["id"] for e in d.events if e["kind"] == "PAYMENT"]
    out["paid_projection"] = (graph.q(db, _seeded(queries["paid_projection"], PAID_HEAD, PAID_SEEDED_HEAD),
                                      {"ids": payments})[0]["n"] if payments else 0)
    badges = [e["id"] for e in d.events if e["kind"] in BADGES]
    persons = graph.q(db, """UNWIND $ids AS eid MATCH (:Event {id: eid})-[:INVOLVES]->(p:Person)
                             RETURN collect(DISTINCT p.id) AS p""", {"ids": badges})[0]["p"] if badges else []
    rows = graph.q(db, _seeded(queries["on_site_intervals"], ON_SITE_HEAD, ON_SITE_SEEDED_HEAD),
                   {"persons": sorted(persons)}) if persons else []
    out["on_site_intervals"] = rows[0]["n"] if rows else 0
    if persons:
        # the intervals of these people were rebuilt: to the rules they are new ON_SITE facts
        d.on_site_persons = sorted(persons)
        d.events.append({"id": "onsite:*", "kind": "ON_SITE", "basis": "record", "physical": True,
                         "interval_scope": "site", "org_linked": False})
    return out


def guard_is_clean(db, d: Delta) -> bool:
    """The rules' guard (rules.quarantine_unsupported), over the new facts only. The last run checked
    every older fact, and an import does not make an older fact unsupported."""
    from .rules import RELATION_TYPES, TYPED_RELATION_GUARD
    ids = [e["id"] for e in d.events if e["id"] != "onsite:*"]
    bad = graph.q(db, """
        UNWIND $ids AS eid MATCH (e:Event {id: eid})
        WHERE e.admissible IS NULL OR e.admissible <> true OR e.grounded = false
           OR any(f IN coalesce(e.unverified, []) WHERE f IN ['at', 'date', 'tz'])
        RETURN count(e) AS n""", {"ids": ids})[0]["n"]
    if d.on_site_persons:
        bad += graph.q(db, """
            UNWIND $persons AS pid MATCH (s:Event {kind: 'ON_SITE'})-[:INVOLVES]->(:Person {id: pid})
            WHERE s.admissible IS NULL OR s.admissible <> true OR s.grounded = false
            RETURN count(s) AS n""", {"persons": d.on_site_persons})[0]["n"]
    guard = TYPED_RELATION_GUARD.replace("WHERE type(r) IN $types AND", "WHERE type(r) IN $types AND r.doc IN $docs AND", 1)
    if guard == TYPED_RELATION_GUARD:
        raise RuntimeError("the relation guard changed: update alibi/reactive.py to seed it")
    bad += len(graph.q(db, guard, {"types": sorted(RELATION_TYPES), "docs": d.docs}))
    return bad == 0


def touched_accounts(db, d: Delta) -> set[str]:
    """Accounts a new payment leaves or reaches, and accounts that gained a holder."""
    pay = [e["id"] for e in d.events if e["kind"] == "PAYMENT"]
    # the ends of the payment's PAID edge (paid_projection joins exactly these), found through the event
    # id rather than by scanning every PAID edge for its event_id
    rows = graph.q(db, """UNWIND $ids AS eid MATCH (e:Event {id: eid})-[:FROM_ACCOUNT]->(a:Account),
                                                  (e)-[:TO_ACCOUNT]->(b:Account)
                          RETURN collect(DISTINCT a.id) + collect(DISTINCT b.id) AS ids""", {"ids": pay}) if pay else []
    out = set(rows[0]["ids"]) if rows else set()
    return out | {r["b"] for r in d.relations if r["type"] == "HOLDS"}


def _stored(db) -> dict[tuple[str, str], list[dict]]:
    """The findings of the last run, in the form run_rules() returns them (the template wording: an
    explanation a model wrote is kept by write_findings, as on the full path)."""
    import json
    rows = graph.q(db, """
        MATCH (f:Finding)
        RETURN f {.*} AS f, [(f)-[:EVIDENCE]->(e:Event) | e.id] AS evidence,
               [(f)-[:IMPLICATES]->(n) | n.id] AS subjects""")
    out: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        f = r["f"]
        facts = json.loads(f.get("facts_json") or "{}")
        # Relate lists a node's relationships newest first: reversed, these are the evidence and subjects
        # in the order the rule gave them, so write_findings links them again in that order (R10 lists
        # shared entities, and the app shows evidence, in link order)
        out.setdefault((f["rule"], facts.get("check", "")), []).append({
            "id": f["id"], "rule": f["rule"], "rule_name": f["rule_name"], "severity": f["severity"],
            "question": f["question"], "title": f["title"], "facts": facts, "rule_sha256": f.get("rule_sha256"),
            "explanation": f.get("template_explanation") or f.get("explanation"),
            "evidence": r["evidence"][::-1], "subjects": r["subjects"][::-1]})
    return out


def run(db, d: Delta, base: dict) -> tuple[list[dict], dict]:
    """The findings a full run_rules() gives, computing only what the delta can change."""
    from .rules import active_rules, order_findings, render_rule_rows, run_rules
    started = time.perf_counter()
    if not guard_is_clean(db, d):
        return run_rules(db), {"mode": "full", "reason": "a new fact is one the rules' guard holds back",
                               "rule_seconds": round(time.perf_counter() - started, 4)}
    stored = _stored(db)
    findings, ran, reused, info = [], [], [], {}
    for rule in active_rules(db):
        key, name = (rule.id, rule.check), rule_name(rule)
        trigger = TRIGGERS.get(key)
        newly_active = name not in base["active"]          # never ran on this case: nothing stored to keep
        if trigger is not None and not newly_active and not trigger(d):
            findings.extend(stored.get(key, []))
            reused.append(name)
            continue
        if key == ("R4", "round trip") and not newly_active and rule.cypher.lstrip().startswith(R4_ROUND_TRIP_HEAD):
            touched = touched_accounts(db, d)
            seeds = graph.q(db, R4_CYCLE_ACCOUNTS, {"ids": sorted(touched)})[0]["ids"] if touched else []
            cypher = R4_SEEDED_HEAD + rule.cypher.lstrip()[len(R4_ROUND_TRIP_HEAD):]
            rows = graph.q(db, cypher, dict(rule.params, seed_accounts=sorted(seeds))) if seeds else []
            # a cycle through none of the touched accounts is unchanged; one through them was found again
            findings.extend([f for f in stored.get(key, []) if not set(f["subjects"]) & touched]
                            + render_rule_rows(db, rule, rows))
            info["r4_touched_accounts"], info["r4_cycle_accounts"] = len(touched), len(seeds)
            ran.append(name + " (seeded)")
            continue
        findings.extend(render_rule_rows(db, rule, graph.q(db, rule.cypher, rule.params)))
        ran.append(name)
    return order_findings(findings), {"mode": "reactive", "rules_run": ran, "rules_reused": reused, **info,
                                      "rule_seconds": round(time.perf_counter() - started, 4)}


def record(db, info: dict) -> None:
    """The audit trail says which path the import took and what it re-checked."""
    audit.append(db, "reactive", info)
