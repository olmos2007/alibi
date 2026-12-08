from pathlib import Path
from copy import deepcopy
import pytest
from alibi.anchored import AnchoredEngine, materialize_spans, SCHEMA
from alibi.dual_engine import reconcile
from alibi.extract import Registry
from alibi.llm import LLMConfig, LLMError

TEXT = "Date: 2025-01-01 UTC+05:00\n10:00:00 meeting recorded"
def raw():
    return {"entities": [], "relations": [], "events": [
        {"kind": "OTHER", "at": "2025-01-01T10:00:00+05:00", "basis": "record",
         "participants": [], "start_line": 2, "end_line": 2, "quote": "fake", "admissible": True}]}

def test_only_actual_source_span_is_copied():
    result = materialize_spans(raw(), TEXT)
    assert result["events"][0]["quote"] == "10:00:00 meeting recorded"
    assert "admissible" not in result["events"][0]

@pytest.mark.parametrize("lo,hi", [(0,1), (2,1), (1,3), (True,1), (1,99)])
def test_bad_span_refuses_document(lo,hi):
    item = raw()
    item["events"][0].update(start_line=lo, end_line=hi)
    with pytest.raises(LLMError):
        materialize_spans(item, TEXT)

class Fake:
    cfg = LLMConfig(model="test", base_url="http://localhost:11434/v1", api="ollama")
    def is_local(self):
        return True
    def chat_structured(self, system, user, schema, max_tokens):
        assert "2: 10:00:00 meeting recorded" in user
        assert schema == SCHEMA and max_tokens == 4096
        return raw()

def test_anchored_mode_traverses_source_validation():
    registry = Registry()
    bundle, meta = AnchoredEngine(Fake()).extract(Path("x.txt"), registry, {"locations": []}, TEXT)
    assert bundle["route"] == "anchored" and meta["parser_version"] == "anchored-v1"
    out = reconcile(bundle, "x", TEXT, registry)
    assert len(out["events"]) == 1 and out["events"][0]["admissible"]
    bad = deepcopy(bundle)
    bad["primary"]["events"][0]["at"] = "2025-01-01T20:00:00+05:00"
    out = reconcile(bad, "x", TEXT, Registry())
    assert not out["events"][0]["admissible"]

def test_long_document_refuses_silent_truncation():
    with pytest.raises(LLMError):
        AnchoredEngine(Fake()).extract(Path("x.txt"), Registry(), {"locations": []}, "x"*12001)
