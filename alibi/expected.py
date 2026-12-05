"""Planted paradoxes of the demo case, as (rule, regex on the lower-cased finding title).

Regexes match on names and times, not on internal ids, so findings produced from an LLM's
extraction (which may pick different entity ids) are scored the same way as the reference.
"""
from __future__ import annotations

import re

EXPECTED_BASE = [
    ("R1", r"yusupova"),
    ("R2", r"aliev.*14:00"),
    ("R2", r"aliev.*departure.*19:41"),
    ("R3", r"kestrel"),
    ("R4", r"kestrel.*ostrava.*bluewater"),
    ("R5", r"karimova.*almaty"),
    ("R5", r"aliev.*chorsu"),
    ("R5", r"saidov.*login"),
    ("R6", r"versions"),
    ("R7", r"aliev.*kestrel"),
    ("R8", r"kestrel.*limit"),
    ("R9", r"usb"),
    ("R10", r"aliev denies .*tie.*yusupova"),
    ("R10", r"aliev denies having"),
    ("R10", r"yusupova denies .*tie.*aliev"),
    ("R10", r"yusupova denies owning.*ostrava"),
]

# after adding demo_upload/31_bank_statement_rustam_personal_2026-04.txt
EXPECTED_AFTER_UPLOAD = EXPECTED_BASE + [("R12", r"kestrel.*aliev")]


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
