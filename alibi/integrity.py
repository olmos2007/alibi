"""`alibi check`: does a case file still hold what ALIBI guarantees? (roadmap 1.4, section 15)

Each check counts violations and shows up to 10 examples; the case passes when every count is 0.
Useful after a build, an import, or a change made with another tool. Read-only.
"""
from __future__ import annotations

import hashlib

from . import audit, graph
from .extract import ground_quote
from .rules import INADMISSIBLE_EVENTS, rules_sha256
from .schema import RELATION_TYPES

EXAMPLES = 10


def _result(name: str, what: str, bad: list[str]) -> dict:
    return {"check": name, "what": what, "ok": not bad, "violations": len(bad), "examples": bad[:EXAMPLES]}


def _quoted_on_line(quote, lines: list[str], line) -> bool:
    found, ok = ground_quote(quote, lines, prefer=lambda n: n == line)
    return ok and found == line


def check(db) -> dict:
    docs = graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.text AS text, d.sha256 AS sha")
    lines = {d["id"]: (d["text"] or "").splitlines() for d in docs}
    out = []

    bad = [d["id"] for d in docs if not d["sha"] or hashlib.sha256((d["text"] or "").encode()).hexdigest() != d["sha"]]
    out.append(_result("document_hashes", "the stored text of each document gives its recorded SHA-256", bad))

    bad = [r["id"] for r in graph.q(db, "MATCH (e:Event) WHERE coalesce(e.derived, false) = false AND NOT EXISTS "
                                        "{ (e)-[:SOURCED_FROM]->(:Document) } RETURN e.id AS id")]
    out.append(_result("events_have_sources", "every event read from a document is linked to that document", bad))

    bad = [r["id"] for r in graph.q(db, "MATCH (e:Event) WHERE e.derived = true AND NOT EXISTS "
                                        "{ (e)-[:DERIVED_FROM]->(:Event) } RETURN e.id AS id")]
    out.append(_result("derived_events_have_parents", "every derived event (on-site interval) is linked to the "
                       "events it comes from", bad))

    bad = [f"{r['id']} [{r['doc']}]" for r in graph.q(db, INADMISSIBLE_EVENTS)]
    out.append(_result("events_admissible", "no event its document does not support (not admissible, quote not "
                       "found, or date, time or UTC offset not verified)", bad))

    bad = [f"{r['id']} [{r['doc']}:{r['line']}]" for r in graph.q(
        db, "MATCH (e:Event)-[s:SOURCED_FROM]->(d:Document) RETURN e.id AS id, d.id AS doc, s.quote AS quote, "
            "s.line AS line") if not _quoted_on_line(r["quote"], lines.get(r["doc"], []), r["line"])]
    bad += [f"{r['a']} -{r['type']}-> {r['b']} [{r['doc']}:{r['line']}]" for r in graph.q(
        db, "MATCH (a)-[x]->(b) WHERE type(x) IN $types AND x.doc IS NOT NULL RETURN a.id AS a, type(x) AS type, "
            "b.id AS b, x.doc AS doc, x.quote AS quote, x.line AS line", {"types": sorted(RELATION_TYPES)})
            if not _quoted_on_line(r["quote"], lines.get(r["doc"], []), r["line"])]
    out.append(_result("quotes_in_documents", "the quote behind every event and relation is in its document, on "
                       "the recorded line", bad))

    bad = [r["id"] for r in graph.q(db, "MATCH (x:Quarantine) WHERE EXISTS { (x)--() } RETURN x.id AS id")]
    out.append(_result("quarantine_isolated", "items held back for review have no edges, so no rule or path "
                       "can use them", bad))

    bad = [str(r["e"]) for r in graph.q(db, "MATCH (:Account)-[p:PAID]->(:Account) WHERE NOT EXISTS { MATCH "
                                            "(e:Event {kind: 'PAYMENT'}) WHERE e.id = p.event_id } "
                                            "RETURN p.event_id AS e")]
    out.append(_result("paid_edges_have_payments", "every PAID edge comes from a payment event in the graph", bad))

    bad = [r["id"] for r in graph.q(db, "MATCH (f:Finding) WHERE NOT EXISTS { (f)-[:EVIDENCE]->(:Event) } "
                                        "RETURN f.id AS id")]
    bad += [f"{r['id']} -> {r['label']}" for r in graph.q(db, "MATCH (f:Finding)-[:EVIDENCE]->(n) WHERE NOT n:Event "
                                                              "RETURN f.id AS id, labels(n)[0] AS label")]
    out.append(_result("findings_have_evidence", "every finding rests on events, never on held-back items", bad))

    runs = graph.q(db, "MATCH (r:RuleRun) RETURN r.id AS id, r.findings AS n, r.audit_seq AS seq, "
                       "r.rules_sha256 AS sha ORDER BY r.audit_seq")
    n_findings = graph.q(db, "MATCH (f:Finding) RETURN count(f) AS n")[0]["n"]
    bad = [r["id"] for r in graph.q(db, "MATCH (f:Finding) WHERE NOT EXISTS { (f)-[:FROM_RUN]->(:RuleRun) } "
                                        "RETURN f.id AS id")]
    if runs:
        last = runs[-1]
        bad += [f"{r['id']} is from {r['run']}, not the last run {last['id']}" for r in graph.q(
            db, "MATCH (f:Finding)-[:FROM_RUN]->(r:RuleRun) WHERE r.id <> $id RETURN f.id AS id, r.id AS run",
            {"id": last["id"]})]
        if last["n"] != n_findings:
            bad.append(f"{last['id']} produced {last['n']} findings, the case has {n_findings}")
    out.append(_result("findings_have_rule_run", "every finding links to the last rule run, which recorded how "
                       "many findings it produced", bad))

    entries = audit.trail(db)
    bad = audit.verify_trail(db) if entries else ["no audit trail: the case was built before ALIBI kept one "
                                                  "(rebuild it)"]
    seqs = {e["seq"] for e in entries}
    bad += [f"{r['id']} refers to audit entry {r['seq']}, which is missing" for r in runs if r["seq"] not in seqs]
    out.append(_result("audit_trail", "the audit trail is numbered without gaps, each entry follows the one before "
                       "it and still gives its SHA-256", bad))

    warnings = []
    if runs and runs[-1]["sha"] != rules_sha256():
        warnings.append("the rules changed since the last run: run `python -m alibi detect` to recompute the findings")
    if n_findings and not runs:
        warnings.append("findings without any rule run: computed before ALIBI recorded rule runs")
    counts = {"documents": len(docs), "events": graph.q(db, "MATCH (e:Event) RETURN count(e) AS n")[0]["n"],
              "findings": n_findings, "held_back": graph.q(db, "MATCH (x:Quarantine) RETURN count(x) AS n")[0]["n"],
              "audit_entries": len(entries), "rule_runs": len(runs)}
    return {"ok": all(c["ok"] for c in out), "checks": out, "warnings": warnings, "counts": counts}
