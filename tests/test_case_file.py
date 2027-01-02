# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""The case file itself (D39): its layout version, the copy kept before an import, notes an investigator sees."""
import shutil
import sys
from pathlib import Path

import pytest

from alibi import audit, cli, graph
from alibi.agent import evidence_pack, pack_as_text
from alibi.integrity import check
from alibi.investigate import investigate
from alibi.pipeline import ingest_new
from alibi.schema import SCHEMA_VERSION

ROOT = Path(__file__).resolve().parent.parent
DEMO = sorted((ROOT / "demo_bank_formats").iterdir())


@pytest.fixture
def case(tmp_path):
    (tmp_path / "in").mkdir()
    for f in DEMO[:2]:
        shutil.copy(f, tmp_path / "in")
    out = tmp_path / "case.rl"
    investigate(tmp_path / "in", out, require_structured=True, log=lambda *a: None)
    return out


def read(path, fn):
    db = graph.connect(path, read_only=True)
    try:
        return fn(db)
    finally:
        db.close()


def documents(path):
    return read(path, lambda db: [r["id"] for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id ORDER BY id")])


def test_a_case_records_its_layout_and_an_older_one_is_brought_up_to_date(case):
    assert read(case, graph.schema_version) == SCHEMA_VERSION
    db = graph.connect(case)
    entries = audit.trail(db)
    db.execute("MATCH (m:CaseMeta) DETACH DELETE m")                # as cases made before 2026-12-26, which also
    db.execute("MATCH (a:AuditEntry) DELETE a")                     # recorded no settings in their audit trail
    for e in entries:
        audit.append(db, e["action"], {k: v for k, v in e["details"].items() if not k.startswith("settings")})
    db.close()
    assert read(case, graph.schema_version) == 1
    ingest_new(case, [DEMO[2]], allow_reference=False, log=lambda *a: None)
    assert read(case, graph.schema_version) == SCHEMA_VERSION and read(case, check)["ok"]


def test_a_case_of_a_newer_version_is_read_but_not_changed(case):
    db = graph.connect(case)
    db.execute("MATCH (m:CaseMeta) SET m.schema_version = $v", {"v": SCHEMA_VERSION + 1})
    db.close()
    before = documents(case)
    with pytest.raises(graph.NewerCase, match="read but not changed"):
        ingest_new(case, [DEMO[2]], allow_reference=False, log=lambda *a: None)
    assert documents(case) == before
    assert any("newer version" in w for w in read(case, check)["warnings"])


def test_add_keeps_a_whole_copy_of_the_case_as_it_was(case, monkeypatch, capsys):
    before, whole = documents(case), case.read_bytes()
    monkeypatch.setattr(sys, "argv", ["alibi", "add", str(DEMO[2]), "--case", str(case), "--no-llm"])
    cli.main()
    copy = case.with_name("case.backup.rl")
    assert copy.read_bytes() == whole and documents(copy) == before and len(documents(case)) == len(before) + 1
    assert "case.backup.rl" in capsys.readouterr().out and not case.with_name("case.backup.rl.part").exists()


def test_a_note_for_the_reviewer_is_shown_with_the_evidence_and_by_check(case):
    rep = ingest_new(case, [DEMO[2]], allow_reference=False, log=lambda *a: None)
    finding = rep["new_findings"][0]
    pack = read(case, lambda db: evidence_pack(db, finding))
    assert any("one transfer" in (e["review"] or "") for e in pack)
    assert "note for the reviewer: e2e reference" in pack_as_text(finding, pack)
    assert any("note for the reviewer" in w for w in read(case, check)["warnings"])
