from pathlib import Path
from copy import deepcopy
import pytest
from alibi.anchored import AnchoredEngine, materialize_spans, document_schema, SCHEMA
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
        assert schema == document_schema(TEXT) and max_tokens == 2048
        return raw()

def test_anchored_mode_traverses_source_validation():
    registry = Registry()
    bundle, meta = AnchoredEngine(Fake()).extract(Path("x.txt"), registry, {"locations": []}, TEXT)
    assert bundle["route"] == "anchored" and meta["parser_version"] == "anchored-v3"
    out = reconcile(bundle, "x", TEXT, registry)
    assert len(out["events"]) == 1 and out["events"][0]["admissible"]
    bad = deepcopy(bundle)
    bad["primary"]["events"][0]["at"] = "2025-01-01T20:00:00+05:00"
    out = reconcile(bad, "x", TEXT, Registry())
    assert not out["events"][0]["admissible"]

def test_long_document_refuses_silent_truncation():
    with pytest.raises(LLMError):
        AnchoredEngine(Fake()).extract(Path("x.txt"), Registry(), {"locations": []}, "x"*12001)

def test_span_constraints_match_nonblank_source():
    schema = document_schema("one\n\nthree")
    for key in ("events", "relations"):
        for endpoint in ("start_line", "end_line"):
            assert schema["properties"][key]["items"]["properties"][endpoint]["enum"] == [1, 3]
    assert SCHEMA["properties"]["events"]["items"]["properties"]["start_line"] == {"type": "integer"}

def test_partial_span_rejection_preserves_valid_fact():
    item = raw()
    item["events"].append(dict(item["events"][0], start_line=99, end_line=99))
    result = materialize_spans(item, TEXT, partial=True)
    assert len(result["events"]) == 1
    assert result["span_rejections"] == [{"collection": "events", "index": 1, "reason": "invalid source span"}]
    class Mixed(Fake):
        def chat_structured(self, *args, **kwargs):
            return item
    registry = Registry()
    bundle, meta = AnchoredEngine(Mixed()).extract(Path("x.txt"), registry, {"locations": []}, TEXT)
    assert len(bundle["raw_spans"]["events"]) == 2
    assert meta["span_rejection_count"] == 1
    out = reconcile(bundle, "x", TEXT, registry)
    assert len(out["events"]) == 1 and out["events"][0]["admissible"]
    assert out["dual"]["span_rejections"] == 1

def test_loopback_hostname_is_not_an_ip_prefix():
    from alibi.llm import LLM
    for host in ("127.example.com", "127.0.0.1.example.com", "localhost.example.com"):
        assert not LLM(LLMConfig(base_url=f"http://{host}:11434/v1")).is_local()

def test_native_timeout_is_reported_as_llm_error(monkeypatch):
    from alibi.llm import LLM
    def fail(*a, **k):
        raise TimeoutError("simulated")
    monkeypatch.setattr("urllib.request.urlopen", fail)
    with pytest.raises(LLMError, match="timed out"):
        LLM(LLMConfig(api="ollama")).chat_structured("x", "y", SCHEMA)


def test_windows_never_admit_context_only_evidence():
    class WindowFake(Fake):
        def chat_structured(self, system, user, schema, max_tokens):
            lines = schema["properties"]["events"]["items"]["properties"]["start_line"]["enum"]
            events = [dict(raw()["events"][0], start_line=lines[0], end_line=lines[0])]
            if lines[0] > 1:
                events.append(dict(events[0], start_line=1, end_line=1))
            return {"entities": [], "relations": [], "events": events}
    text = "\n".join("10:00:00 line "+str(i) for i in range(9))
    bundle, meta = AnchoredEngine(WindowFake(), window_lines=4).extract(
        Path("x.txt"), Registry(), {"locations": []}, text)
    assert meta["window_count"] == 3
    assert len(bundle["primary"]["events"]) == 3
    assert meta["span_rejection_count"] == 2

def test_failed_window_is_bisected_and_recovered():
    recorded = []
    class SplitFake(Fake):
        def chat_structured(self, system, user, schema, max_tokens):
            ids = schema["properties"]["events"]["items"]["properties"]["start_line"]["enum"]
            if len(ids) > 4:
                raise LLMError("timed out")
            return {"entities": [], "relations": [], "events": [
                dict(raw()["events"][0], start_line=ids[0], end_line=ids[0])]}
    text = "\n".join("10:00:00 line "+str(i) for i in range(8))
    bundle, meta = AnchoredEngine(SplitFake(), window_lines=8,
        checkpoint=lambda path, entries: recorded.append(entries)).extract(
        Path("x.txt"), Registry(), {"locations": []}, text)
    assert [w["status"] for w in bundle["windows"]] == ["failed", "complete", "complete"]
    assert len(recorded) == 3
    assert len(bundle["primary"]["events"]) == 2

def test_unresolved_window_fails_closed_but_keeps_checkpoint():
    recorded = []
    class Broken(Fake):
        def chat_structured(self, *args, **kwargs):
            raise LLMError("timed out")
    with pytest.raises(LLMError, match="Unresolved source windows"):
        AnchoredEngine(Broken(), checkpoint=lambda p, e: recorded.append(e)).extract(
            Path("x.txt"), Registry(), {"locations": []}, TEXT)
    assert recorded[-1][0]["status"] == "failed"

def test_registry_context_only_includes_mentioned_entities():
    from alibi.anchored import relevant_registry
    reg = Registry()
    reg.add({"id":"person:one","name":"Mira Example","type":"Person"})
    reg.add({"id":"person:two","name":"John Other","type":"Person"})
    prompt = relevant_registry(reg, "Mira Example signed.")
    assert "person:one" in prompt and "person:two" not in prompt
