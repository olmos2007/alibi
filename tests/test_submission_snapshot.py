# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Submission gate: bundled demo, clean rebuild and actual Streamlit script.

Uses only the repository's synthetic labelled reference. It is not a live
LLM quality benchmark. Run in an isolated checkout with installed requirements.
"""
import shutil

from alibi import graph
from alibi.documents import read_document
from alibi.extract import text_sha256
from alibi.integrity import check
from alibi.pipeline import ROOT, build
from alibi.presets import PRESETS, run_preset
from alibi.rules import load_findings, run_rules, write_findings


def snapshot(path):
    db = graph.connect(path, read_only=True)
    try:
        integrity = check(db)
        assert integrity["ok"], integrity
        assert not any("rules changed" in w for w in integrity["warnings"])
        counts = integrity["counts"]
        assert (counts["documents"], counts["events"], counts["findings"], counts["held_back"]) == (30, 104, 16, 0)
        docs = graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.sha256 AS sha")
        source_hashes = {p.stem: text_sha256(read_document(p)) for p in (ROOT / "case_files").glob("*.txt")}
        assert {d["id"]: d["sha"] for d in docs} == source_hashes
        stored = {f["id"] for f in load_findings(db)}
        recomputed = {f["id"] for f in run_rules(db)}
        assert stored == recomputed and len(stored) == 16
        return stored, [run_preset(db, p) for p in PRESETS]
    finally:
        db.close()


def test_bundled_case_matches_fresh_reference(tmp_path):
    bundled = tmp_path / "bundled.rl"
    shutil.copy2(ROOT / "case.rl", bundled)
    fresh = tmp_path / "rebuilt.rl"
    build(ROOT / "case_files", fresh, source="ground_truth", log=lambda *a: None)
    db = graph.connect(fresh)
    try:
        write_findings(db, run_rules(db))
    finally:
        db.close()
    assert snapshot(bundled) == snapshot(fresh)


def test_streamlit_no_model(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("ALIBI_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception, [e.message for e in app.exception]
    assert not app.tabs, "Guided mode should not render professional tabs"
    assert app.radio(key="workspace_mode").value == "Guided"
    app.radio(key="workspace_mode").set_value("Professional").run()
    assert not app.exception, [e.message for e in app.exception]
    assert app.tabs, "No investigator tabs rendered"
