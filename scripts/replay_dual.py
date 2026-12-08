"""Replay two existing same-source model caches, not a live dual prompt benchmark."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from alibi.documents import SUFFIXES, read_document
from alibi.dual_engine import VERSION
from alibi.evaluate import evaluate
from alibi.extract import CACHE_META, save_raw_cache, text_sha256
from alibi.pipeline import ROOT


def make_bundles(first: Path, second: Path, output: Path, cases: Path):
    docs = sorted(p for p in cases.iterdir() if p.suffix.lower() in SUFFIXES)
    for path in docs:
        text = read_document(path)
        a, b = (json.loads((folder / (path.stem + ".json")).read_text(encoding="utf-8"))
                for folder in (first, second))
        metas = [x.get(CACHE_META, {}) for x in (a, b)]
        if any(m.get("source_sha256") != text_sha256(text) or not m.get("model")
               or not m.get("prompt_sha256") for m in metas):
            raise ValueError(f"{path.name}: unverified or incompatible source cache")
        if metas[0]["model"] == metas[1]["model"]:
            raise ValueError(f"{path.name}: model names must differ")
        meta = {"model": " + ".join(m["model"] for m in metas),
                "prompt_sha256": hashlib.sha256("".join(m["prompt_sha256"] for m in metas).encode()).hexdigest(),
                "engines": metas, "mode": "stored-output replay",
                "extracted_at": max(m.get("extracted_at", "") for m in metas)}
        save_raw_cache(output, path.stem, {"version": VERSION, "primary": a, "secondary": b}, text, meta)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=Path, required=True)
    parser.add_argument("--second", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    cases = ROOT / "case_files"
    with tempfile.TemporaryDirectory() as tmp:
        cache = Path(tmp)
        make_bundles(args.first, args.second, cache, cases)
        result = {"scope": "replay of stored model responses; not a new LLM run",
                  "primary": evaluate(args.first, cases),
                  "secondary": evaluate(args.second, cases),
                  "dual_replay": evaluate(cache, cases, dual=True)}
        body = json.dumps(result, ensure_ascii=False, indent=2)
        if args.out:
            args.out.write_text(body, encoding="utf-8")
        print(body)


if __name__ == "__main__":
    main()
