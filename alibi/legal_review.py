"""Review source-linked legal facts entered by an analyst or embedded as LEGAL records."""
from datetime import date
from decimal import Decimal
import json
import re
from .legal_templates import explicit_fact


FIELDS = {
    "authority": "issuer signer mandate start end limit currency",
    "contract": "deal issuer counterparty signer mandate signed amount currency",
    "clause": "deal clause scope value",
    "control": "party controller start end",
}


def review(documents, annotations=()):
    facts, gaps, leads = [], [], []
    def add(doc, line, record):
        if not isinstance(record, dict):
            raise ValueError("Expected a fact object")
        kind = record.get("kind")
        if kind not in FIELDS:
            raise ValueError("Unknown fact kind")
        required = FIELDS[kind].split()
        if set(record) != {"kind", *required} or any(not isinstance(record[k], str) or
                not record[k].strip() or record[k] != record[k].strip() for k in required):
            raise ValueError(f"Expected nonempty string fields: {FIELDS[kind]}")
        for k in ("start", "end", "signed"):
            if k in record:
                date.fromisoformat(record[k])
                if date.fromisoformat(record[k]).isoformat() != record[k]:
                    raise ValueError("Use YYYY-MM-DD")
        if "start" in record and record["start"] > record["end"]:
            raise ValueError("Reversed validity interval")
        for k in ("amount", "limit"):
            if k in record and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", record[k]):
                raise ValueError("Expected nonnegative decimal amount")
        if "currency" in record and not re.fullmatch("[A-Z]{3}", record["currency"]):
            raise ValueError("Expected a three-letter currency")
        lines = documents[doc].splitlines()
        if type(line) is not int or not 1 <= line <= len(lines) or not lines[line-1].strip():
            raise ValueError("Invalid source line")
        facts.append(dict(record, source={"document":doc, "line":line, "quote":lines[line-1]}))

    for doc, text in documents.items():
        for i, line in enumerate(text.splitlines(), 1):
            if line.startswith("LEGAL "):
                add(doc, i, json.loads(line[6:]))
            elif fact := explicit_fact(line):
                add(doc, i, fact)
    for row in annotations:
        if not isinstance(row, dict) or set(row) != {"document", "line", "fact"} or row["document"] not in documents:
            raise ValueError("Each annotation needs a loaded document, line and fact")
        add(row["document"], row["line"], row["fact"])
    for doc in documents:
        if not any(f["source"]["document"] == doc for f in facts):
            gaps.append({"reason":"no reviewed facts", "document":doc})

    def flag(output, reason, *rows):
        output.append({"reason":reason, "evidence":[r["source"] for r in rows]})

    for contract in (r for r in facts if r["kind"] == "contract"):
        mandates = [r for r in facts if r["kind"] == "authority" and
                    all(contract[k] == r[k] for k in ("mandate","issuer","signer"))]
        if len(mandates) != 1:
            flag(gaps, "missing or ambiguous mandate", contract, *mandates)
        else:
            mandate = mandates[0]
            if not mandate["start"] <= contract["signed"] <= mandate["end"]:
                flag(leads, "signature outside mandate dates", contract, mandate)
            if contract["currency"] != mandate["currency"]:
                flag(gaps, "incomparable currencies", contract, mandate)
            elif Decimal(contract["amount"]) > Decimal(mandate["limit"]):
                flag(leads, "signature above mandate limit", contract, mandate)
        controls = [r for r in facts if r["kind"] == "control" and
                    r["start"] <= contract["signed"] <= r["end"]]
        for a in controls:
            for b in controls:
                if (a["party"] == contract["issuer"] and b["party"] == contract["counterparty"] and
                        a["party"] != b["party"] and a["controller"] == b["controller"]):
                    flag(leads, "shared controller on signing date", contract, a, b)
    clauses = [r for r in facts if r["kind"] == "clause"]
    for i, a in enumerate(clauses):
        for b in clauses[:i]:
            if all(a[k] == b[k] for k in ("deal","clause","scope")) and a["value"] != b["value"]:
                flag(leads, "conflicting clause values in same scope", a, b)
    covered = {(r["source"]["document"], r["source"]["line"]) for r in facts}
    for doc, text in documents.items():
        unreviewed = [i for i, line in enumerate(text.splitlines(), 1) if line.strip() and (doc, i) not in covered]
        if unreviewed:
            gaps.append({"reason":"unreviewed source lines", "document":doc, "lines":unreviewed})
    return {"reviewed_facts":len(facts), "leads":leads, "gaps":gaps}
