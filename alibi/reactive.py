# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Reactive re-check after `add`: re-run only what the new documents can change.

A full `add` re-derives every projection (PAID edges, ON_SITE intervals, workstation locations) and
re-runs all eleven rule queries over the whole graph. Here the import itself is the event:

1. Delta. What the new documents wrote: their events (kind, basis, physical, interval scope), the
   entity relationships they cite, and the properties they changed on entities already in the case.
2. Local enrichment. PAID edges only for the new payments, ON_SITE intervals only for the people with
   new badge records, workstation locations only for the new events.
3. Trigger index. Each rule query declares what it reads (TRIGGERS). A query whose inputs the delta
   does not touch returns the same rows, so its stored findings are reused; the others run again.
4. Money neighbourhood. A round trip is a cycle of 3 to 6 payments, so every account on a cycle
   through a touched account lies within 3 hops of it. R4's cycle search starts only from that
   neighbourhood; stored cycles elsewhere are kept.

When anything falls outside what this reasoning covers (a replaced document, a changed place or
device, a device given a location, a renamed entity, a rule set changed since the last run, facts moved
to quarantine), the full path runs and the report says why. The admission guard still checks the whole
graph before any rule runs. tests/test_reactive.py removes each document of the bundled case, adds it
back both ways and requires identical findings, R10 links included.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from . import audit, graph
from .schema import label_for_id

BADGES = {"BADGE_IN", "BADGE_OUT"}
R4_ROUND_TRIP_HEAD = "MATCH path = (a:Account)-[:PAID*3..6]->(a)"
R4_SEEDED_HEAD = "UNWIND $seed_accounts AS seed_id MATCH (a:Account {id: seed_id}) MATCH path = (a)-[:PAID*3..6]->(a)"
R4_RADIUS = 3            # half the longest cycle R4 searches (6 payments)
ON_SITE_HEAD = "MATCH (i:Event {kind: 'BADGE_IN', basis: 'record'})-[:INVOLVES]->(p:Person),"
ON_SITE_SEEDED_HEAD = ("UNWIND $persons AS pid MATCH (p:Person {id: pid}) "
                       "MATCH (i:Event {kind: 'BADGE_IN', basis: 'record'})-[:INVOLVES]->(p),")
# rule properties the queries read; a change to any other property (aliases, titles) cannot change a rule
READ_PROPS = {"Organization": {"registered_on"}, "Person": {"approval_limit_usd", "approval_limit", "approval_limit_currency"},
              "File": {"classification"}, "Device": {"kind", "serial", "name"}}
FULL_ENRICH_LABELS = {"Location", "Device"}    # places and devices feed the derived AT and ON_SITE facts


@dataclass
class Delta:
    docs: list[str]
    events: list[dict] = field(default_factory=list)       # {id, kind, basis, physical, interval_scope}
    relations: list[dict] = field(default_factory=list)    # {type, a, b}
    changed: dict[str, set] = field(default_factory=dict)  # label -> property names changed on existing nodes

    @property
    def rel_types(self) -> set[str]:
        return {r["type"] for r in self.relations}

    def has(self, pred) -> bool:
        return any(pred(e) for e in self.events)

    def changed_read(self, label: str) -> bool:
        return bool(self.changed.get(label, set()) & READ_PROPS.get(label, set()))


def _phys(e):
    return e.get("physical") is not False


# What each query reads, as a test on the delta. True means the query may return different rows.
TRIGGERS = {
    ("R1", ""): lambda d: d.has(lambda e: (e["basis"] == "record" and _phys(e)) or e["kind"] == "FLIGHT"),
    ("R2", "badge log"): lambda d: d.has(lambda e: e["basis"] == "testimony" or e["kind"] in BADGES | {"ON_SITE"}),
    ("R2", "alibi interval"): lambda d: d.has(lambda e: _phys(e) or e.get("interval_scope") is not None
                                                     or e["kind"] in BADGES | {"ON_SITE"}),
    ("R3", ""): lambda d: d.has(lambda e: e["basis"] == "record") or "HOLDS" in d.rel_types
                          or d.changed_read("Organization"),
    ("R4", "round trip"): lambda d: d.has(lambda e: e["kind"] == "PAYMENT") or "HOLDS" in d.rel_types,
    ("R4", "kickback"): lambda d: d.has(lambda e: e["kind"] in {"APPROVAL", "PAYMENT"}) or "HOLDS" in d.rel_types,
    ("R5", ""): lambda d: d.has(lambda e: e["basis"] == "testimony"),
    ("R6", ""): lambda d: d.has(lambda e: e["kind"] in {"APPROVAL", "INTEREST_DECLARATION"})
                          or bool(d.rel_types & {"DIRECTOR_OF", "OWNS", "RELATED_TO"}),
    ("R7", ""): lambda d: d.has(lambda e: e["kind"] == "APPROVAL") or d.changed_read("Person"),
    ("R8", ""): lambda d: d.has(lambda e: e["kind"] in {"FILE_ACCESS", "USB_MOUNT", "FILE_COPY"})
                          or "ISSUED_TO" in d.rel_types or d.changed_read("File") or d.changed_read("Device"),
    ("R9", ""): lambda d: d.has(lambda e: e["kind"] == "DENIAL") or bool(d.relations) or d.changed_read("Device"),
}


def snapshot(db, entity_ids) -> dict:
    """Properties of the entities the new documents mention, as they are before the import."""
    by_label: dict[str, list[str]] = {}
    for i in set(entity_ids):
        label = label_for_id(i)
        if label:
            by_label.setdefault(label, []).append(i)
    out = {}
    for label, ids in by_label.items():
        for r in graph.q(db, f"UNWIND $ids AS i MATCH (n:{label} {{id: i}}) RETURN n.id AS id, properties(n) AS p",
                         {"ids": ids}):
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


def delta(db, docs: list[str], before: dict, relations: list[dict]) -> Delta:
    """What the new documents wrote. `relations` are the admitted relations of their extractions,
    {type, a, b}, exactly the ones write_document() wrote."""
    events = graph.q(db, """
        UNWIND $docs AS doc MATCH (e:Event)-[:SOURCED_FROM]->(:Document {id: doc})
        RETURN DISTINCT e.id AS id, e.kind AS kind, e.basis AS basis, e.physical AS physical,
               e.interval_scope AS interval_scope""", {"docs": docs})
    after = snapshot(db, before)
    return Delta(docs=docs, events=events, relations=list(relations), changed=_changed(before, after))


def full_path_reason(db, d: Delta, replaced: list) -> str | None:
    """Why the reactive path must not be used, or None."""
    from .rules import rules_for, rules_sha256
    if replaced:
        return "a document was replaced: its old facts were removed"
    if d.changed.keys() & FULL_ENRICH_LABELS:
        return "a place or device changed: derived locations and on-site intervals must be rebuilt"
    if any("name" in keys for keys in d.changed.values()):
        return "an entity was renamed: finding titles and on-site summaries carry names"
    if any(r["type"] == "LOCATED_IN" for r in d.relations):
        return "a device location was added: derived locations must be rebuilt"
    last = graph.q(db, "MATCH (r:RuleRun) RETURN r.rules_sha256 AS sha ORDER BY r.audit_seq DESC LIMIT 1")
    if not last:
        return "the case has no earlier rule run"
    if last[0]["sha"] != rules_sha256(rules_for(db)):
        return "the rules changed since the last run"
    return None


def enrich_local(db, d: Delta) -> dict:
    """graph.ENRICH restricted to what the delta can change. Each query is the original, seeded."""
    queries = dict(graph.ENRICH)
    new_ids = [e["id"] for e in d.events]
    out = {}
    out["device_location"] = graph.q(db, """
        UNWIND $ids AS eid MATCH (e:Event {id: eid})-[:ON_DEVICE]->(:Device {kind: 'workstation'})-[:LOCATED_IN]->(l:Location)
        WHERE NOT EXISTS { (e)-[:AT]->(:Location) }
        MERGE (e)-[:AT]->(l)
        RETURN count(e) AS n""", {"ids": new_ids})[0]["n"]
    paid = queries["paid_projection"].replace("MATCH (e:Event {kind: 'PAYMENT'})",
                                              "UNWIND $ids AS eid MATCH (e:Event {id: eid, kind: 'PAYMENT'})", 1)
    assert paid != queries["paid_projection"], "paid_projection changed: update enrich_local"
    out["paid_projection"] = graph.q(db, paid, {"ids": [e["id"] for e in d.events if e["kind"] == "PAYMENT"]})[0]["n"]
    persons = graph.q(db, """UNWIND $ids AS eid MATCH (e:Event {id: eid})-[:INVOLVES]->(p:Person)
                             WHERE e.kind IN ['BADGE_IN', 'BADGE_OUT'] RETURN collect(DISTINCT p.id) AS p""",
                      {"ids": new_ids})[0]["p"]
    on_site = queries["on_site_intervals"].replace(ON_SITE_HEAD, ON_SITE_SEEDED_HEAD, 1)
    assert on_site != queries["on_site_intervals"], "on_site_intervals changed: update enrich_local"
    if persons:
        graph.forget_intervals(db, persons)
    rows = graph.q(db, on_site, {"persons": persons}) if persons else []
    out["on_site_intervals"] = rows[0]["n"] if rows else 0
    if persons:
        # the intervals of these people may have changed: the rules see them as new ON_SITE facts
        d.events.append({"id": "on_site", "kind": "ON_SITE", "basis": "record", "physical": True,
                         "interval_scope": "site"})
    return out


def touched_accounts(db, d: Delta) -> set[str]:
    pay = [e["id"] for e in d.events if e["kind"] == "PAYMENT"]
    # the endpoints of the PAID edges these payments project to, found through the event id index
    rows = graph.q(db, """UNWIND $ids AS eid MATCH (:Event {id: eid})-[:FROM_ACCOUNT|TO_ACCOUNT]->(a:Account)
                          RETURN collect(DISTINCT a.id) AS ids""", {"ids": pay})
    out = set(rows[0]["ids"]) if rows else set()
    return out | {r["b"] for r in d.relations if r["type"] == "HOLDS"}


def neighbourhood(db, seeds: set[str], radius: int = R4_RADIUS) -> set[str]:
    """Accounts within `radius` payment hops of the seeds, in either direction."""
    seen, frontier = set(seeds), set(seeds)
    for _ in range(radius):
        if not frontier:
            break
        nxt = graph.q(db, """UNWIND $ids AS i MATCH (:Account {id: i})-[:PAID]-(b:Account)
                             RETURN collect(DISTINCT b.id) AS ids""", {"ids": sorted(frontier)})[0]["ids"]
        frontier = set(nxt) - seen
        seen |= frontier
    return seen


def _stored(db) -> dict[tuple[str, str], list[dict]]:
    from .rules import load_findings
    out: dict[tuple[str, str], list[dict]] = {}
    for f in load_findings(db):
        f = dict(f, explanation=f.get("template_explanation") or f.get("explanation"))
        out.setdefault((f["rule"], f["facts"].get("check", "")), []).append(f)
    return out


def run(db, d: Delta) -> tuple[list[dict], dict]:
    """The findings a full run_rules() would return, computing only what the delta can change."""
    from .rules import (active_rules, order_findings, quarantine_unsupported, render_rule_rows, run_rules)
    started = time.perf_counter()
    if quarantine_unsupported(db):
        return run_rules(db), {"mode": "full", "reason": "facts were moved to quarantine before the rules ran"}
    stored = _stored(db)
    findings, ran, reused, info = [], [], [], {}
    for rule in active_rules(db):
        key = (rule.id, rule.check)
        trigger = TRIGGERS.get(key)
        name = rule.id + (":" + rule.check if rule.check else "")
        if trigger is not None and not trigger(d):
            findings.extend(stored.get(key, []))
            reused.append(name)
            continue
        if key == ("R4", "round trip") and rule.cypher.lstrip().startswith(R4_ROUND_TRIP_HEAD):
            touched = touched_accounts(db, d)
            seeds = neighbourhood(db, touched)
            cypher = R4_SEEDED_HEAD + rule.cypher.lstrip()[len(R4_ROUND_TRIP_HEAD):]
            rows = graph.q(db, cypher, dict(rule.params, seed_accounts=sorted(seeds))) if seeds else []
            kept = [f for f in stored.get(key, []) if not set(f["subjects"]) & touched]
            findings.extend(kept + render_rule_rows(db, rule, rows))
            info["r4_touched_accounts"], info["r4_searched_accounts"] = len(touched), len(seeds)
            ran.append(name + " (neighbourhood)")
            continue
        findings.extend(render_rule_rows(db, rule, graph.q(db, rule.cypher, rule.params)))
        ran.append(name)
    return order_findings(findings), {"mode": "reactive", "rules_run": ran, "rules_reused": reused, **info,
                                      "rule_seconds": round(time.perf_counter() - started, 4)}


def record(db, info: dict) -> None:
    audit.append(db, "reactive", info)
