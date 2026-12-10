# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Planted paradoxes, identified by structured fields of a finding, not by its title text.

An item is (rule, check, subjects, documents):
- rule and check: the rule and its variant (facts["check"]: 'badge log', 'alibi interval', 'round trip',
  'kickback'); None = the rule has one variant;
- subjects: name tokens each of which must be in one implicated entity's name or id
  ('aliev' matches person:rustam_aliev, "R. Aliev", "Aliev Rustam"); names and files do not depend on
  the ids a model picks, so LLM output is scored fairly;
- documents: file-name prefixes that must all be among the finding's evidence documents, so a
  finding with the right people built on the wrong documents does not count.
"""
from __future__ import annotations

from .extract import norm_name

EXPECTED_BASE = [
    ("R1", None, ("yusupova",), ("08", "09")),
    ("R2", "badge log", ("aliev",), ("16", "18")),
    ("R2", "badge log", ("aliev",), ("17", "18")),
    ("R3", None, ("kestrel",), ("07", "11")),
    ("R4", "round trip", (), ("11", "12", "13")),
    ("R2", "alibi interval", ("aliev",), ("18", "25")),
    ("R2", "alibi interval", ("yusupova",), ("16", "23")),
    ("R2", "alibi interval", ("saidov",), ("26", "27")),
    ("R5", None, (), ("18", "19", "23")),
    ("R6", None, ("aliev", "kestrel"), ("14",)),
    ("R7", None, ("aliev", "kestrel"), ("14",)),
    ("R8", None, ("saidov", "kst 8gb 0921"), ("27",)),
    ("R9", None, ("aliev", "yusupova"), ("18",)),
    ("R9", None, ("aliev", "kst 8gb 0921"), ("18",)),
    ("R9", None, ("yusupova", "aliev"), ("23",)),
    ("R9", None, ("yusupova", "ostrava"), ("23",)),
]

# after adding demo_upload/31_bank_statement_rustam_aliev_personal_2026-04.txt
EXPECTED_AFTER_UPLOAD = EXPECTED_BASE + [("R4", "kickback", ("aliev",), ("14", "31"))]


def _from_docs(f: dict, prefixes) -> bool:
    docs = f.get("evidence_docs") or []
    return all(any(d.startswith(p + "_") for d in docs) for p in prefixes)


def _implicates(f: dict, tokens, names: dict) -> bool:
    """Every expected token sequence is in the name or id of one implicated entity."""
    words = [set(norm_name(s).split()) | set(norm_name(names.get(s, "")).split()) for s in f.get("subjects") or []]
    return all(any(set(norm_name(t).split()) <= w for w in words) for t in tokens)


def _hit(f: dict, item, names: dict) -> bool:
    rule, check, subjects, docs = item
    return (f["rule"] == rule and (check is None or (f.get("facts") or {}).get("check") == check)
            and _implicates(f, subjects, names) and _from_docs(f, docs))


def score(findings: list[dict], expected=EXPECTED_BASE, names: dict | None = None) -> dict:
    """Greedy one-to-one matching of findings to expected paradoxes.
    `names`: entity id -> name in the graph the findings come from (ids alone are used otherwise)."""
    names = names or {}
    used, matched = set(), []
    for item in expected:
        hit = next((f for f in findings if f["id"] not in used and _hit(f, item, names)), None)
        if hit:
            used.add(hit["id"])
            matched.append(item)
    missed = [e for e in expected if e not in matched]
    extra = [f["title"] for f in findings if f["id"] not in used]
    found, planted, reported = len(matched), len(expected), len(findings)
    precision = round(found / reported, 3) if reported else 0.0
    recall = round(found / planted, 3) if planted else 0.0
    return {"planted": planted, "found": found, "reported": reported, "recall": recall, "precision": precision,
            "f1": round(2 * precision * recall / (precision + recall), 3) if precision + recall else 0.0,
            "false_positives": reported - found, "false_negatives": planted - found,
            "missed": [f"{r}{' (' + c + ')' if c else ''}: {', '.join(s) or '-'} (docs {', '.join(d)})"
                       for r, c, s, d in missed],
            "unexpected": extra}
