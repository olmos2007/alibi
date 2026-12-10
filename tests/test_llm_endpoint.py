# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Endpoint handling: case text must not leave the machine by accident."""
import pytest

from alibi.llm import LLM, LLMConfig, LLMError
from tests import mock_llm


@pytest.mark.parametrize("url,local", [
    ("http://localhost:11434/v1", True),
    ("http://127.0.0.1:1234/v1", True),
    ("http://[::1]:11434", True),
    ("http://ollama.localhost:11434", True),
    ("http://localhost.evil.example:11434/v1", False),
    ("https://api.example.com/v1?next=localhost", False),
    ("http://10.0.0.5:11434", False),
])
def test_is_local_parses_the_host(url, local):
    assert LLM(LLMConfig(base_url=url)).is_local() is local


def test_flavour_uses_the_port_not_a_substring():
    assert LLMConfig(base_url="http://localhost:11434/v1").flavour == "ollama"
    assert LLMConfig(base_url="http://localhost:1234/v1?x=:11434").flavour == "openai"


def test_remote_endpoint_is_refused_without_opt_in(monkeypatch):
    monkeypatch.delenv("ALIBI_ALLOW_REMOTE_LLM", raising=False)
    with pytest.raises(LLMError, match="not on this machine"):
        LLM(LLMConfig(base_url="https://api.example.com/v1")).chat("s", "u")


def test_running_server_without_the_model_is_not_available():
    srv, url = mock_llm.start()
    try:
        root = url.rsplit("/v1", 1)[0]
        assert LLM(LLMConfig(base_url=root, api="ollama", model="mock-model")).available()
        assert not LLM(LLMConfig(base_url=root, api="ollama", model="qwen2.5:7b")).available()
    finally:
        srv.shutdown()
