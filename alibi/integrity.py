# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""`alibi check`: does a case file still hold what ALIBI guarantees? (roadmap 1.4, section 15)

Each check counts violations and shows up to 10 examples; the case passes when every count is 0.
Useful after a build, an import, or a change made with another tool. Read-only.
"""
from __future__ import annotations

import hashlib
import re
import time

from . import audit, graph
from .extract import ground_quote
from .names import possible_same
from .rules import INADMISSIBLE_EVENTS, rules_for, rules_sha256
from .schema import RELATION_TYPES, SCHEMA_VERSION
from .settings import SettingsError, from_db

EXAMPLES = 10


def _result(name: str, what: str, bad: list[str]) -> dict:
    return {"check": name, "what": what, "ok": not bad, "violations": len(bad), "examples": bad[:EXAMPLES]}


def possible_same_entities(db) -> list[dict]:
    """People or companies whose names are close and that stayed separate: {a, a_name, b, b_name}. A person
    decides; nothing is merged here. Two people a document relates to each other are left out."""
    rows = graph.q(db, "MATCH (n) WHERE n:Person OR n:Organization RETURN n.id AS id, coalesce(n.name, n.id) AS name, "
                       "coalesce(n.aliases, []) AS aliases ORDER BY id")
    ties = {frozenset((r["a"], r["b"])) for r in graph.q(
        db, "MATCH (a:Person)-[:RELATED_TO]->(b:Person) RETURN a.id AS a, b.id AS b")}
    name = {r["id"]: r["name"] for r in rows}
    pairs = possible_same([{"id": r["id"], "names": [r["name"], *r["aliases"]]} for r in rows], ties)
    return [{"a": a, "a_name": name[a], "b": b, "b_name": name[b]} for a, b in pairs]


def _quoted_on_line(quote, lines: list[str], line) -> bool:
    # The reference algorithm prefers this line over any other exact single-line
    # occurrence. The common case can therefore be proved without scanning all lines.
    # Keep the original search for multiline, fuzzy and unusual/missing line numbers.
    if quote and type(line) is int and 1 <= line <= len(lines):
        q = re.sub(r"\s+", " ", quote).strip().lower()
        if q and q in re.sub(r"\s+", " ", lines[line - 1]).strip().lower():
            return True
    found, ok = ground_quote(quote, lines, prefer=lambda n: n == line)
    return ok and found == line


def _paid_edges_without_payments(db) -> list[str]:
    """Same existential condition as the previous correlated Cypher query.

    Scan payment event IDs once, then check every PAID edge between accounts.
    NULL cannot match in Cypher, and one violation per edge is preserved.
    No change to the rule engine, graph or admission policy.
    """
    ids = {r["id"] for r in graph.q(db, "MATCH (e:Event {kind: 'PAYMENT'}) RETURN e.id AS id")
           if r["id"] is not None}
    return [str(r["e"]) for r in graph.q(db, "MATCH (:Account)-[p:PAID]->(:Account) RETURN p.event_id AS e")
            if r["e"] is None or r["e"] not in ids]


def _documents_vs_trail(docs: list[dict], entries: list[dict]) -> list[str]:
    """Each document against the build and import entries that added it. The last entry to record a
    document gives the SHA-256 its text must have now; the versions an import replaced must be ones an
    earlier entry recorded; a document an entry records must still be in the case (ALIBI never removes
    one: a new version replaces the old in place)."""
    recorded: dict[str, list[tuple[int, str | None]]] = {}
    for e in entries:
        if e["action"] in ("build", "import"):
            for d in e["details"].get("documents") or []:
                if isinstance(d, dict) and d.get("id"):
                    recorded.setdefault(d["id"], []).append((e["seq"], d.get("sha256")))
    bad, present = [], set()
    for d in docs:
        present.add(d["id"])
        history = recorded.get(d["id"])
        if not history:
            bad.append(f"{d['id']}: no build or import entry records it")
            continue
        seq, sha = history[-1]
        if sha != d["sha"]:
            bad.append(f"{d['id']}: its text has SHA-256 {str(d['sha'])[:12]}, audit entry {seq} recorded "
                       f"{str(sha)[:12]}")
        earlier = {s for _, s in history[:-1]}
        bad += [f"{d['id']}: earlier version {str(old)[:12]} is not in the audit trail"
                for old in d["previous"] or [] if old not in earlier]
    bad += [f"{doc_id}: recorded by audit entry {history[-1][0]}, not in the case"
            for doc_id, history in recorded.items() if doc_id not in present]
    return bad


def _by_hand_vs_trail(db, entries: list[dict]) -> list[str]:
    """Facts marked as entered by a person that no entry of the audit trail records."""
    recorded = {(x.get("document"), x.get("line"), x.get("by")) for e in entries if e["action"] == "enter"
                for x in e["details"].get("entries") or [] if isinstance(x, dict)}
    rows = graph.q(db, "MATCH (e:Event)-[s:SOURCED_FROM]->(d:Document) WHERE s.entered_by IS NOT NULL "
                       "RETURN e.id AS id, d.id AS doc, s.line AS line, s.entered_by AS by ORDER BY id")
    rows += graph.q(db, "MATCH (a)-[r]->(b) WHERE type(r) IN $types AND r.entered_by IS NOT NULL RETURN a.id + ' -' + type(r) + '-> ' + b.id AS id, "
                        "r.doc AS doc, r.line AS line, r.entered_by AS by ORDER BY id", {"types": sorted(RELATION_TYPES)})
    return [f"{r['id']} [{r['doc']}:{r['line']}] by {r['by']}" for r in rows if (r["doc"], r["line"], r["by"]) not in recorded]


def _settings_vs_trail(db, entries: list[dict]) -> tuple[list[str], object]:
    """(problems, the settings or None). A threshold changed in the file by hand changes what the rules find."""
    try:
        settings = from_db(db)
    except (SettingsError, ValueError, KeyError) as e:
        return [str(e)], None
    recorded = [e["details"].get("settings_sha256") for e in entries if e["action"] in ("build", "settings")]
    last = next((sha for sha in reversed(recorded) if sha), None)
    stored = graph.q(db, "MATCH (m:CaseMeta {id: 'meta'}) RETURN m.settings_json AS json")
    has = bool(stored and stored[0]["json"])
    if last and not has:
        return ["the audit trail records the settings of this case, the case file no longer has them"], settings
    if has and last != settings.sha256:
        return [f"the stored settings have SHA-256 {settings.sha256[:12]}…, the audit trail recorded {(last or 'none')[:12]}"], settings
    return [], settings


def check(db, *, observe=None) -> dict:
    """Read-only checks; optional observer receives section name and elapsed seconds."""
    started = time.perf_counter()
    def measured(name, what, bad):
        nonlocal started
        result = _result(name, what, bad)
        if observe is not None:
            observe(name, time.perf_counter() - started)
        started = time.perf_counter()
        return result

    docs = graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.text AS text, d.sha256 AS sha, "
                       "d.previous_sha256 AS previous")
    lines = {d["id"]: (d["text"] or "").splitlines() for d in docs}
    out = []

    bad = [d["id"] for d in docs if not d["sha"] or hashlib.sha256((d["text"] or "").encode()).hexdigest() != d["sha"]]
    out.append(measured("document_hashes", "the stored text of each document gives its recorded SHA-256", bad))

    bad = [r["id"] for r in graph.q(db, "MATCH (e:Event) WHERE coalesce(e.derived, false) = false AND NOT EXISTS "
                                        "{ (e)-[:SOURCED_FROM]->(:Document) } RETURN e.id AS id")]
    out.append(measured("events_have_sources", "every event read from a document is linked to that document", bad))

    bad = [r["id"] for r in graph.q(db, "MATCH (e:Event) WHERE e.derived = true AND NOT EXISTS "
                                        "{ (e)-[:DERIVED_FROM]->(:Event) } RETURN e.id AS id")]
    out.append(measured("derived_events_have_parents", "every derived event (on-site interval) is linked to the "
                       "events it comes from", bad))

    bad = [f"{r['id']} [{r['doc']}]" for r in graph.q(db, INADMISSIBLE_EVENTS)]
    out.append(measured("events_admissible", "no event its document does not support (not admissible, quote not "
                       "found, or date, time or UTC offset not verified)", bad))

    bad = [f"{r['id']} [{r['doc']}:{r['line']}]" for r in graph.q(
        db, "MATCH (e:Event)-[s:SOURCED_FROM]->(d:Document) RETURN e.id AS id, d.id AS doc, s.quote AS quote, "
            "s.line AS line") if not _quoted_on_line(r["quote"], lines.get(r["doc"], []), r["line"])]
    bad += [f"{r['a']} -{r['type']}-> {r['b']} [{r['doc']}:{r['line']}]" for r in graph.q(
        db, "MATCH (a)-[x]->(b) WHERE type(x) IN $types AND x.doc IS NOT NULL RETURN a.id AS a, type(x) AS type, "
            "b.id AS b, x.doc AS doc, x.quote AS quote, x.line AS line", {"types": sorted(RELATION_TYPES)})
            if not _quoted_on_line(r["quote"], lines.get(r["doc"], []), r["line"])]
    out.append(measured("quotes_in_documents", "the quote behind every event and relation is in its document, on "
                       "the recorded line", bad))

    bad = [r["id"] for r in graph.q(db, "MATCH (x:Quarantine) WHERE EXISTS { (x)--() } RETURN x.id AS id")]
    out.append(measured("quarantine_isolated", "items held back for review have no edges, so no rule or path "
                       "can use them", bad))

    bad = _paid_edges_without_payments(db)
    out.append(measured("paid_edges_have_payments", "every PAID edge comes from a payment event in the graph", bad))

    bad = [r["id"] for r in graph.q(db, "MATCH (f:Finding) WHERE NOT EXISTS { (f)-[:EVIDENCE]->(:Event) } "
                                        "RETURN f.id AS id")]
    bad += [f"{r['id']} -> {r['label']}" for r in graph.q(db, "MATCH (f:Finding)-[:EVIDENCE]->(n) WHERE NOT n:Event "
                                                              "RETURN f.id AS id, labels(n)[0] AS label")]
    out.append(measured("findings_have_evidence", "every finding rests on events, never on held-back items", bad))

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
    out.append(measured("findings_have_rule_run", "every finding links to the last rule run, which recorded how "
                       "many findings it produced", bad))

    entries = audit.trail(db)
    bad = audit.verify_trail(db) if entries else ["no audit trail: the case was built before ALIBI kept one "
                                                  "(rebuild it)"]
    seqs = {e["seq"] for e in entries}
    bad += [f"{r['id']} refers to audit entry {r['seq']}, which is missing" for r in runs if r["seq"] not in seqs]
    out.append(measured("audit_trail", "the audit trail is numbered without gaps, each entry follows the one before "
                       "it and still gives its SHA-256", bad))

    out.append(measured("documents_in_audit_trail", "every document has the SHA-256 the last build or import that "
                       "added it recorded, and every document those entries record is in the case",
                       _documents_vs_trail(docs, entries)))

    out.append(measured("hand_facts_in_audit_trail", "every fact entered by a person is in the audit trail, with the name "
                       "of that person", _by_hand_vs_trail(db, entries)))

    bad, settings = _settings_vs_trail(db, entries)
    out.append(measured("settings_in_audit_trail", "the time zone, places and rule thresholds of the case are the ones "
                       "the audit trail recorded when they were set", bad))

    warnings = []
    version = graph.schema_version(db)
    if version > SCHEMA_VERSION:
        warnings.append(f"made by a newer version (layout {version}, known up to {SCHEMA_VERSION}): read it, do not change it")
    notes = graph.q(db, "MATCH (e:Event) WHERE e.review IS NOT NULL RETURN e.id AS id, e.review AS note ORDER BY id")
    if notes:
        warnings.append(f"{len(notes)} event(s) carry a note for the reviewer, e.g. {notes[0]['id']}: {notes[0]['note']}")
    same = possible_same_entities(db)
    if same:
        warnings.append(f"{len(same)} pair(s) may be one person or company under two names, not merged: "
                        + "; ".join(f"{p['a_name']} ({p['a']}) ~ {p['b_name']} ({p['b']})" for p in same[:5]))
    if settings is not None and runs and runs[-1]["sha"] != rules_sha256(rules_for(db)):
        warnings.append("the rules changed since the last run: run `python -m alibi detect` to recompute the findings")
    if n_findings and not runs:
        warnings.append("findings without any rule run: computed before ALIBI recorded rule runs")
    counts = {"documents": len(docs), "events": graph.q(db, "MATCH (e:Event) RETURN count(e) AS n")[0]["n"],
              "findings": n_findings, "held_back": graph.q(db, "MATCH (x:Quarantine) RETURN count(x) AS n")[0]["n"],
              "audit_entries": len(entries), "rule_runs": len(runs)}
    return {"ok": all(c["ok"] for c in out), "checks": out, "warnings": warnings, "counts": counts}
