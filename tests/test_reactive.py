# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""The reactive re-check (alibi/reactive.py) must leave the case exactly as the full re-check does.

Every comparison is of the whole graph, not only of the finding ids: every node and relationship
with every property (findings, their evidence and subject links, R10's CORROBORATES links, derived
PAID edges and ON_SITE intervals), apart from what records when and how the run happened (audit
entries, rule-run nodes, CaseMeta timestamps, a finding's first_seen time).
"""
import json
import shutil
from pathlib import Path

import pytest

from alibi import audit, graph, reactive
from alibi.integrity import check
from alibi.pipeline import ROOT, build, ingest_new
from alibi.rules import RULES, load_findings, run_rules, write_findings

CASE_FILES = sorted((ROOT / "case_files").glob("*.txt"))
UPLOAD = ROOT / "demo_upload" / "31_bank_statement_rustam_aliev_personal_2026-04.txt"
LEDGER = sorted((ROOT / "demo_ledger").glob("*.txt"))
QUIET = lambda *a: None


def fingerprint(path: Path) -> tuple[list[str], list[str]]:
    db = graph.connect(path, read_only=True)
    try:
        nodes = graph.q(db, "MATCH (n) WHERE NOT n:AuditEntry AND NOT n:RuleRun AND NOT n:CaseMeta "
                            "RETURN labels(n) AS l, properties(n) AS p")
        rels = graph.q(db, "MATCH (a)-[r]->(b) WHERE type(r) <> 'FROM_RUN' "
                           "RETURN a.id AS a, type(r) AS t, b.id AS b, properties(r) AS p")
    finally:
        db.close()
    out_nodes = sorted(json.dumps([n["l"], {k: v for k, v in n["p"].items() if k != "first_seen"}],
                                  sort_keys=True, default=str) for n in nodes)
    out_rels = sorted(json.dumps([r["a"], r["t"], r["b"], r["p"]], sort_keys=True, default=str) for r in rels)
    return out_nodes, out_rels


def base_case(tmp: Path, docs: list[Path], source: str = "ground_truth") -> Path:
    src = tmp / "src"
    src.mkdir()
    for p in docs:
        shutil.copy(p, src / p.name)
    case = tmp / "base.rl"
    build(src, case, source=source, log=QUIET)
    db = graph.connect(case)
    try:
        write_findings(db, run_rules(db))
    finally:
        db.close()
    return case


def both_ways(tmp: Path, case: Path, batches: list[list[Path]]) -> list[dict]:
    """Add the batches to two copies of `case`, one full and one reactive, comparing after each."""
    full, react = tmp / "full.rl", tmp / "react.rl"
    shutil.copy(case, full)
    shutil.copy(case, react)
    infos = []
    for i, batch in enumerate(batches):
        a = ingest_new(full, batch, llm=None, cache_dir=tmp / "c1", log=QUIET)
        b = ingest_new(react, batch, llm=None, cache_dir=tmp / "c2", log=QUIET, reactive=True)
        assert [f["id"] for f in a["new_findings"]] == [f["id"] for f in b["new_findings"]], i
        assert a["total_findings"] == b["total_findings"], i
        assert "reactive" not in a and b["reactive"]["mode"] in {"reactive", "full"}
        assert fingerprint(full) == fingerprint(react), (i, b["reactive"])
        infos.append(b["reactive"])
    return infos


@pytest.mark.parametrize("left_out", CASE_FILES + [UPLOAD], ids=lambda p: p.stem[:24])
def test_adding_any_document_back_gives_the_full_result(tmp_path, left_out):
    docs = [p for p in CASE_FILES if p != left_out]
    [info] = both_ways(tmp_path, base_case(tmp_path, docs), [[left_out]])
    if left_out.name.startswith("29_"):
        # the asset register places the workstation: events on it gain a location, so all of them are re-derived
        assert info["mode"] == "full" and "device was placed" in info["reason"]
    else:
        assert info["mode"] == "reactive", info
        assert len(info["rules_run"]) + len(info["rules_reused"]) == len(RULES)


def test_a_chain_of_reactive_imports_in_batches(tmp_path):
    """Several documents at once, and each import's stored findings feed the next one."""
    case = base_case(tmp_path, CASE_FILES[:8])
    rest = CASE_FILES[8:] + [UPLOAD]
    infos = both_ways(tmp_path, case, [rest[0:5], rest[5:6], rest[6:14], rest[14:20], rest[20:]])
    assert [i["mode"] for i in infos].count("reactive") >= 3, infos


def test_a_ledger_that_closes_a_round_trip(tmp_path):
    """The third ledger closes 101 -> 102 -> 103 -> 101: only accounts on cycles through the accounts
    it touches are searched, every other query keeps its stored rows."""
    case = base_case(tmp_path, LEDGER[:2], source="structured_ledger")
    db = graph.connect(case, read_only=True)
    try:
        assert not load_findings(db)
    finally:
        db.close()
    [info] = both_ways(tmp_path, case, [[LEDGER[2]]])
    assert info["mode"] == "reactive" and info["rules_run"] == ["R4:round trip (seeded)"], info
    assert info["r4_touched_accounts"] == 2 and info["r4_cycle_accounts"] == 3
    assert info["enrich"]["paid_projection"] == 1
    db = graph.connect(tmp_path / "react.rl", read_only=True)
    try:
        [f] = load_findings(db)
        assert check(db)["ok"]
        actions = [e["action"] for e in audit.trail(db)]
    finally:
        db.close()
    assert f["rule"] == "R4" and f["facts"]["ring"] == ["acct:zz0000000101", "acct:zz0000000102",
                                                       "acct:zz0000000103", "acct:zz0000000101"]
    assert actions[-3:] == ["import", "rules", "reactive"]


def test_a_transfer_already_booked_is_refused(tmp_path):
    case = base_case(tmp_path, LEDGER, source="structured_ledger")
    again = tmp_path / "again.txt"      # the onward transfer again, next to a new one: not a copy of a file
    again.write_text(LEDGER[1].read_text(encoding="utf-8")
                     + "2026-11-23T09:00:00+05:00|ZZ0000000104|ZZ0000000105|10.00|USD|BOOKED\n", encoding="utf-8")
    before = fingerprint(case)
    with pytest.raises(ValueError, match="already booked"):
        ingest_new(case, [again], llm=None, cache_dir=tmp_path / "c", log=QUIET, reactive=True)
    assert fingerprint(case) == before


def _tamper(case: Path, cypher: str) -> None:
    db = graph.connect(case)
    try:
        db.execute(cypher)
    finally:
        db.close()


@pytest.mark.parametrize("tamper, reason", [
    ("MATCH (r:RuleRun) DETACH DELETE r", "no earlier rule run"),
    ("MATCH (r:RuleRun) SET r.rules_sha256 = 'other'", "rule queries changed"),
    ("MATCH (r:RuleRun) SET r.rules_source_sha256 = 'other'", "code that words the findings changed"),
])
def test_the_full_path_runs_when_the_stored_findings_cannot_be_trusted(tmp_path, tamper, reason):
    case = base_case(tmp_path, CASE_FILES[:-1])
    _tamper(case, tamper)
    [info] = both_ways(tmp_path, case, [[CASE_FILES[-1]]])
    assert info["mode"] == "full" and reason in info["reason"], info


def test_facts_changed_after_the_last_rule_run(tmp_path):
    case = base_case(tmp_path, CASE_FILES[:-1])
    db = graph.connect(case)
    try:
        audit.append(db, "import", {"note": "facts written without a rule run"})
    finally:
        db.close()
    [info] = both_ways(tmp_path, case, [[CASE_FILES[-1]]])
    assert info["mode"] == "full" and "facts changed after the last rule run" in info["reason"]


def test_a_replaced_document_takes_the_full_path(tmp_path):
    case = base_case(tmp_path, CASE_FILES)
    changed = tmp_path / CASE_FILES[17].name
    changed.write_text(CASE_FILES[17].read_text(encoding="utf-8") + "\nAddendum: no further remarks.\n",
                       encoding="utf-8")
    # the reference extraction is for the original text only: the new version gets the same facts from a cache
    from alibi.extract import save_raw_cache
    from alibi.pipeline import load_reference
    for cache in ("c1", "c2"):
        save_raw_cache(tmp_path / cache, changed.stem, load_reference(changed.stem), changed.read_text(encoding="utf-8"),
                       {"model": "test"})
    [info] = both_ways(tmp_path, case, [[changed]])
    assert info["mode"] == "full" and "replaced" in info["reason"]


def test_every_trigger_names_a_rule_query():
    keys = {(r.id, r.check) for r in RULES}
    assert set(reactive.TRIGGERS) <= keys
    assert keys - set(reactive.TRIGGERS) == set(), "a query without a trigger always runs; give it one"


def test_the_seeded_queries_follow_the_originals():
    """The seeded enrichment and R4 queries are the originals with a new first line: if an original
    changes, the seeding must fail loudly rather than run an outdated copy."""
    enrich = dict(graph.ENRICH)
    for name, head, seeded in (("device_location", reactive.DEVICE_HEAD, reactive.DEVICE_SEEDED_HEAD),
                               ("paid_projection", reactive.PAID_HEAD, reactive.PAID_SEEDED_HEAD),
                               ("on_site_intervals", reactive.ON_SITE_HEAD, reactive.ON_SITE_SEEDED_HEAD)):
        out = reactive._seeded(enrich[name], head, seeded)
        assert out.replace(seeded, head, 1) == enrich[name]
    with pytest.raises(RuntimeError):
        reactive._seeded("MATCH (x) RETURN x", reactive.PAID_HEAD, reactive.PAID_SEEDED_HEAD)
    r4 = next(r for r in RULES if (r.id, r.check) == ("R4", "round trip"))
    assert r4.cypher.lstrip().startswith(reactive.R4_ROUND_TRIP_HEAD)
