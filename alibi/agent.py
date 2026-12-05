"""The explaining agent.

The rules decide WHAT is anomalous. The agent only explains WHY, using an evidence pack
pulled from the graph (events + verbatim source quotes + line numbers). It cannot add
findings, and every sentence must cite a source line. Without a reachable local LLM the
deterministic template explanations written by the rules are used instead.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict

from . import graph
from .llm import LLM, LLMError
from .rules import SEVERITY_ORDER, fmt_dt

SEVERITY_WEIGHT = {"critical": 5, "high": 3, "medium": 2, "low": 1}

# --------------------------------------------------------------------------------------
# Evidence packs
# --------------------------------------------------------------------------------------
EVIDENCE_Q = """
MATCH (f:Finding {id: $id})-[:EVIDENCE]->(e:Event)
OPTIONAL MATCH (e)-[:AT]->(l:Location)
OPTIONAL MATCH (e)-[:CLAIMED_BY]->(c:Person)
OPTIONAL MATCH (e)-[s:SOURCED_FROM]->(d:Document)
OPTIONAL MATCH (e)-[:DERIVED_FROM]->(src:Event)-[s2:SOURCED_FROM]->(d2:Document)
WITH e, l, c, collect(DISTINCT {doc: d.id, line: s.line, quote: s.quote}) +
              collect(DISTINCT {doc: d2.id, line: s2.line, quote: s2.quote}) AS sources
OPTIONAL MATCH (e)-[r:INVOLVES]->(x)
WITH e, l, c, sources, collect(DISTINCT coalesce(x.name, x.id) + ' (' + r.role + ')') AS who
RETURN e.id AS id, e.kind AS kind, e.at AS at, e.end_at AS end_at, e.precision_min AS precision_min,
       e.basis AS basis, e.summary AS summary, l.name AS location, c.name AS claimant, who,
       [s IN sources WHERE s.doc IS NOT NULL] AS sources
ORDER BY e.at
"""


def evidence_pack(db, finding: dict) -> list[dict]:
    rows = graph.q(db, EVIDENCE_Q, {"id": finding["id"]})
    for r in rows:
        r["at"] = fmt_dt(r["at"])
        r["end_at"] = fmt_dt(r["end_at"]) if r["end_at"] else None
    return rows


def pack_as_text(finding: dict, pack: list[dict]) -> str:
    lines = [f"FINDING [{finding['rule']} {finding['rule_name']}] {finding['title']}",
             f"Rule question: {finding['question']}",
             f"Computed facts: {json.dumps(finding.get('facts', {}), ensure_ascii=False, default=str)}",
             "EVIDENCE (each item: kind, time, place, basis, people, sources):"]
    for i, e in enumerate(pack, 1):
        span = f"{e['at']}" + (f" -> {e['end_at']}" if e["end_at"] else "")
        prec = f" (+/-{e['precision_min']} min)" if e.get("precision_min") else ""
        lines.append(f"{i}. {e['kind']} at {span}{prec}; place: {e['location'] or '-'}; basis: {e['basis']}"
                     + (f" (claimed by {e['claimant']})" if e["claimant"] else "") + f"; people: {', '.join(e['who'])}")
        for s in e["sources"]:
            lines.append(f"   source [{s['doc']}:{s['line']}] \"{s['quote']}\"")
    return "\n".join(lines)


EXPLAIN_SYSTEM = """You are a senior forensic investigator writing one paragraph for a case report.
You receive ONE finding that a deterministic rule engine produced from a case graph, with its evidence.
Write 3-5 sentences:
 1) state precisely which facts collide (times with time zones, places, people);
 2) say why this matters for the investigation;
 3) name the most plausible innocent explanation and what evidence would rule it in or out;
 4) end with one concrete next investigative step.
Rules: use ONLY the evidence given; cite every factual sentence with the bracketed source tags exactly as given,
e.g. [16_access_control_log_HQ_2026-03-12:23]; do not invent documents, people or numbers; do not
declare anyone guilty - say what the records show. Plain text, no headings, no bullet points."""


def explain_finding(llm: LLM, finding: dict, pack: list[dict]) -> str:
    text = llm.chat(EXPLAIN_SYSTEM, pack_as_text(finding, pack), max_tokens=700).strip()
    return re.sub(r"\n{2,}", "\n", text)


def explain_all(db, llm: LLM | None = None, log=print) -> int:
    """Attach LLM explanations to every Finding in the graph. Returns how many were written."""
    from .rules import load_findings
    llm = llm or LLM()
    if not llm.available():
        log(f"LLM at {llm.cfg.base_url} not reachable - keeping template explanations.")
        return 0
    n = 0
    for f in load_findings(db):
        pack = evidence_pack(db, f)
        try:
            text = explain_finding(llm, f, pack)
        except LLMError as e:
            log(f"  ! {f['id']}: {e}")
            continue
        db.execute("MATCH (f:Finding {id: $id}) SET f.template_explanation = coalesce(f.template_explanation, f.explanation), "
                   "f.explanation = $t, f.explanation_source = $src", {"id": f["id"], "t": text, "src": "llm:" + llm.cfg.model})
        n += 1
        log(f"  - explained {f['rule']} {f['title'][:70]}")
    return n


# --------------------------------------------------------------------------------------
# Who is implicated (deterministic) + connect-the-dots paths
# --------------------------------------------------------------------------------------
def suspect_board(db) -> list[dict]:
    """Rank people by severity-weighted findings that implicate them (as subject) or that rest on their own
    contradicted claims."""
    rows = graph.q(db, """
        MATCH (f:Finding)
        OPTIONAL MATCH (f)-[:IMPLICATES]->(p:Person)
        OPTIONAL MATCH (f)-[:EVIDENCE]->(:Event)-[:CLAIMED_BY]->(c:Person)
        WITH f, collect(DISTINCT p) + collect(DISTINCT c) AS people
        UNWIND people AS person
        WITH person, f
        WHERE person IS NOT NULL
        RETURN person.id AS id, person.name AS name, person.title AS title,
               collect(DISTINCT {rule: f.rule, severity: f.severity, title: f.title}) AS findings
    """)
    out = []
    for r in rows:
        score = sum(SEVERITY_WEIGHT.get(f["severity"], 1) for f in r["findings"])
        out.append({**r, "score": score,
                    "findings": sorted(r["findings"], key=lambda f: SEVERITY_ORDER.get(f["severity"], 9))})
    return sorted(out, key=lambda r: -r["score"])


FACT_RELS = "HOLDS|PAID|OWNS|DIRECTOR_OF|RELATED_TO|ISSUED_TO|EMPLOYED_BY|PARTY_TO|LOCATED_IN"


def connect_dots(db, a_id: str, b_id: str, max_hops: int = 8) -> list[dict]:
    """Shortest chain of *facts* (no documents, no events) linking two entities."""
    rows = graph.q(db, f"""
        MATCH p = SHORTEST 1 (a {{id: $a}})-[:{FACT_RELS}]-{{1,{max_hops}}}(b {{id: $b}})
        RETURN [n IN nodes(p) | {{id: n.id, name: coalesce(n.name, n.id), label: labels(n)[0]}}] AS nodes,
               [r IN relationships(p) | {{type: type(r), doc: r.doc, quote: r.quote, amount: r.amount,
                                         from: startNode(r).id}}] AS rels
    """, {"a": a_id, "b": b_id})
    if not rows:
        return []
    nodes, rels = rows[0]["nodes"], rows[0]["rels"]
    steps = []
    for i, r in enumerate(rels):
        a, b = nodes[i], nodes[i + 1]
        fwd = r["from"] == a["id"]
        steps.append({"from": a["name"], "to": b["name"], "type": r["type"], "forward": fwd,
                      "doc": r.get("doc"), "quote": r.get("quote"), "amount": r.get("amount")})
    return steps


def describe_path(steps: list[dict]) -> str:
    # collapse  Org -HOLDS-> acct -PAID-> acct <-HOLDS- Org  into  "Org paid USD n to Org"
    steps = list(steps)
    merged, i = [], 0
    while i < len(steps):
        if (i + 2 < len(steps) and steps[i]["type"] == "HOLDS" and steps[i + 1]["type"] == "PAID"
                and steps[i + 2]["type"] == "HOLDS"):
            payer, payee = steps[i]["from"], steps[i + 2]["to"]
            if not steps[i + 1]["forward"]:
                payer, payee = payee, payer
            merged.append({"from": payer, "to": payee, "type": "PAID", "forward": True, "amount": steps[i + 1].get("amount")})
            i += 3
        else:
            merged.append(steps[i])
            i += 1
    parts = []
    for s in merged:
        verb = {"HOLDS": "holds", "PAID": "paid", "OWNS": "owns", "DIRECTOR_OF": "is director of",
                "RELATED_TO": "is related to", "ISSUED_TO": "was issued to", "EMPLOYED_BY": "is employed by",
                "PARTY_TO": "is party to", "LOCATED_IN": "is located in"}[s["type"]]
        a, b = (s["from"], s["to"]) if s["forward"] else (s["to"], s["from"])
        if s["type"] == "PAID":
            parts.append(f"{a} paid" + (f" USD {s['amount']:,.0f}" if s.get("amount") else "") + f" to {b}")
        else:
            parts.append(f"{a} {verb} {b}")
    return " -> ".join(parts)


# --------------------------------------------------------------------------------------
# Case brief
# --------------------------------------------------------------------------------------
BRIEF_SYSTEM = """You are the lead forensic investigator. From the list of machine-verified findings below, write a
case brief of 150-250 words: (1) the most likely sequence of events, (2) who is implicated and how strongly,
(3) which findings are independent corroboration of each other, (4) the three most important next steps.
Refer to findings by their ids in brackets, e.g. [R4]. Do not introduce facts that are not in the findings.
Do not declare guilt; describe what the records support."""


def case_brief(db, llm: LLM | None = None) -> tuple[str, str]:
    """Returns (text, source). Falls back to a deterministic brief without an LLM."""
    from .rules import load_findings
    findings = load_findings(db)
    board = suspect_board(db)
    listing = "\n".join(f"[{f['rule']}] ({f['severity']}) {f['title']} :: {f['explanation']}" for f in findings)
    llm = llm or LLM()
    if llm.available():
        try:
            return llm.chat(BRIEF_SYSTEM, listing, max_tokens=900).strip(), "llm:" + llm.cfg.model
        except LLMError:
            pass
    by_sev = defaultdict(int)
    for f in findings:
        by_sev[f["severity"]] += 1
    lines = [f"{len(findings)} findings: " + ", ".join(f"{n} {s}" for s, n in sorted(by_sev.items(), key=lambda x: SEVERITY_ORDER[x[0]])) + "."]
    if board:
        top = board[0]
        lines.append(f"Most implicated: {top['name']} ({top.get('title') or 'n/a'}) - {len(top['findings'])} findings, "
                     f"weighted score {top['score']}: " + "; ".join(f"[{f['rule']}] {f['title']}" for f in top["findings"][:6]) + ".")
        for p in board[1:4]:
            lines.append(f"Also linked: {p['name']} (score {p['score']}): " + "; ".join(f"[{f['rule']}]" for f in p["findings"]) + ".")
    return "\n".join(lines), "deterministic"


# --------------------------------------------------------------------------------------
# Ask the case (text -> Cypher, read-only)
# --------------------------------------------------------------------------------------
ASK_SYSTEM = """You translate an investigator's question into ONE read-only Cypher query for a Relate graph.
Schema:
(:Person {id,name,title,login,approval_limit_usd}) (:Organization {id,name,registered_on:date,jurisdiction})
(:Account {id,number}) (:Location {id,name,city,lat,lon}) (:Device {id,name,kind,serial}) (:File {id,name,classification})
(:Contract {id,number}) (:Document {id,title,doc_type}) (:Finding {id,rule,severity,title,explanation})
(:Event {id,kind,at:datetime,end_at,basis:'record'|'testimony',summary,amount,topic,precision_min})
(Event)-[:INVOLVES {role}]->(Person|Organization)  (Event)-[:AT]->(Location)  (Event)-[:ON_DEVICE]->(Device)
(Event)-[:TOUCHES]->(File)  (Event)-[:FROM_ACCOUNT|TO_ACCOUNT]->(Account)  (Event)-[:CLAIMED_BY]->(Person)
(Event)-[:SOURCED_FROM {quote,line}]->(Document)  (Account)-[:PAID {amount,at}]->(Account)
(Person)-[:RELATED_TO|OWNS|DIRECTOR_OF|EMPLOYED_BY]->(...)  (Organization)-[:HOLDS]->(Account)
(Device)-[:ISSUED_TO]->(Person)  (Finding)-[:EVIDENCE]->(Event)  (Finding)-[:IMPLICATES]->(entity)
Event kinds include BADGE_IN, BADGE_OUT, ON_SITE, MEETING, SIGNATURE, LOGIN, FILE_ACCESS, USB_MOUNT, FLIGHT, STAY,
PAYMENT, APPROVAL, DENIAL. Return only the query, no explanation, no code fences. Always end with LIMIT 50."""

WRITE_PATTERN = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD|CALL\s+db\.|FOREACH|INSERT)\b", re.I)


def ask(llm: LLM, case_path, question: str) -> tuple[str, list[dict]]:
    cypher = llm.chat(ASK_SYSTEM, question, max_tokens=400).strip().strip("`")
    cypher = re.sub(r"^cypher\s*", "", cypher, flags=re.I).strip()
    if WRITE_PATTERN.search(cypher):
        raise ValueError(f"Refusing non read-only query: {cypher}")
    db = graph.connect(case_path, read_only=True)
    try:
        return cypher, graph.q(db, cypher)
    finally:
        db.close()
