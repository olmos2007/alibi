# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Recorded answers for the offline "Ask the case" presets must match what the case actually says."""
from alibi import graph
from alibi.pipeline import ROOT, build
from alibi.presets import PRESETS, load_recorded, run_preset


def test_recorded_answers_match_a_fresh_build(tmp_path):
    out = tmp_path / "case.rl"
    build(ROOT / "case_files", out, source="ground_truth", log=lambda *a: None)
    recorded = load_recorded()
    assert recorded and len(recorded["presets"]) == len(PRESETS) == 3
    db = graph.connect(out, read_only=True)
    try:
        for p, rec in zip(PRESETS, recorded["presets"]):
            assert rec["cypher"] == p["cypher"], "presets.py changed: run python -m alibi.presets"
            live = run_preset(db, p)
            assert live, p["question"]
            assert live == rec["answer"], p["question"]
    finally:
        db.close()


def test_preset_queries_are_read_only():
    from alibi.agent import WRITE_PATTERN
    assert not any(WRITE_PATTERN.search(p["cypher"]) for p in PRESETS)
