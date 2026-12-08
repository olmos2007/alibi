import json
import unittest
from unittest.mock import patch
from alibi.llm import LLM, LLMConfig, LLMError
from alibi.extraction_schema import extraction_schema


class Response:
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self):
        return json.dumps({"message": {"content": '{"events": []}'}}).encode()


class ReliabilityTests(unittest.TestCase):
    def test_non_loopback_lookalikes(self):
        for host in ("127.example.com", "127.0.0.1.example.com", "localhost.example.com"):
            llm = LLM(LLMConfig(base_url=f"http://{host}:11434"))
            self.assertFalse(llm.is_local())
            with patch.dict("os.environ", {"ALIBI_ALLOW_REMOTE_LLM": "0"}):
                with self.assertRaises(LLMError):
                    llm.chat("system", "case")
                self.assertIsNone(llm.models())

    def test_schema_is_sent_to_ollama(self):
        llm = LLM(LLMConfig(base_url="http://localhost:11434", api="ollama"))
        schema = extraction_schema(["Person"], ["HOLDS"], ["PAYMENT", "ON_SITE"], ["payer"])
        with patch.object(llm, "_open", return_value=Response()) as opened:
            self.assertEqual(llm.chat_json("system", "source", schema=schema), {"events": []})
            request = json.loads(opened.call_args.args[0].data)
        self.assertEqual(request["format"], schema)
        event = schema["properties"]["events"]["items"]
        self.assertEqual(event["properties"]["kind"]["enum"], ["PAYMENT"])
        self.assertEqual(event["properties"]["participants"]["items"]["properties"]["role"]["enum"], ["payer"])

    def test_valid_loopback(self):
        for host in ("127.0.0.1", "127.0.0.2", "localhost", "[::1]"):
            self.assertTrue(LLM(LLMConfig(base_url=f"http://{host}:11434")).is_local())

    def test_no_proxy_or_redirect_for_local(self):
        llm = LLM(LLMConfig(base_url="http://localhost:11434"))
        with patch("urllib.request.build_opener") as build:
            build.return_value.open.return_value = Response()
            llm.chat("system", "source")
            handlers = build.call_args.args
            self.assertEqual(handlers[1].proxies, {})
            self.assertIsNone(handlers[0].redirect_request(None, None, 302, None, None, "https://example.com"))


    def test_document_extraction_uses_plain_json_not_optional_field_grammar(self):
        from pathlib import Path
        from alibi.extract import Registry, extract_document, SYSTEM_PROMPT
        llm = LLM(LLMConfig(base_url="http://localhost:11434", api="ollama"))
        with patch.object(llm, "_open", return_value=Response()) as opened:
            extract_document(llm, Path("test.txt"), Registry(), {"locations": []},
                             "2025-04-01 10:00 transfer 100 USD.")
            request = json.loads(opened.call_args.args[0].data)
        self.assertEqual(request["format"], "json")
        self.assertIn("Include all event fields", SYSTEM_PROMPT)
        self.assertIn("complete account identifiers", SYSTEM_PROMPT)
