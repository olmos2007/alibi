"""Planted paradoxes: (rule, regex on the lower-case finding title).

Matching by names/times, not ids, so LLM output is scored fairly.
"""
from __future__ import annotations

import re

EXPECTED_BASE = [
    ("R1", r"yusupova"),
    ("R2", r"aliev.*14:00"),
    ("R2", r"aliev.*departure.*19:41"),
    ("R3", r"kestrel"),
    ("R4", r"kestrel.*ostrava.*bluewater"),
    ("R2", r"karimova.*almaty"),
    ("R2", r"aliev.*chorsu"),
    ("R2", r"saidov.*login"),
    ("R5", r"versions"),
    ("R6", r"aliev.*kestrel"),
    ("R7", r"kestrel.*limit"),
    ("R8", r"usb"),
    ("R9", r"aliev denies .*tie.*yusupova"),
    ("R9", r"aliev denies having"),
    ("R9", r"yusupova denies .*tie.*aliev"),
    ("R9", r"yusupova denies owning.*ostrava"),
]

# after adding demo_upload/31_bank_statement_rustam_personal_2026-04.txt
EXPECTED_AFTER_UPLOAD = EXPECTED_BASE + [("R4", r"came back to .*aliev")]


def score(findings: list[dict], expected=EXPECTED_BASE) -> dict:
    """Greedy one-to-one matching of findings to expected paradoxes."""
    used, matched = set(), []
    for rule, pattern in expected:
        hit = next((f for f in findings if f["id"] not in used and f["rule"] == rule
                    and re.search(pattern, f["title"].lower())), None)
        if hit:
            used.add(hit["id"])
            matched.append((rule, pattern))
    missed = [e for e in expected if e not in matched]
    extra = [f["title"] for f in findings if f["id"] not in used]
    return {"planted": len(expected), "found": len(matched), "reported": len(findings),
            "recall": round(len(matched) / len(expected), 3) if expected else 0.0,
            "precision": round(len(matched) / len(findings), 3) if findings else 0.0,
            "missed": [f"{r}: {p}" for r, p in missed], "unexpected": extra}
