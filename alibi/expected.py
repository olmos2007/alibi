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
from .scoring import maximum_matching, prf, ratio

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
    """Maximum one-to-one matching of findings to expected paradoxes, in total and per rule.
    `names`: entity id -> name in the graph the findings come from (ids alone are used otherwise)."""
    names = names or {}
    pairs = maximum_matching(range(len(expected)),
                             lambda i: [k for k, f in enumerate(findings) if _hit(f, expected[i], names)])
    used = set(pairs.values())
    missed = [e for i, e in enumerate(expected) if i not in pairs]
    found, planted, reported = len(pairs), len(expected), len(findings)
    per_rule = {}
    for rule in sorted({e[0] for e in expected} | {f["rule"] for f in findings}, key=lambda r: (len(r), r)):
        n = sum(e[0] == rule for e in expected)
        tp = sum(expected[i][0] == rule for i in pairs)
        fp = sum(f["rule"] == rule for k, f in enumerate(findings) if k not in used)
        per_rule[rule] = {"planted": n, "found": tp, "missed": n - tp, "false_positives": fp,
                          "precision": ratio(tp, tp + fp), "recall": ratio(tp, n)}
    return {"planted": planted, "found": found, "reported": reported, **prf(found, reported - found, planted - found),
            "false_positives": reported - found, "false_negatives": planted - found, "per_rule": per_rule,
            "missed": [f"{r}{' (' + c + ')' if c else ''}: {', '.join(s) or '-'} (docs {', '.join(d)})"
                       for r, c, s, d in missed],
            "unexpected": [f["title"] for k, f in enumerate(findings) if k not in used]}
