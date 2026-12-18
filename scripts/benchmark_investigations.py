"""End-to-end benchmark on labeled cases, never on cached reference extractions.

Run without a manifest for an explicitly synthetic generated R4 suite. For a
separate independently labeled corpus use --manifest and document its origin.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import random
import tempfile
import time

from alibi.investigate import investigate

HEADER = "timestamp,from_account,to_account,amount,currency,status"
VARIANTS = ("closed", "open", "currency", "chronology", "funding")


def generate_cases(root: Path, seed: int, repetitions: int) -> list[dict]:
    """New fictional identities, amounts, dates and permutations; no bundled corpus."""
    rng = random.Random(seed)
    cases = []
    for i in range(repetitions):
        for variant in VARIANTS:
            case_id = f"{variant}-{i:02d}"
            folder = root / case_id
            folder.mkdir()
            a, b, c, d = [f"ZZ{rng.randrange(10**10, 10**11)}" for _ in range(4)]
            # All three generated transfers are supported by the previous hop only
            # in the positive case; negatives change exactly one necessary condition.
            base = rng.randint(1000, 100000)
            currency = rng.choice(["USD", "EUR", "UZS"])
            legs = [(10, a, b, base, currency),
                    (11, b, c, base*9//10, currency),
                    (12, c, a, base*8//10, currency)]
            day, sender, receiver, value, cur = legs[-1]
            if variant == "open":
                receiver = d
            elif variant == "currency":
                cur = "GBP" if currency != "GBP" else "USD"
            elif variant == "chronology":
                day = 9
            elif variant == "funding":
                value = base*2
            legs[-1] = (day, sender, receiver, value, cur)
            docs = ["payment_a", "payment_b", "payment_c"]
            for name, (day, src, dst, value, cur) in zip(docs, legs):
                row = f"2026-11-{day:02d}T09:00:00+05:00,{src},{dst},{value}.00,{cur},BOOKED"
                (folder / (name + ".csv")).write_text(HEADER + "\n" + row + "\n", encoding="utf-8")
            cases.append({"id": case_id, "directory": case_id,
                          "expected": [{"rule": "R4", "evidence_docs": docs}] if variant == "closed" else []})
    return cases


def signature(item: dict) -> tuple[str, tuple[str, ...]]:
    return str(item["rule"]), tuple(sorted(item["evidence_docs"]))


def validate_cases(cases: list, root: Path) -> list:
    if not isinstance(cases, list) or not cases:
        raise ValueError("Manifest must contain a nonempty cases list")
    ids = set()
    resolved = []
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Invalid benchmark case")
        case_id, folder, expected = case["id"], case["directory"], case["expected"]
        if not isinstance(case_id, str) or not case_id or case_id in ids:
            raise ValueError("Case IDs must be nonempty and unique")
        if not isinstance(folder, str) or Path(folder).is_absolute():
            raise ValueError("Case directory must be a relative path")
        location = (root / folder).resolve()
        if not location.is_relative_to(root.resolve()) or not location.is_dir():
            raise ValueError("Case directory missing or outside manifest directory")
        if not isinstance(expected, list):
            raise ValueError("Expected findings must be a list")
        for item in expected:
            if (not isinstance(item, dict) or item.get("rule") not in {f"R{i}" for i in range(1, 11)}
                or not isinstance(item.get("evidence_docs"), list) or not item["evidence_docs"]
                or any(not isinstance(d, str) or not d for d in item["evidence_docs"])):
                raise ValueError("Expected finding needs a valid rule and exact evidence document IDs")
        ids.add(case_id)
        resolved.append((case_id, location, Counter(signature(f) for f in expected)))
    return resolved


def score_cases(cases: list, root: Path, *, allow_model: bool = False) -> dict:
    """A failure is reported, never turned into a successful negative case."""
    resolved = validate_cases(cases, root)
    results = []
    tp = fp = fn = failures = 0
    with tempfile.TemporaryDirectory(prefix="contranexis-eval-") as tmp:
        work = Path(tmp)
        for index, (case_id, directory, expected) in enumerate(resolved):
            t = time.perf_counter()
            try:
                result = investigate(directory, work / f"{index}.rl",
                                     cache_dir=work / f"cache-{index}", require_structured=not allow_model,
                                     log=lambda *args: None)
                actual = Counter(signature(f) for f in result["findings"])
                actual_tp = sum((expected & actual).values())
                actual_fp = sum((actual - expected).values())
                actual_fn = sum((expected - actual).values())
                tp += actual_tp
                fp += actual_fp
                fn += actual_fn
                results.append({"id": case_id, "completed": True, "exact": actual == expected,
                                "tp": actual_tp, "fp": actual_fp, "fn": actual_fn,
                                "admitted_candidates": result["admitted_event_candidates"],
                                "quarantined": result["quarantined_count"],
                                "sources": sorted({d["source"] for d in result["documents"]}),
                                "seconds": time.perf_counter()-t})
            except (Exception, SystemExit) as exc:
                failures += 1
                # No model output or raw document text in this summary.
                results.append({"id": case_id, "completed": False, "exact": False,
                                "error_type": type(exc).__name__, "seconds": time.perf_counter()-t})
    # Do not report perfect precision/recall if failed cases were not measured.
    precision = tp / (tp + fp) if tp + fp and not failures else None
    recall = tp / (tp + fn) if tp + fn and not failures else None
    f1 = 2*tp/(2*tp+fp+fn) if (2*tp+fp+fn) and not failures else None
    return {"cases": len(resolved), "completed": len(resolved)-failures,
            "failed": failures, "exact_cases": sum(row["exact"] for row in results),
            "confusion_completed": {"tp": tp, "fp": fp, "fn": fn},
            "precision": precision, "recall": recall, "f1": f1, "results": results,
            "matching": "multiset of rule ID and exact source document IDs; not event-level extraction accuracy"}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, help="JSON with corpus description and cases")
    p.add_argument("--seed", type=int, default=20261218)
    p.add_argument("--repetitions", type=int, default=8, choices=range(1, 101))
    p.add_argument("--allow-model", action="store_true", help="permit configured model on unstructured input")
    p.add_argument("--out", type=Path, help="optional JSON result, otherwise stdout")
    args = p.parse_args(argv)
    if args.manifest:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        description = manifest.get("corpus_description")
        if not isinstance(description, str) or not description.strip():
            raise ValueError("Manifest needs a corpus_description (origin and labeling method)")
        result = score_cases(manifest["cases"], args.manifest.parent, allow_model=args.allow_model)
        result.update(corpus="user-supplied labels, not independently verified by the runner",
                      corpus_description=description)
    else:
        with tempfile.TemporaryDirectory(prefix="contranexis-corpus-") as tmp:
            root = Path(tmp)
            result = score_cases(generate_cases(root, args.seed, args.repetitions), root, allow_model=False)
        result.update(corpus="generated synthetic R4 cases; not real fraud or LLM evidence",
                      seed=args.seed, repetitions=args.repetitions)
    data = json.dumps(result, indent=2, ensure_ascii=True)
    if args.out:
        args.out.write_text(data + "\n", encoding="utf-8")
    else:
        print(data)
    return 0 if result["exact_cases"] == result["cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
