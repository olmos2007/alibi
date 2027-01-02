# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""An import or a rule run lands in the case file whole, or not at all (ALIBI 2.0 pre-audit, A1).

Before this, ingest_new() wrote each file as soon as it was extracted, and the audit entry and the rule
run came after the loop. When the second of two files could not be extracted, the first stayed in
case.rl with its events but with no audit record and no rule run, and `alibi check` passed. A rule
run (`alibi detect`, the app's re-check) deleted the old findings before writing the new ones, so a
failure in between left the case with some or none of them."""
import argparse

import pytest

from alibi import audit, graph, integrity, rules
from alibi.pipeline import ROOT, build, building_path, ingest_new
from alibi.rules import run_rules, write_findings

UPLOAD = ROOT / "demo_upload" / "31_bank_statement_rustam_aliev_personal_2026-04.txt"
QUIET = {"log": lambda *a: None}


@pytest.fixture
def case(tmp_path):
    out = tmp_path / "case.rl"
    build(ROOT / "case_files", out, source="ground_truth", **QUIET)
    db = graph.connect(out)
    try:
        write_findings(db, run_rules(db))
        db.execute("MATCH (f:Finding {rule: 'R6'}) SET f.explanation = 'kept', f.explanation_source = 'llm:test'")
    finally:
        db.close()
    return out


def snapshot(path) -> dict:
    """What an import changes: every label and edge count, the audit trail, the findings."""
    db = graph.connect(path, read_only=True)
    try:
        return {"stats": graph.stats(db), "trail": [(e["seq"], e["action"], e["sha"]) for e in audit.trail(db)],
                "findings": graph.q(db, "MATCH (f:Finding) RETURN f.id AS id, f.explanation AS ex ORDER BY id"),
                "documents": sorted(r["id"] for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id")),
                "meta": graph.q(db, "MATCH (m:CaseMeta) RETURN m {.*} AS m")}
    finally:
        db.close()


def unknown_note(tmp_path):
    note = tmp_path / "99_unknown_note.txt"
    note.write_text("Note: R. Aliev met the vendor on 2026-04-30 at 10:00.\n", encoding="utf-8")
    return note


def test_an_import_that_stops_on_its_second_file_leaves_the_case_unchanged(case, tmp_path):
    before = snapshot(case)
    with pytest.raises(RuntimeError, match="99_unknown_note: no local LLM reachable"):
        ingest_new(case, [UPLOAD, unknown_note(tmp_path)], source="llm", cache_dir=tmp_path / "cache", **QUIET)
    assert snapshot(case) == before
    db = graph.connect(case, read_only=True)
    try:
        assert integrity.check(db)["ok"]
    finally:
        db.close()
    # the file that was fine is added in full on its own, and recorded as added, not as skipped
    rep = ingest_new(case, [UPLOAD], source="llm", cache_dir=tmp_path / "cache", **QUIET)
    assert [d["id"] for d in rep["documents"]] == [UPLOAD.stem] and not rep["skipped"]
    db = graph.connect(case, read_only=True)
    try:
        last = audit.trail(db)[-2]                     # the import, then the rule run it started
        assert last["action"] == "import" and [d["id"] for d in last["details"]["documents"]] == [UPLOAD.stem]
    finally:
        db.close()


def test_a_failure_while_writing_rolls_the_whole_import_back(case, tmp_path, monkeypatch):
    """The documents are written, the old findings deleted and the new ones created; then the run
    fails. All of it is undone, including the findings and the explanation kept on one of them."""
    before = snapshot(case)
    real = rules.write_findings

    def write_then_fail(db, findings):
        real(db, findings)
        raise OSError("disk full (simulated)")
    monkeypatch.setattr(rules, "write_findings", write_then_fail)
    with pytest.raises(OSError, match="simulated"):
        ingest_new(case, [UPLOAD], source="llm", cache_dir=tmp_path / "cache", **QUIET)
    after = snapshot(case)
    assert after == before
    assert {"id": next(f["id"] for f in after["findings"] if f["ex"] == "kept"), "ex": "kept"} in after["findings"]


def test_a_failed_import_leaves_the_case_usable(case, tmp_path):
    with pytest.raises(RuntimeError):
        ingest_new(case, [UPLOAD, unknown_note(tmp_path)], source="llm", cache_dir=tmp_path / "cache", **QUIET)
    db = graph.connect(case)                           # the connection is back in autocommit mode
    try:
        write_findings(db, run_rules(db))
    finally:
        db.close()
    db = graph.connect(case, read_only=True)
    try:
        assert integrity.check(db)["ok"]
    finally:
        db.close()


def test_transaction_keeps_all_or_nothing(tmp_path):
    path = tmp_path / "t.rl"
    db = graph.connect(path)
    try:
        with pytest.raises(ValueError):
            with graph.transaction(db):
                db.execute("CREATE (:Probe {id: 1})")
                assert graph.q(db, "MATCH (p:Probe) RETURN count(p) AS n") == [{"n": 1}]   # sees its own write
                raise ValueError("stop")
        assert graph.q(db, "MATCH (p:Probe) RETURN count(p) AS n") == [{"n": 0}]
        with graph.transaction(db):
            db.execute("CREATE (:Probe {id: 2})")
        assert db.autocommit is True
        db.execute("CREATE (:Probe {id: 3})")          # autocommit again
    finally:
        db.close()
    db = graph.connect(path, read_only=True)
    try:
        assert graph.q(db, "MATCH (p:Probe) RETURN p.id AS id ORDER BY id") == [{"id": 2}, {"id": 3}]
    finally:
        db.close()


def test_a_rule_run_that_fails_keeps_the_previous_findings(case, monkeypatch):
    from alibi import cli
    before = snapshot(case)
    real = cli.write_findings

    def write_then_fail(db, findings):
        real(db, findings)
        raise OSError("disk full (simulated)")
    monkeypatch.setattr(cli, "write_findings", write_then_fail)
    with pytest.raises(OSError, match="simulated"):
        cli.cmd_detect(argparse.Namespace(case=str(case), verbose=False))
    assert snapshot(case) == before


# --- `alibi build` (pre-audit A2): the old case.rl stays until the new one is complete ---
def test_a_build_that_fails_while_writing_keeps_the_previous_case(case, monkeypatch):
    before = snapshot(case)

    def fail(db):
        raise OSError("disk full (simulated)")
    monkeypatch.setattr(graph, "enrich", fail)
    with pytest.raises(OSError, match="simulated"):
        build(ROOT / "case_files", case, source="ground_truth", **QUIET)
    assert snapshot(case) == before
    assert not building_path(case).exists()


def test_a_case_file_in_use_is_not_replaced_and_is_kept(case, monkeypatch):
    """Windows refuses to replace a file another program has open (checked with Relate 1.5)."""
    import os
    from alibi import pipeline
    before = snapshot(case)

    def refused(src, dst):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(pipeline.os, "replace", refused)
    with pytest.raises(RuntimeError, match="in use by another program"):
        build(ROOT / "case_files", case, source="ground_truth", **QUIET)
    monkeypatch.setattr(pipeline.os, "replace", os.replace)
    assert snapshot(case) == before
    assert not building_path(case).exists()


def test_a_rebuild_replaces_the_case_and_leaves_no_temporary_file(case):
    stale = building_path(case)
    stale.write_bytes(b"left over from a build that was stopped")
    build(ROOT / "case_files", case, source="ground_truth", **QUIET)
    assert not stale.exists()
    after = snapshot(case)
    assert [a for _, a, _ in after["trail"]] == ["build"] and not after["findings"]   # a new case, not the old one
