"""A live build may only resume a cache from the same extraction settings."""
import pytest

from alibi.extract import CACHE_META, cached_extraction, save_raw_cache
from alibi.llm import LLM, LLMConfig
from alibi.pipeline import live_cache_matches, run_meta


@pytest.fixture
def llm():
    return LLM(LLMConfig(base_url="http://localhost:11434", model="model:a",
                         api="ollama", num_ctx=16384))


def test_live_cache_resumes_same_configuration(tmp_path, llm):
    save_raw_cache(tmp_path, "doc", {"events": []}, "same text", run_meta(llm))
    raw, status = cached_extraction(tmp_path, "doc", "same text")
    assert live_cache_matches(raw, status, llm)


@pytest.mark.parametrize("key,value", [
    ("model", "model:b"), ("api", "openai"), ("temperature", 0.5),
    ("num_ctx", 8192), ("prompt_sha256", "old-prompt"),
])
def test_live_cache_refuses_changed_settings(tmp_path, llm, key, value):
    meta = {**run_meta(llm), key: value}
    save_raw_cache(tmp_path, "doc", {"events": []}, "same text", meta)
    raw, status = cached_extraction(tmp_path, "doc", "same text")
    assert status == "verified"
    assert not live_cache_matches(raw, status, llm)


def test_live_cache_refuses_legacy_and_changed_text(tmp_path, llm):
    save_raw_cache(tmp_path, "legacy", {"events": []})
    assert not live_cache_matches(*cached_extraction(tmp_path, "legacy", "text"), llm)
    save_raw_cache(tmp_path, "doc", {"events": []}, "old", run_meta(llm))
    assert not live_cache_matches(*cached_extraction(tmp_path, "doc", "new"), llm)
    save_raw_cache(tmp_path, "doc", {"events": []}, "new")
    raw, status = cached_extraction(tmp_path, "doc", "new")
    assert CACHE_META in raw and status == "verified"
    assert not live_cache_matches(raw, status, llm)
