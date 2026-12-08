"""Fresh source-first extraction on the previously declared four-document subset."""
from pathlib import Path
import argparse
import json
import shutil
import time

from alibi.anchored import AnchoredEngine
from alibi.evaluate import evaluate
from alibi.llm import LLM, LLMConfig
from alibi.pipeline import ROOT, build, load_gazetteer, seed_registry
from alibi.extract import Registry, save_raw_cache
from alibi.documents import read_document
from alibi.dual_engine import reconcile
from alibi.llm import LLMError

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
    llm = LLM(LLMConfig(model=args.model, api="ollama", num_ctx=8192, timeout_s=420))
    if not llm.is_local() or not llm.available():
        raise RuntimeError("Configured local Ollama model unavailable")
    started = time.perf_counter()
    cache = args.out / "cache"
    registry = Registry()
    gaz = load_gazetteer()
    seed_registry(registry, gaz)
    def save_windows(path, entries):
        folder = args.out / "windows"
        folder.mkdir(exist_ok=True)
        target = folder / (path.stem + ".json")
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(entries, indent=2), encoding="utf-8")
        temp.replace(target)
    engine = AnchoredEngine(llm, checkpoint=save_windows)
    failures, documents = {}, {}
    result = {"scope": "fresh anchored synthetic four-document subset",
              "model": args.model, "documents": sorted(p.name for p in cases.iterdir()),
              "failures": failures, "document_status": documents,
              "note": "Not a blind benchmark. Failed documents count as missing; findings are not scored on an incomplete corpus."}

    def checkpoint():
        result["elapsed_seconds"] = time.perf_counter() - started
        temp = args.out / "result.tmp"
        temp.write_text(json.dumps(result, indent=2), encoding="utf-8")
        temp.replace(args.out / "result.json")

    for path in sorted(cases.iterdir()):
        t0 = time.perf_counter()
        print("START", path.name, flush=True)
        text = read_document(path)
        try:
            bundle, meta = engine.extract(path, registry, gaz, text)
            norm = reconcile(bundle, path.stem, text, registry)
            save_raw_cache(cache, path.stem, bundle, text, meta)
            documents[path.name] = {"status": "partial" if bundle["span_rejections"] else "complete",
                                    "events": len(norm["events"]),
                                    "span_rejections": len(bundle["span_rejections"])}
        except (LLMError, TimeoutError) as exc:
            failures[path.name] = {"error_type": type(exc).__name__, "reason": str(exc)[:300]}
            documents[path.name] = {"status": "failed"}
        documents[path.name]["elapsed_seconds"] = time.perf_counter() - t0
        print(path.name, documents[path.name], flush=True)
        checkpoint()
    if not failures:
        result["report"] = build(cases, args.out / "case.rl", source="dual-cache", cache_dir=cache)
    result["metrics"] = evaluate(cache, cases, dual=True, subset=True)
    result["complete"] = not failures
    checkpoint()
    print(json.dumps(result, indent=2), flush=True)
    if failures:
        raise SystemExit(1)
if __name__ == "__main__":
    main()
