"""Planted paradoxes: (rule, regex on the lower-case finding title, source documents).

A finding counts as the planted one only if its rule matches, its title names the right people or
things, AND its evidence comes from the documents the paradox was planted in (file-name prefixes).
Names, times and document files do not depend on the ids a model picks, so LLM output is scored
fairly; a finding with the right words but built on the wrong documents does not count.
"""
from __future__ import annotations

import re

EXPECTED_BASE = [
    ("R1", r"yusupova", ("08", "09")),
    ("R2", r"aliev.*14:00", ("16", "18")),
    ("R2", r"aliev.*departure.*19:41", ("17", "18")),
    ("R3", r"kestrel", ("07", "11")),
    ("R4", r"kestrel.*ostrava.*bluewater", ("11", "12", "13")),
    ("R2", r"karimova.*almaty", ("18", "25")),
    ("R2", r"aliev.*chorsu", ("16", "23")),
    ("R2", r"saidov.*login", ("26", "27")),
    ("R5", r"versions", ("18", "19", "23")),
    ("R6", r"aliev.*kestrel", ("14",)),
    ("R7", r"kestrel.*limit", ("14",)),
    ("R8", r"usb", ("27",)),
    ("R9", r"aliev denies .*tie.*yusupova", ("18",)),
    ("R9", r"aliev denies having", ("18",)),
    ("R9", r"yusupova denies .*tie.*aliev", ("23",)),
    ("R9", r"yusupova denies owning.*ostrava", ("23",)),
]

# after adding demo_upload/31_bank_statement_rustam_aliev_personal_2026-04.txt
EXPECTED_AFTER_UPLOAD = EXPECTED_BASE + [("R4", r"came back to .*aliev", ("14", "31"))]


def _from_docs(f: dict, prefixes) -> bool:
    docs = f.get("evidence_docs") or []
    return all(any(d.startswith(p + "_") for d in docs) for p in prefixes)


def score(findings: list[dict], expected=EXPECTED_BASE) -> dict:
    """Greedy one-to-one matching of findings to expected paradoxes."""
    used, matched = set(), []
    for item in expected:
        rule, pattern, docs = item
        hit = next((f for f in findings if f["id"] not in used and f["rule"] == rule
                    and re.search(pattern, f["title"].lower()) and _from_docs(f, docs)), None)
        if hit:
            used.add(hit["id"])
            matched.append(item)
    missed = [e for e in expected if e not in matched]
    extra = [f["title"] for f in findings if f["id"] not in used]
    return {"planted": len(expected), "found": len(matched), "reported": len(findings),
            "recall": round(len(matched) / len(expected), 3) if expected else 0.0,
            "precision": round(len(matched) / len(findings), 3) if findings else 0.0,
            "missed": [f"{r}: {p} (docs {', '.join(d)})" for r, p, d in missed], "unexpected": extra}
