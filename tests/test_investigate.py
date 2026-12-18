"""Verify the complete fresh-document workflow and atomic quality gates."""
import json

import pytest

from alibi import graph, pipeline
from alibi.cli import main
from alibi.integrity import check
from alibi.investigate import investigate
from alibi.rules import load_findings

HEADER = "timestamp,from_account,to_account,amount,currency,status\n"
A, B, C, D = "AA0100001001", "BB0200001002", "CC0300001003", "DD0400001004"


def corpus(tmp_path, closed=True):
    data = tmp_path / "documents"
    data.mkdir()
    rows = [
        f"2026-11-20T09:00:00+05:00,{A},{B},1234.56,USD,BOOKED",
        f"2026-11-21T09:00:00+05:00,{B},{C},1200.00,USD,BOOKED",
        f"2026-11-22T09:00:00+05:00,{C},{A if closed else D},1000.00,USD,BOOKED",
    ]
    for i, row in enumerate(rows):
        (data / f"input_{i}.csv").write_text(HEADER + row, encoding="utf-8")
    return data


@pytest.mark.parametrize("closed,count", [(True, 1), (False, 0)])
def test_full_workflow(tmp_path, closed, count):
    dest = tmp_path / "result.rl"
    result = investigate(corpus(tmp_path, closed), dest, require_structured=True,
                         max_quarantined=0, cache_dir=tmp_path/"cache")
    assert result["finding_count"] == count
    assert result["admitted_event_candidates"] == 3
    assert len(result["documents"]) == 3
    assert all(x["source"].startswith("structured:") for x in result["documents"])
    db = graph.connect(dest, read_only=True)
    try:
        assert len(load_findings(db)) == count
        assert check(db)["ok"]
    finally:
        db.close()
    assert result["integrity"]["ok"]
    assert not list(tmp_path.glob(".contranexis-investigate-*"))


def test_integrity_failure_preserves_previous_case(tmp_path, monkeypatch):
    import importlib
    module = importlib.import_module("alibi.investigate")
    data = corpus(tmp_path)
    dest = tmp_path / "case.rl"
    dest.write_bytes(b"original")
    monkeypatch.setattr(module, "check", lambda db: {"ok": False})
    with pytest.raises(RuntimeError, match="Integrity gate"):
        investigate(data, dest, require_structured=True)
    assert dest.read_bytes() == b"original"
    assert not list(tmp_path.glob(".contranexis-investigate-*"))


def test_structured_gate_preserves_existing_case(tmp_path, monkeypatch):
    data = corpus(tmp_path)
    (data / "memo.txt").write_text("An unstructured memo", encoding="utf-8")
    dest = tmp_path / "case.rl"
    dest.write_bytes(b"original")
    def forbidden(*args, **kwargs):
        pytest.fail("strict mode must not call model, reference or cache")
    for name in ("LLM", "cached_extraction", "reference_for", "extract_document"):
        monkeypatch.setattr(pipeline, name, forbidden)
    with pytest.raises(ValueError, match="not read by a deterministic adapter"):
        investigate(data, dest, require_structured=True, cache_dir=tmp_path/"cache")
    assert dest.read_bytes() == b"original"


def test_cli_json(tmp_path, capsys):
    data = corpus(tmp_path)
    dest = tmp_path / "cli.rl"
    main(["investigate", "--cases", str(data), "--out", str(dest), "--require-structured",
          "--max-quarantined", "0"])
    result = json.loads(capsys.readouterr().out)
    assert result["finding_count"] == 1 and result["integrity"]["ok"]


def test_no_overwrite_bundled(tmp_path):
    with pytest.raises(ValueError, match="bundled"):
        investigate(tmp_path, pipeline.ROOT/"case.rl")


def test_unsupported_input_not_silently_ignored(tmp_path):
    data = corpus(tmp_path)
    (data / "unread.xlsx").write_bytes(b"not supported")
    dest = tmp_path / "case.rl"
    dest.write_bytes(b"original")
    with pytest.raises(ValueError, match="unsupported entries"):
        investigate(data, dest, require_structured=True)
    assert dest.read_bytes() == b"original"
