# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""The reactive `add` must give exactly the findings of the full re-run.

Every document of the bundled case is left out of a build and then added back, once with the full
re-run and once reactively: the findings, their R10 links and the NEW markers must be identical. The
same holds on a synthetic ledger where the new file closes a money round trip, and every case the
reactive reasoning does not cover must take the full path and say why."""
import shutil
import sys
from pathlib import Path

import pytest

from alibi import graph, reactive
from alibi.pipeline import build, ingest_new
from alibi.rules import load_findings, run_rules, write_findings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from benchmark_ledger import generate  # noqa: E402
from benchmark_reactive import new_ledger  # noqa: E402

CASE_FILES = sorted((ROOT / "case_files").glob("*.txt"))
UPLOAD = ROOT / "demo_upload" / "31_bank_statement_rustam_aliev_personal_2026-04.txt"
QUIET = lambda *a: None  # noqa: E731
# adds a workstation location, from which earlier events take their place: rebuilt by the full path
FULL_PATH_DOCS = {"29_it_asset_register_extract": "device location"}


def view(case: Path) -> dict:
    db = graph.connect(case, read_only=True)
    try:
        rows = load_findings(db)
    finally:
        db.close()
    return {f["id"]: {"rule": f["rule"], "title": f["title"], "severity": f["severity"], "facts": f["facts"],
                      "explanation": f["explanation"], "template": f.get("template_explanation"),
                      "rule_sha256": f.get("rule_sha256"), "evidence": sorted(f["evidence"]),
                      "subjects": sorted(f["subjects"]), "corroborations": f.get("corroborations"),
                      "corroborated_by": sorted((c["id"], c["score"], c["independent"], tuple(c["entities"] or []))
                                                for c in f["corroborated_by"])}
            for f in rows}


def base_case(tmp: Path, docs: list[Path], source="ground_truth", rules=True) -> Path:
    src = tmp / "src"
    src.mkdir()
    for p in docs:
        shutil.copy(p, src / p.name)
    out = tmp / "base.rl"
    build(src, out, source=source, log=QUIET)
    if rules:
        db = graph.connect(out)
        try:
            write_findings(db, run_rules(db))
        finally:
            db.close()
    return out


def add_both(tmp: Path, base: Path, files: list[Path]) -> dict:
    out = {}
    for mode in ("full", "reactive"):
        case = tmp / f"{mode}.rl"
        shutil.copy(base, case)
        rep = ingest_new(case, files, source="llm", cache_dir=tmp / f"cache_{mode}", log=QUIET, reactive=mode == "reactive")
        out[mode] = (rep, view(case))
    return out


def assert_same(res: dict) -> None:
    (full_rep, full), (react_rep, react) = res["full"], res["reactive"]
    assert react == full
    assert [f["id"] for f in react_rep["new_findings"]] == [f["id"] for f in full_rep["new_findings"]]
    assert react_rep["total_findings"] == full_rep["total_findings"]


@pytest.mark.parametrize("doc", CASE_FILES + [UPLOAD], ids=lambda p: p.stem[:40])
def test_reactive_add_equals_full_add(tmp_path, doc):
    docs = [p for p in CASE_FILES if p != doc]
    res = add_both(tmp_path, base_case(tmp_path, docs), [doc])
    assert_same(res)
    check = res["reactive"][0]["rule_check"]
    if doc.stem in FULL_PATH_DOCS:
        assert check["mode"] == "full" and FULL_PATH_DOCS[doc.stem] in check["reason"]
    else:
        from alibi.rules import RULES
        assert check["mode"] == "reactive", check
        assert len(check["rules_run"]) + len(check["rules_reused"]) == len(RULES)


def test_equality_check_catches_a_wrong_trigger(tmp_path, monkeypatch):
    """With every rule wrongly declared untouched, adding the badge log back must not match."""
    doc = next(p for p in CASE_FILES if p.stem.startswith("16_"))
    base = base_case(tmp_path, [p for p in CASE_FILES if p != doc])
    monkeypatch.setattr(reactive, "TRIGGERS", {k: (lambda d: False) for k in reactive.TRIGGERS})
    res = add_both(tmp_path, base, [doc])
    assert res["reactive"][0]["rule_check"]["mode"] == "reactive"
    assert res["reactive"][1] != res["full"][1]


def test_new_ledger_closing_a_round_trip(tmp_path):
    src = tmp_path / "ledgers"
    src.mkdir()
    generate(src, 300)
    base = tmp_path / "base.rl"
    build(src, base, source="structured_ledger", log=QUIET)
    db = graph.connect(base)
    write_findings(db, run_rules(db))
    accounts = graph.q(db, "MATCH (a:Account) RETURN count(a) AS n")[0]["n"]
    db.close()
    extra = tmp_path / "ledger_new.txt"
    new_ledger(extra)
    res = add_both(tmp_path, base, [extra])
    assert_same(res)
    rep = res["reactive"][0]
    assert rep["documents"][0]["source"] == "structured:alibi-ledger-v1"
    assert [f["title"].lower().count("zz9000000001") for f in rep["new_findings"]] == [1]
    check = rep["rule_check"]
    assert check["mode"] == "reactive"
    assert 0 < check["r4_searched_accounts"] < accounts


def test_a_transfer_already_booked_stops_the_import(tmp_path):
    src = tmp_path / "ledgers"
    src.mkdir()
    generate(src, 200)
    base = tmp_path / "base.rl"
    build(src, base, source="structured_ledger", log=QUIET)
    first = sorted(src.glob("*.txt"))[0].read_text(encoding="utf-8").splitlines()
    again = tmp_path / "ledger_again.txt"
    again.write_text("\n".join(first[:3] + ["2026-11-25T09:00:00+05:00|ZZ7000000001|ZZ7000000002|5.00|USD|BOOKED"])
                     + "\n", encoding="utf-8")
    count = "MATCH (d:Document) RETURN count(d) AS docs, COUNT { (:Event {kind: 'PAYMENT'}) } AS payments"
    db = graph.connect(base, read_only=True)
    before = graph.q(db, count)
    db.close()
    with pytest.raises(ValueError, match="already booked"):
        ingest_new(base, [again], source="llm", cache_dir=tmp_path / "cache", log=QUIET, reactive=True)
    db = graph.connect(base, read_only=True)
    assert graph.q(db, count) == before
    db.close()


def test_full_path_when_the_reasoning_does_not_cover_the_change(tmp_path):
    src = tmp_path / "ledgers"
    src.mkdir()
    generate(src, 200)
    # no earlier rule run: nothing to reuse
    base = tmp_path / "base.rl"
    build(src, base, source="structured_ledger", log=QUIET)
    extra = tmp_path / "ledger_new.txt"
    new_ledger(extra)
    rep = ingest_new(base, [extra], source="llm", cache_dir=tmp_path / "c1", log=QUIET, reactive=True)
    assert rep["rule_check"]["mode"] == "full" and "no earlier rule run" in rep["rule_check"]["reason"]
    # a replaced document: its old facts were removed
    extra.write_text(extra.read_text(encoding="utf-8")
                     + "2026-11-26T09:00:00+05:00|ZZ7100000001|ZZ7100000002|9.00|USD|BOOKED\n", encoding="utf-8")
    rep = ingest_new(base, [extra], source="llm", cache_dir=tmp_path / "c2", log=QUIET, reactive=True)
    assert rep["replaced"] and rep["rule_check"]["mode"] == "full"
    assert "replaced" in rep["rule_check"]["reason"]
    # the rules changed since the last run
    db = graph.connect(base)
    db.execute("MATCH (r:RuleRun) SET r.rules_sha256 = 'an older rule set'")
    db.close()
    from alibi.structured_ledger import COLUMNS, HEADER
    more = tmp_path / "ledger_more.txt"
    more.write_text(f"{HEADER}\n{COLUMNS}\n2026-11-27T09:00:00+05:00|ZZ7200000001|ZZ7200000002|9.00|USD|BOOKED\n",
                    encoding="utf-8")
    rep = ingest_new(base, [more], source="llm", cache_dir=tmp_path / "c3", log=QUIET, reactive=True)
    assert rep["rule_check"]["mode"] == "full" and "rules changed" in rep["rule_check"]["reason"]


def test_reactive_run_is_recorded_in_the_audit_log(tmp_path):
    src = tmp_path / "ledgers"
    src.mkdir()
    generate(src, 200)
    base = tmp_path / "base.rl"
    build(src, base, source="structured_ledger", log=QUIET)
    db = graph.connect(base)
    write_findings(db, run_rules(db))
    db.close()
    extra = tmp_path / "ledger_new.txt"
    new_ledger(extra)
    ingest_new(base, [extra], source="llm", cache_dir=tmp_path / "c", log=QUIET, reactive=True)
    from alibi import audit
    db = graph.connect(base, read_only=True)
    try:
        trail = audit.trail(db)
        problems = audit.verify_trail(db)
    finally:
        db.close()
    assert [a["action"] for a in trail[-3:]] == ["import", "rules", "reactive"]
    assert trail[-1]["details"]["mode"] == "reactive" and trail[-1]["details"]["rules_run"]
    assert problems == []
