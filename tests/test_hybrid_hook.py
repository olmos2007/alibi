"""External extraction is explicit, validated and recorded, not reference mode."""
import pytest
from alibi import graph
from alibi.pipeline import build
from alibi.extract import load_raw_cache


def test_hybrid_routes_through_graph_validation(tmp_path):
    cases = tmp_path / "docs"
    cases.mkdir()
    doc = cases / "new.txt"
    text = "2025-10-01 10:00 Alice Example attended a meeting."
    doc.write_text(text, encoding="utf-8")

    def extractor(path, registry, gaz, source):
        assert source == text
        return {"entities": [{"id": "person:alice_example", "type": "Person", "name": "Alice Example"}],
                "events": [{"kind": "MEETING", "at": "2025-10-01T10:00:00+05:00",
                            "basis": "record", "quote": text,
                            "participants": [{"id": "person:alice_example", "role": "attendee"}]},
                           {"kind": "MEETING", "at": "2025-10-01T10:00:00+05:00",
                            "basis": "record", "quote": "invented evidence",
                            "participants": [{"id": "person:alice_example", "role": "attendee"}]}]
                }, "deterministic:test-v1", {"model": None, "parser_version": "test-v1"}

    out, cache = tmp_path / "hybrid.rl", tmp_path / "cache"
    report = build(cases, out, source="hybrid", cache_dir=cache, extractor=extractor)
    assert report["quarantined"] == 1
    assert load_raw_cache(cache, "new")["_alibi"]["parser_version"] == "test-v1"
    db = graph.connect(out, read_only=True)
    try:
        assert graph.q(db, "MATCH (e:Event) RETURN count(e) AS n")[0]["n"] == 1
        assert graph.q(db, "MATCH (d:Document) RETURN d.extraction AS x")[0]["x"] == "deterministic:test-v1"
    finally:
        db.close()


def test_hybrid_requires_explicit_configuration(tmp_path):
    with pytest.raises(ValueError, match="explicit extractor"):
        build(tmp_path, tmp_path / "case.rl", source="hybrid")
