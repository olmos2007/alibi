"""Compare warm rule-engine runs on a built case: python -m scripts.benchmark_rule_routing case.rl"""
import argparse
import math
import statistics
from time import perf_counter

from alibi import graph, rules


def benchmark(path, repeats):
    db = graph.connect(path, read_only=True)
    try:
        timings = {"full": [], "sparse": []}
        expected = rules.run_rules(db, rules.RULES)
        print(f"{path}: {len(rules.active_rules(db))}/{len(rules.RULES)} active, {len(expected)} findings")
        for i in range(repeats + 1):
            for mode in (("full", "sparse") if i % 2 else ("sparse", "full")):
                start = perf_counter()
                result = rules.run_rules(db, rules.RULES if mode == "full" else None)
                elapsed = (perf_counter() - start) * 1000
                if result != expected:
                    raise ValueError(f"Findings differ for {mode} on {path}")
                if i:
                    timings[mode].append(elapsed)
        for mode, values in timings.items():
            p95 = sorted(values)[math.ceil(0.95 * repeats) - 1]
            print(f"{mode}: median {statistics.median(values):.2f} ms, p95 {p95:.2f} ms")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="+")
    parser.add_argument("--repeats", type=int, default=40)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    for case in args.cases:
        benchmark(case, args.repeats)
