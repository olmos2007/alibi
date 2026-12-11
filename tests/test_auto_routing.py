"""Regression checks for opt-in format-based extraction."""
from pathlib import Path

import pytest

from alibi import graph, pipeline
from alibi.judge import sample_documents
from alibi.rules import run_rules


def cases(tmp_path):
    source = tmp_path / "input"
    source.mkdir()
    for name, content in sample_documents(True, 1200).items():
        (source / name).write_bytes(content)
    return source


def findings(path):
    db = graph.connect(path)
    try:
        return [(r["rule"], r["id"]) for r in run_rules(db)]
    finally:
        db.close()


def test_routing_matches_explicit_ledger(tmp_path, monkeypatch):
    source = cases(tmp_path)
    def forbidden(*args):
        pytest.fail("well-formed ledger contacted a model")
    monkeypatch.setattr(pipeline, "extract_document", forbidden)
    for mode in ("structured_ledger", "auto"):
        summary = pipeline.build(source, tmp_path / mode, source=mode)
        assert summary["documents"] == 3 and summary["quarantined"] == 0
    baseline = findings(tmp_path / "structured_ledger")
    assert baseline and baseline == findings(tmp_path / "auto")


def test_invalid_declared_ledger_retains_previous_output(tmp_path):
    source = cases(tmp_path)
    out = tmp_path / "case.rl"
    pipeline.build(source, out, source="auto")
    original = out.read_bytes()
    (source / "bad.txt").write_text("ALIBI-LEDGER/1\nincorrect fields")
    with pytest.raises(ValueError):
        pipeline.build(source, out, source="auto")
    assert out.read_bytes() == original


@pytest.mark.parametrize("cache_status", ["none", "stale", "unverified", "verified"])
def test_other_documents_use_only_verified_cache(tmp_path, monkeypatch, cache_status):
    source = cases(tmp_path)
    (source / "memo.txt").write_text("Example memorandum")
    raw = {"doc_type":"memo", "title":"Memo", "events":[], "relations":[], "entities":[]}
    monkeypatch.setattr(pipeline, "cached_extraction",
                        lambda *args: (None if cache_status in ("none","stale") else raw, cache_status))
    calls = []
    def extract(llm, path, *args):
        calls.append(path.stem)
        return raw.copy()
    monkeypatch.setattr(pipeline, "extract_document", extract)
    summary = pipeline.build(source, tmp_path / "result.rl", source="auto", cache_dir=tmp_path / "cache")
    assert summary["documents"] == 4
    assert calls == ([] if cache_status == "verified" else ["memo"])
