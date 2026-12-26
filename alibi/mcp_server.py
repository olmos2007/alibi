# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Read-only MCP server: lets an AI agent investigate a Relate case file through cited evidence.

Run ``python -m alibi mcp --case case.rl``. The server speaks the Model Context Protocol over stdio
(newline-delimited JSON-RPC 2.0) with no extra dependency. Every tool opens the case read-only, so an
agent can read findings, source lines and evidence trees but can never add, change or delete a fact.
Each answer carries the document and line it rests on, so the agent can quote instead of guess.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import graph

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "contranexis", "title": "CONTRANEXIS forensic case (read-only)", "version": "1.0.0"}
INSTRUCTIONS = (
    "You are reading a forensic case stored in a Relate graph file. Findings come from fixed Cypher rules, "
    "not from you. Before you state a fact, get it from a tool and cite its document and line. "
    "A finding or a connection is an investigative lead, never proof of wrongdoing. "
    "Start with case_overview, then list_findings, get_finding and evidence_tree.")
MAX_LINES = 200


def _ids(value, name):
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ValueError(f"'{name}' must be a list of entity IDs (strings)")
    return value


def _case_overview(case, args):
    db = graph.connect(case, read_only=True)
    try:
        nodes = graph.stats(db)["nodes"]
        docs = graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.type AS type ORDER BY id")
        runs = graph.q(db, "MATCH (r:RuleRun) RETURN r {.*} AS run")
    finally:
        db.close()
    return {"case": Path(case).name, "nodes": nodes, "documents": docs,
            "rule_runs": [r["run"] for r in runs],
            "bundled_synthetic_demo": Path(case).resolve() == (Path(__file__).resolve().parents[1] / "case.rl").resolve()}


def _list_findings(case, args):
    from .guided import overview
    rule, severity = args.get("rule"), args.get("severity")
    out = []
    for f in overview(Path(case))["findings"]:
        if (rule and f["rule"] != rule) or (severity and f["severity"] != severity):
            continue
        out.append({k: f.get(k) for k in ("id", "rule", "rule_name", "severity", "title")})
    return {"findings": out, "count": len(out)}


def _get_finding(case, args):
    from .evidence_tree import finding_parties
    from .guided import finding_evidence, overview
    fid = args.get("finding_id")
    if not isinstance(fid, str) or not fid:
        raise ValueError("'finding_id' is required (see list_findings)")
    found = next((f for f in overview(Path(case))["findings"] if f["id"] == fid), None)
    if found is None:
        raise ValueError(f"No finding {fid} in this case")
    evidence = [{"kind": e["kind"], "at": e["at"], "basis": e["basis"], "summary": e.get("summary"),
                 "sources": [{"document": s["doc"], "line": s["line"], "quote": s["quote"],
                              **({"page": s["page"]} if s.get("page") else {})} for s in e["sources"]]}
                for e in finding_evidence(Path(case), fid)]
    return {"id": fid, "rule": found["rule"], "rule_name": found.get("rule_name"), "severity": found["severity"],
            "title": found["title"], "question": found.get("question"), "explanation": found.get("explanation"),
            "parties": finding_parties(case, fid), "evidence": evidence,
            "caution": "An investigative lead, not proof of wrongdoing or source authenticity."}


def _find_entities(case, args):
    text = str(args.get("text") or "").strip().lower()
    db = graph.connect(case, read_only=True)
    try:
        rows = graph.q(db, "MATCH (n) WHERE labels(n)[0] IN $labels RETURN n.id AS id, labels(n)[0] AS label, "
                           "coalesce(n.name, n.id) AS name, n.aliases AS aliases ORDER BY name",
                       {"labels": ["Person", "Organization", "Account", "Device", "File", "Contract", "Location"]})
    finally:
        db.close()
    hits = [r for r in rows if not text or text in r["id"].lower() or text in str(r["name"]).lower()
            or any(text in str(a).lower() for a in r["aliases"] or [])]
    return {"entities": hits[:50], "count": len(hits)}


def _evidence_tree(case, args):
    from .evidence_tree import evidence_tree
    return evidence_tree(case, _ids(args.get("entity_ids"), "entity_ids"))


def _read_document(case, args):
    doc = args.get("document_id")
    if not isinstance(doc, str) or not doc:
        raise ValueError("'document_id' is required (see case_overview)")
    start = max(1, int(args.get("from_line") or 1))
    end = int(args.get("to_line") or start + 39)
    if end < start or end - start + 1 > MAX_LINES:
        raise ValueError(f"Ask for 1 to {MAX_LINES} lines")
    db = graph.connect(case, read_only=True)
    try:
        rows = graph.q(db, "MATCH (d:Document {id:$id}) RETURN d.text AS text, d.sha256 AS sha", {"id": doc})
    finally:
        db.close()
    if not rows:
        raise ValueError(f"No document {doc} in this case")
    lines = (rows[0]["text"] or "").splitlines()
    return {"document": doc, "sha256": rows[0]["sha"], "total_lines": len(lines),
            "lines": [{"line": i, "text": lines[i - 1]} for i in range(start, min(end, len(lines)) + 1)]}


def _run_cypher(case, args):
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("'query' is required")
    res = graph.read_query(case, query, args.get("params") or {})
    return json.loads(graph.dump_json(res))


def _check_integrity(case, args):
    from .integrity import check
    db = graph.connect(case, read_only=True)
    try:
        res = check(db)
    finally:
        db.close()
    return {"ok": res["ok"], "checks": [{"check": c["check"], "what": c["what"], "ok": c["ok"], "violations": c["violations"]}
                                     for c in res["checks"]],
            "counts": res.get("counts")}


TOOLS = {
    "case_overview": (_case_overview, "Counts of documents, events, entities and findings in the case, the document "
                      "list and the recorded rule run.", {}),
    "list_findings": (_list_findings, "Findings produced by the fixed Cypher rules (R1-R9, with R10 corroboration), "
                      "most severe first. Optional filters: rule (e.g. 'R4'), severity.",
                      {"rule": {"type": "string"}, "severity": {"type": "string",
                                                                "enum": ["critical", "high", "medium", "low"]}}),
    "get_finding": (_get_finding, "One finding with its explanation, the parties it names and every evidence event "
                    "with the source document, line and exact quote.", {"finding_id": {"type": "string"}}),
    "find_entities": (_find_entities, "Search people, companies, accounts, devices, files, contracts and locations "
                      "by name, alias or ID. Returns entity IDs for evidence_tree.", {"text": {"type": "string"}}),
    "evidence_tree": (_evidence_tree, "Minimal evidence tree (Steiner tree): the fewest admitted, source-cited "
                      "relationships that connect 2-16 entities, each with document, line and quote checked against "
                      "the stored text. Exact for 2-3 entities.",
                      {"entity_ids": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 16}}),
    "read_document": (_read_document, f"Numbered lines of a source document (at most {MAX_LINES} per call) and its "
                      "SHA-256, to verify a quote yourself.",
                      {"document_id": {"type": "string"}, "from_line": {"type": "integer", "minimum": 1},
                       "to_line": {"type": "integer", "minimum": 1}}),
    "run_cypher": (_run_cypher, "Run a read-only Cypher query on the Relate case file (write clauses are refused, "
                   "time-limited, row-capped).", {"query": {"type": "string"}, "params": {"type": "object"}}),
    "check_integrity": (_check_integrity, "Re-run the case integrity checks: document hashes, quotes on their lines, "
                        "quarantine isolation, audit trail.", {}),
}
REQUIRED = {"get_finding": ["finding_id"], "evidence_tree": ["entity_ids"], "read_document": ["document_id"],
            "run_cypher": ["query"]}


def tool_list() -> list[dict]:
    return [{"name": name, "description": desc,
             "inputSchema": {"type": "object", "properties": props, "required": REQUIRED.get(name, []),
                             "additionalProperties": False},
             "annotations": {"readOnlyHint": True, "openWorldHint": False}}
            for name, (_, desc, props) in TOOLS.items()]


def call_tool(case, name: str, args: dict | None) -> dict:
    """Result in MCP form. Tool errors come back as isError results the agent can read and fix."""
    if name not in TOOLS:
        return {"content": [{"type": "text", "text": f"Unknown tool {name!r}"}], "isError": True}
    try:
        data = TOOLS[name][0](case, args or {})
    except (ValueError, TypeError) as exc:
        return {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True}
    except Exception as exc:  # the case file or query failed: report, keep serving
        return {"content": [{"type": "text", "text": f"Error: {type(exc).__name__}: {exc}"}], "isError": True}
    text = graph.dump_json(data)
    return {"content": [{"type": "text", "text": text}], "structuredContent": json.loads(text), "isError": False}


def handle(case, message: dict) -> dict | None:
    """One JSON-RPC message in, one response out (None for notifications)."""
    method, mid = message.get("method"), message.get("id")
    if mid is None:
        return None
    if method == "initialize":
        asked = (message.get("params") or {}).get("protocolVersion")
        result = {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                  "capabilities": {"tools": {"listChanged": False}}, "serverInfo": SERVER_INFO,
                  "instructions": INSTRUCTIONS}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tool_list()}
    elif method == "tools/call":
        params = message.get("params") or {}
        result = call_tool(case, params.get("name"), params.get("arguments"))
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(case, stdin=None, stdout=None) -> None:
    case = str(Path(case).resolve())
    if not Path(case).is_file():
        raise SystemExit(f"Case file not found: {case}")
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for raw in stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            reply = handle(case, message) if isinstance(message, dict) else \
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False, default=str) + "\n")
            stdout.flush()
