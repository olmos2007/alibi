"""Score an LLM's extraction (data/extracted/...) against the hand-labelled reference.

Events: same document, same kind, |time difference| <= 2 min (after time-zone normalisation), and at
least one shared participant (or both without participants). Ids are compared after the same
alias-based resolution the pipeline uses, so a model that names "person:r_aliev" still matches.
Findings: build a case from the model's extraction, run the rules, and match findings to the
planted paradoxes (alibi/expected.py) -> precision / recall of the contradictions themselves.
"""
from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from . import graph
from .expected import EXPECTED_BASE, score
from .extract import Registry, normalise, parse_dt
from .pipeline import ROOT, build, load_gazetteer, seed_registry
from .rules import run_rules

README_START, README_END = "<!-- EVAL:START -->", "<!-- EVAL:END -->"


def _t(s):
    iso, _ = parse_dt(s)
    return datetime.fromisoformat(iso) if iso else None


def _match(a, b) -> bool:
    if a["kind"] != b["kind"]:
        return False
    ta, tb = _t(a["at"]), _t(b["at"])
    if not ta or not tb or abs((ta - tb).total_seconds()) > 120:
        return False
    pa = {p["id"] for p in a["participants"]}
    pb = {p["id"] for p in b["participants"]}
    return (not pa and not pb) or bool(pa & pb)


def _normalised_docs(raws: dict, cases: Path) -> dict:
    """Run every raw extraction through the real normaliser with one shared registry (same as build)."""
    reg = Registry()
    seed_registry(reg, load_gazetteer())
    out = {}
    for doc_id in sorted(raws):
        p = cases / f"{doc_id}.txt"
        text = p.read_text(encoding="utf-8") if p.exists() else ""
        out[doc_id] = normalise(raws[doc_id], doc_id, text, reg)
    return out


def evaluate(cache_dir: Path | None = None, cases: Path | None = None) -> dict:
    cache_dir = cache_dir or ROOT / "data" / "extracted"
    cases = cases or ROOT / "case_files"
    gt = {k: v for k, v in json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8")).items()
          if not k.startswith("_")}
    pred_raw = {}
    for doc_id in gt:
        p = cache_dir / f"{doc_id}.json"
        pred_raw[doc_id] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"events": []}
    missing_docs = [d for d in gt if not (cache_dir / f"{d}.json").exists()]
    ref, pred = _normalised_docs(gt, cases), _normalised_docs(pred_raw, cases)

    tp, fp, fn = Counter(), Counter(), Counter()
    ungrounded = 0
    for doc_id in gt:
        used = set()
        for r in ref[doc_id]["events"]:
            hit = next((i for i, e in enumerate(pred[doc_id]["events"]) if i not in used and _match(r, e)), None)
            if hit is None:
                fn[r["kind"]] += 1
            else:
                used.add(hit)
                tp[r["kind"]] += 1
        for i, e in enumerate(pred[doc_id]["events"]):
            ungrounded += 0 if e["grounded"] else 1
            if i not in used:
                fp[e["kind"]] += 1
    T, P, N = sum(tp.values()), sum(fp.values()), sum(fn.values())
    res = {"events": {"precision": round(T / (T + P), 3) if T + P else 0.0,
                      "recall": round(T / (T + N), 3) if T + N else 0.0,
                      "tp": T, "fp": P, "fn": N, "ungrounded": ungrounded,
                      "missed_by_kind": dict(fn), "extra_by_kind": dict(fp)},
           "documents_missing_from_cache": missing_docs}
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "eval.rl"
        build(cases, out, source="cache", cache_dir=cache_dir, log=lambda *a: None) if not missing_docs else None
        if not missing_docs:
            db = graph.connect(out)
            findings = run_rules(db)
            db.close()
            res["findings"] = score(findings, EXPECTED_BASE)
        else:
            res["findings"] = {"planted": len(EXPECTED_BASE), "found": 0, "reported": 0, "recall": 0.0,
                               "precision": 0.0, "missed": ["(extraction incomplete)"], "unexpected": []}
    return res


def write_readme(res: dict, label: str, readme: Path | None = None) -> None:
    """Insert/replace one row of the results table between the EVAL markers in README.md."""
    readme = readme or ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    if README_START not in text:
        raise SystemExit("README.md has no <!-- EVAL:START --> marker")
    head, rest = text.split(README_START, 1)
    block, tail = rest.split(README_END, 1)
    rows = [ln for ln in block.strip().splitlines() if ln.startswith("| ") and not ln.startswith("| Extraction")
            and not set(ln.replace("|", "").strip()) <= set("-: ")]
    ev, fi = res["events"], res["findings"]
    row = (f"| {label} | {ev['precision']:.3f} | {ev['recall']:.3f} | {ev['tp']}/{ev['tp'] + ev['fn']} "
           f"| {ev['ungrounded']} | {fi['precision']:.3f} | {fi['recall']:.3f} | {fi['found']}/{fi['planted']} "
           f"| {date.today().isoformat()} |")
    rows = [r for r in rows if not r.startswith(f"| {label} |")] + [row]
    table = ("| Extraction | Events precision | Events recall | Events matched | Ungrounded quotes "
             "| Contradictions precision | Contradictions recall | Contradictions found | Measured |\n"
             "|---|---|---|---|---|---|---|---|---|\n" + "\n".join(rows))
    readme.write_text(head + README_START + "\n" + table + "\n" + README_END + tail, encoding="utf-8")


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=1))
