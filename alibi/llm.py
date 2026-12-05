"""Minimal client for any OpenAI-compatible chat endpoint.

Default target is a LOCAL model served by Ollama (http://localhost:11434/v1), so case
documents never leave the machine. LM Studio, llama.cpp server and vLLM expose the same
API. Pointing ALIBI_LLM_BASE_URL at a cloud provider is possible but defeats the point.

Env vars:
  ALIBI_LLM_BASE_URL  default http://localhost:11434/v1
  ALIBI_LLM_MODEL     default qwen2.5:14b-instruct
  ALIBI_LLM_API_KEY   default "ollama" (ignored by local servers)
  ALIBI_LLM_API       "ollama" | "openai"  (default: ollama when the URL uses port 11434)
  ALIBI_LLM_NUM_CTX   context window requested from Ollama, default 16384

Why the native Ollama API: through its OpenAI-compatible endpoint Ollama uses a small default
context window and silently truncates long prompts. The extraction prompt plus a document is
several thousand tokens, so for Ollama we call /api/chat with an explicit num_ctx.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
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
    def flavour(self) -> str:
        if self.api in ("ollama", "openai"):
            return self.api
        return "ollama" if ":11434" in self.base_url else "openai"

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
        return any(h in self.cfg.base_url for h in ("localhost", "127.0.0.1", "[::1]", "0.0.0.0"))

    def available(self) -> bool:
        url = (self.cfg.root + "/api/tags") if self.cfg.flavour == "ollama" else (self.cfg.base_url.rstrip("/") + "/models")
        try:
            req = urllib.request.Request(url,
                                         headers={"Authorization": f"Bearer {self.cfg.api_key}"})
            with urllib.request.urlopen(req, timeout=3) as r:
                return r.status == 200
        except Exception:
            return False

    def chat(self, system: str, user: str, json_mode: bool = False, max_tokens: int = 4096) -> str:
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

    def _chat_ollama(self, system: str, user: str, json_mode: bool, max_tokens: int) -> str:
        body = {
            "model": self.cfg.model, "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": self.cfg.temperature, "num_ctx": self.cfg.num_ctx, "num_predict": max_tokens},
        }
        if json_mode:
            body["format"] = "json"
        req = urllib.request.Request(self.cfg.root + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.timeout_s) as r:
                payload = json.loads(r.read().decode())
        except urllib.error.URLError as e:
            raise LLMError(f"Ollama at {self.cfg.root} not reachable: {e}") from e
        try:
            return payload["message"]["content"]
        except KeyError as e:
            raise LLMError(f"Unexpected Ollama response: {str(payload)[:300]}") from e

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
