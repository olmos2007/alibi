"""Fresh local-model comparison on a declared synthetic demo subset (or full set).

No stored extractions are read; no reference data enters the live extraction
calls. The scorer uses the existing labels after extraction. A subset is a
smoke test, not an independent validation or full-corpus result.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import time

from alibi.dual_engine import DualEngine
from alibi.documents import SUFFIXES
from alibi.evaluate import evaluate
from alibi.llm import LLM, LLMConfig
from alibi.pipeline import ROOT, build


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--primary", default="qwen2.5:7b")
    p.add_argument("--secondary", default="llama3.1:8b")
    p.add_argument("--prefixes", nargs="+", default=["08", "09", "16", "18"])
    p.add_argument("--full", action="store_true")
    a = p.parse_args()
    # An existing output folder could silently reuse a previous single-LLM cache.
    a.out.mkdir(parents=True, exist_ok=False)
    cases = a.out / "cases"
    cases.mkdir()
    prefixes = set(a.prefixes)
    sources = [f for f in sorted((ROOT / "case_files").iterdir())
               if f.suffix.lower() in SUFFIXES and
               (a.full or f.stem.split("_", 1)[0] in prefixes)]
    if not sources or (not a.full and {f.stem.split("_", 1)[0] for f in sources} != prefixes):
        raise ValueError("Requested document prefixes not found")
    for f in sources:
        shutil.copyfile(f, cases / f.name)
    primary, secondary = LLM(LLMConfig(model=a.primary)), LLM(LLMConfig(model=a.secondary))
    if not primary.is_local() or not secondary.is_local():
        raise RuntimeError("Local endpoints only")
    if not primary.available() or not secondary.available():
        raise RuntimeError("Both configured models must be installed")
    result = {"scope": "fresh synthetic demo comparison" if a.full else "fresh synthetic demo subset smoke",
              "documents": [f.name for f in sources], "models": [a.primary, a.secondary],
              "results": {}}

    def record():
        (a.out / "comparison.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    record()
    for name, source, llm, dual in (("primary", "llm", primary, None),
                                    ("secondary", "llm", secondary, None),
                                    ("dual", "dual", None, DualEngine(primary, secondary))):
        start = time.perf_counter()
        folder = a.out / name
        folder.mkdir()
        cache = folder / "cache"
        try:
            report = build(cases, folder / "case.rl", source=source, cache_dir=cache,
                           llm=llm, dual_engine=dual)
            metrics = evaluate(cache, cases, dual=source == "dual", subset=not a.full)
            result["results"][name] = {"status": "complete", "elapsed_seconds": time.perf_counter() - start,
                                       "build": report, "metrics": metrics}
        except Exception as exc:
            result["results"][name] = {"status": "failed", "error_type": type(exc).__name__,
                                       "elapsed_seconds": time.perf_counter() - start}
            record()
            raise
        record()
    one, two = (result["results"][n]["metrics"] for n in ("primary", "dual"))
    result["experimental_gate"] = {
        "admitted_strict_f1_improved": two["events_admitted_strict"]["f1"] > one["events_admitted_strict"]["f1"],
        "found_more_or_equal": two["findings"]["found"] >= one["findings"]["found"],
        "found_at_least_one": two["findings"]["found"] > 0,
        "no_more_false_findings": two["findings"]["false_positives"] <= one["findings"]["false_positives"],
        "not_a_merge_gate": "A subset cannot establish readiness; full and independent validation still required."}
    record()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
