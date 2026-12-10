# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""A fake OpenAI-compatible server for offline tests of the LLM code path.

Extraction requests are answered from data/ground_truth.json with deliberate noise so the
pipeline's safety nets are exercised:
  * entity ids that differ from the registry ("person:r_aliev") -> must be resolved by alias
  * one hallucinated quote -> must be marked ungrounded
  * JSON wrapped in a ```json fence -> must still parse
It answers both the OpenAI-compatible API (/v1/...) and Ollama's native API (/api/tags, /api/chat).
"""
from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

_DATA = Path(__file__).resolve().parent.parent / "data"
GT = {**json.loads((_DATA / "ground_truth.json").read_text(encoding="utf-8")),
      **json.loads((_DATA / "ground_truth_extra.json").read_text(encoding="utf-8"))}


def noisy(doc_id: str, raw: dict) -> dict:
    raw = json.loads(json.dumps(raw))
    if doc_id == "14_erp_payment_run_approvals":
        # the model invents a new id for Aliev but gives a known alias
        raw["entities"].append({"id": "person:r_aliev", "type": "Person", "name": "r.aliev", "aliases": [], "props": {}})
        for ev in raw["events"]:
            for p in ev["participants"]:
                if p["id"] == "person:rustam_aliev":
                    p["id"] = "person:r_aliev"
    if doc_id == "30_chat_export_saidov_aliev":
        raw["events"][0]["quote"] = "Rustam offered Timur money for the password"   # hallucinated
    return raw


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send({"models": [{"name": "mock-model"}]} if self.path.startswith("/api/") else {"data": [{"id": "mock-model"}]})

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        system, user = req["messages"][0]["content"], req["messages"][1]["content"]
        if system.startswith("You are a forensic analyst's extraction engine"):
            doc_id = re.search(r"DOCUMENT: (\S+)", user).group(1).rsplit(".", 1)[0]
            content = "```json\n" + json.dumps(noisy(doc_id, GT[doc_id])) + "\n```"
        elif system.startswith("You are a senior forensic investigator"):
            tags = re.findall(r"source \[([^\]]+)\]", user)
            content = f"Mock explanation citing [{tags[0]}]." if tags else "Mock explanation."
        elif system.startswith("You are the lead forensic investigator"):
            content = "Mock brief [R4]."
        else:
            content = "MATCH (p:Person) RETURN p.name AS name ORDER BY name LIMIT 50"
        if self.path.startswith("/api/chat"):
            assert req["options"]["num_ctx"] >= 8192, "Ollama must be called with a large context window"
            self._send({"message": {"role": "assistant", "content": content}})
        else:
            self._send({"choices": [{"message": {"role": "assistant", "content": content}}]})


def start(port: int = 0) -> tuple[HTTPServer, str]:
    srv = HTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/v1"
