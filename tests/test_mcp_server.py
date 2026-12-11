"""The MCP server answers the protocol, serves cited evidence and never changes the case file."""
import hashlib
import io
import json
import subprocess
import sys

from alibi.mcp_server import call_tool, handle, serve, tool_list
from alibi.pipeline import ROOT

CASE = str(ROOT / "case.rl")


def rpc(*messages):
    out = io.StringIO()
    serve(CASE, io.StringIO("".join(json.dumps(m) + "\n" for m in messages)), out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def result(name, **args):
    res = call_tool(CASE, name, args)
    assert res["isError"] is False, res
    return res["structuredContent"]


def test_handshake_and_tool_list():
    replies = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}},
                  {"jsonrpc": "2.0", "method": "notifications/initialized"},
                  {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                  {"jsonrpc": "2.0", "id": 3, "method": "nope"})
    assert [r["id"] for r in replies] == [1, 2, 3]
    assert replies[0]["result"]["protocolVersion"] == "2025-06-18"
    assert "tools" in replies[0]["result"]["capabilities"]
    names = {t["name"] for t in replies[1]["result"]["tools"]}
    assert {"list_findings", "get_finding", "evidence_tree", "read_document", "run_cypher"} <= names
    assert all(t["annotations"]["readOnlyHint"] for t in tool_list())
    assert replies[2]["error"]["code"] == -32601


def test_unknown_protocol_version_gets_latest_and_bad_json_is_reported():
    out = io.StringIO()
    serve(CASE, io.StringIO('{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"1999"}}\nnot json\n'), out)
    first, second = [json.loads(line) for line in out.getvalue().splitlines()]
    assert first["result"]["protocolVersion"] == "2025-06-18"
    assert second["error"]["code"] == -32700


def test_findings_come_with_quotes_that_are_on_their_lines():
    findings = result("list_findings")["findings"]
    assert len(findings) == 16 and findings[0]["severity"] == "critical"
    r4 = result("list_findings", rule="R4")["findings"][0]
    detail = result("get_finding", finding_id=r4["id"])
    assert detail["rule"] == "R4" and len(detail["parties"]) >= 2 and detail["evidence"]
    for event in detail["evidence"]:
        for s in event["sources"]:
            doc = result("read_document", document_id=s["document"], from_line=s["line"], to_line=s["line"])
            assert " ".join(s["quote"].split()).lower() in " ".join(doc["lines"][0]["text"].split()).lower()


def test_evidence_tree_and_entity_search():
    ids = [e["id"] for e in result("find_entities", text="aliev")["entities"]]
    assert "person:rustam_aliev" in ids
    tree = result("evidence_tree", entity_ids=["person:rustam_aliev", "org:kestrel_supply", "org:ostrava_trading_fze"])
    assert tree["method"] == "exact unweighted Steiner tree" and len(tree["edges"]) == 3
    assert {e["relation"] for e in tree["edges"]} == {"RELATED_TO", "DIRECTOR_OF", "OWNS"}


def test_errors_are_tool_results_and_writes_are_refused():
    before = hashlib.sha256((ROOT / "case.rl").read_bytes()).digest()
    for name, args in [("get_finding", {}), ("get_finding", {"finding_id": "finding:none"}),
                       ("evidence_tree", {"entity_ids": "person:rustam_aliev"}),
                       ("read_document", {"document_id": "missing"}),
                       ("run_cypher", {"query": "MATCH (n) DETACH DELETE n"}),
                       ("run_cypher", {"query": "CREATE (:Person {id:'x'})"}), ("no_such_tool", {})]:
        res = call_tool(CASE, name, args)
        assert res["isError"] is True and res["content"][0]["text"]
    assert result("run_cypher", query="MATCH (p:Person) RETURN count(p) AS n")["rows"] == [{"n": 10}]
    assert result("check_integrity")["ok"] is True
    assert hashlib.sha256((ROOT / "case.rl").read_bytes()).digest() == before


def test_cli_entry_point_speaks_mcp_over_stdio():
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "case_overview", "arguments": {}}}]
    proc = subprocess.run([sys.executable, "-m", "alibi", "mcp", "--case", CASE], cwd=ROOT, text=True,
                          input="".join(json.dumps(m) + "\n" for m in msgs), capture_output=True, timeout=120)
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    assert proc.returncode == 0, proc.stderr
    overview = replies[1]["result"]["structuredContent"]
    assert overview["bundled_synthetic_demo"] is True and overview["nodes"]["Document"] == 30


def test_handle_ignores_notifications():
    assert handle(CASE, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_ask_without_a_model_explains_what_still_works(monkeypatch):
    import pytest
    from alibi import cli
    from alibi.llm import LLMError

    def no_model(*a, **k):
        raise LLMError("Ollama at http://localhost:11434 not reachable")
    monkeypatch.setattr(cli, "ask_full", no_model)
    with pytest.raises(SystemExit) as stop:
        cli.main(["ask", "who paid Ostrava?", "--case", CASE])
    message = str(stop.value)
    assert "No local language model answered" in message
    assert "evidence-tree" in message and "alibi mcp" in message and "Traceback" not in message
