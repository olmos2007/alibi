"""Small client for a local OpenAI-compatible LLM (Ollama by default, also LM Studio, llama.cpp).

Env vars:
  ALIBI_LLM_BASE_URL  default http://localhost:11434/v1
  ALIBI_LLM_MODEL     default qwen2.5:14b-instruct
  ALIBI_LLM_API_KEY   default "ollama" (ignored by local servers)
  ALIBI_LLM_API       "ollama" | "openai"  (default: ollama when the URL uses port 11434)
  ALIBI_LLM_NUM_CTX   context window requested from Ollama, default 16384
  ALIBI_ALLOW_REMOTE_LLM  set to 1 to allow a non-local endpoint (case text then leaves this machine)

For Ollama we use native /api/chat with num_ctx: its OpenAI endpoint silently cuts long prompts.
"""
from __future__ import annotations

import json
import ipaddress
import os
import re
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from dataclasses import dataclass, field


@dataclass
class LLMConfig:
    base_url: str = field(default_factory=lambda: os.environ.get("ALIBI_LLM_BASE_URL", "http://localhost:11434/v1"))
    model: str = field(default_factory=lambda: os.environ.get("ALIBI_LLM_MODEL", "qwen2.5:14b-instruct"))
    api_key: str = field(default_factory=lambda: os.environ.get("ALIBI_LLM_API_KEY", "ollama"))
    temperature: float = 0.0
    timeout_s: int = 1800
    api: str = field(default_factory=lambda: os.environ.get("ALIBI_LLM_API", ""))
    num_ctx: int = field(default_factory=lambda: int(os.environ.get("ALIBI_LLM_NUM_CTX", "16384")))

    @property
    def host(self) -> str:
        return (urlsplit(self.base_url).hostname or "").lower()

    @property
    def flavour(self) -> str:
        if self.api in ("ollama", "openai"):
            return self.api
        try:
            port = urlsplit(self.base_url).port
        except ValueError:
            port = None
        return "ollama" if port == 11434 else "openai"

    @property
    def root(self) -> str:
        """Base URL without the trailing /v1 (for Ollama's native API)."""
        u = self.base_url.rstrip("/")
        return u[:-3] if u.endswith("/v1") else u


class LLMError(RuntimeError):
    pass


class LLM:
    def __init__(self, cfg: LLMConfig | None = None):
        self.cfg = cfg or LLMConfig()

    def is_local(self) -> bool:
        """The parsed host is loopback. A substring test would accept http://localhost.evil.example."""
        h = self.cfg.host
        if h == "localhost" or h.endswith(".localhost"):
            return True
        try:
            return ipaddress.ip_address(h).is_loopback
        except ValueError:
            return False

    def _guard(self) -> None:
        if not self.is_local() and os.environ.get("ALIBI_ALLOW_REMOTE_LLM") != "1":
            raise LLMError(f"LLM endpoint {self.cfg.base_url} is not on this machine; case text would leave it. "
                           "Set ALIBI_ALLOW_REMOTE_LLM=1 to allow it.")

    def models(self) -> list[str] | None:
        """Model names the server offers, or None if it does not answer."""
        url = (self.cfg.root + "/api/tags") if self.cfg.flavour == "ollama" else (self.cfg.base_url.rstrip("/") + "/models")
        try:
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.cfg.api_key}"})
            with urllib.request.urlopen(req, timeout=3) as r:
                data = json.loads(r.read().decode() or "{}")
        except Exception:
            return None
        if self.cfg.flavour == "ollama":
            return [m.get("name", "") for m in data.get("models", [])]
        return [m.get("id", "") for m in data.get("data", [])]

    def available(self) -> bool:
        """Server answers AND the configured model is there (a running Ollama without the model is not usable)."""
        names = self.models()
        if names is None:
            return False
        if not names:   # some OpenAI-compatible servers do not list models
            return self.cfg.flavour != "ollama"
        want = self.cfg.model
        return any(n == want or n == want + ":latest" or n.split(":")[0] == want for n in names)

    def chat(self, system: str, user: str, json_mode: bool = False, max_tokens: int = 4096) -> str:
        self._guard()
        if self.cfg.flavour == "ollama":
            return self._chat_ollama(system, user, json_mode, max_tokens)
        body = {
            "model": self.cfg.model,
            "temperature": self.cfg.temperature,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(
            self.cfg.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.cfg.api_key}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.timeout_s) as r:
                payload = json.loads(r.read().decode())
        except urllib.error.URLError as e:
            raise LLMError(f"LLM endpoint {self.cfg.base_url} not reachable: {e}") from e
        try:
            return payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as e:
            raise LLMError(f"Unexpected LLM response: {str(payload)[:300]}") from e

    def _chat_ollama(self, system: str, user: str, json_mode: bool, max_tokens: int,
                     output_schema: dict | None = None) -> str:
        body = {
            "model": self.cfg.model, "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": self.cfg.temperature, "num_ctx": self.cfg.num_ctx, "num_predict": max_tokens},
        }
        if output_schema is not None:
            body["format"] = output_schema
        elif json_mode:
            body["format"] = "json"
        req = urllib.request.Request(self.cfg.root + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.timeout_s) as r:
                payload = json.loads(r.read().decode())
        except TimeoutError as e:
            raise LLMError("Local Ollama request timed out") from e
        except urllib.error.URLError as e:
            raise LLMError(f"Ollama at {self.cfg.root} not reachable: {e}") from e
        if output_schema is not None and (payload.get("done") is False or payload.get("done_reason") == "length"):
            raise LLMError("Structured extraction was truncated; refusing incomplete output")
        try:
            return payload["message"]["content"]
        except KeyError as e:
            raise LLMError(f"Unexpected Ollama response: {str(payload)[:300]}") from e

    def chat_structured(self, system: str, user: str, schema: dict, max_tokens: int = 4096) -> dict:
        """Native local Ollama JSON-schema constrained decoding, without legacy retry loops."""
        self._guard()
        if not self.is_local() or self.cfg.flavour != "ollama":
            raise LLMError("Structured extraction requires native local Ollama")
        response = self._chat_ollama(system, user, True, max_tokens, output_schema=schema)
        try:
            result = json.loads(response)
        except (ValueError, TypeError) as exc:
            raise LLMError("Invalid structured extraction response") from exc
        if not isinstance(result, dict):
            raise LLMError("Expected a structured JSON object")
        return result

    def chat_json(self, system: str, user: str, retries: int = 2) -> dict:
        last = ""
        for attempt in range(retries + 1):
            prompt = user if attempt == 0 else (
                user + "\n\nYour previous answer was not valid JSON. Return ONLY the JSON object.")
            last = self.chat(system, prompt, json_mode=True, max_tokens=8192)
            parsed = parse_json_loose(last)
            if parsed is not None:
                return parsed
        raise LLMError(f"Model did not return JSON after {retries + 1} attempts: {last[:300]}")


def parse_json_loose(text: str) -> dict | None:
    """Accept raw JSON, JSON in ```fences```, or JSON with leading chatter."""
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
