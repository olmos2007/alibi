"""Fresh source-first extraction on the previously declared four-document subset."""
from pathlib import Path
import argparse
import json
import shutil
import time

from alibi.anchored import AnchoredEngine
from alibi.evaluate import evaluate
from alibi.llm import LLM, LLMConfig
from alibi.pipeline import ROOT, build

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--model", default="qwen2.5:7b")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    cases = args.out / "cases"
    cases.mkdir()
    for path in sorted((ROOT / "case_files").glob("*.txt")):
        if path.name.split("_", 1)[0] in {"08", "09", "16", "18"}:
            shutil.copyfile(path, cases / path.name)
    if len(list(cases.iterdir())) != 4:
        raise RuntimeError("Expected exactly four documents")
    # A fresh cache and one constrained call per document. No prior model output.
    llm = LLM(LLMConfig(model=args.model, api="ollama", num_ctx=8192, timeout_s=900))
    if not llm.is_local() or not llm.available():
        raise RuntimeError("Configured local Ollama model unavailable")
    started = time.perf_counter()
    cache = args.out / "cache"
    report = build(cases, args.out / "case.rl", source="dual", cache_dir=cache,
                   dual_engine=AnchoredEngine(llm), log=lambda s: print(s, flush=True))
    metrics = evaluate(cache, cases, dual=True, subset=True)
    result = {"scope": "fresh anchored synthetic four-document subset",
              "model": args.model, "documents": sorted(p.name for p in cases.iterdir()),
              "elapsed_seconds": time.perf_counter() - started, "report": report, "metrics": metrics,
              "note": "Not a blind benchmark; compare to historical same-subset results with model and configuration disclosed."}
    (args.out / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2), flush=True)
if __name__ == "__main__":
    main()
