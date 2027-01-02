# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Full versus reactive `add` on a synthetic sparse ledger: the same findings, and the time each takes.

Run from repo root: python scripts/benchmark_reactive.py --events 10000 --out reports/reactive_10000.json

A case of --events booked transfers is built from the synthetic ledger of scripts/benchmark_ledger.py
(one planted round trip, the rest disjoint transfers). One new 100-row ledger is then added to two
copies of that case: once with the full re-run, once with --reactive. The new ledger closes a second
round trip through two accounts already in the case, so R4 has something new to find. The script
fails unless both copies end with identical findings and both report the new round trip as new.
No model, cache, real records or prebuilt case.
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
import tempfile
import time
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def new_ledger(path: Path, rows: int = 100) -> None:
    """A second round trip through the case's first disjoint transfer (ZZ…100 -> ZZ…101, 123.45 USD on
    20 Nov): 101 -> a new account -> 100, each hop funded by the one before; then disjoint transfers."""
    from alibi.structured_ledger import COLUMNS, HEADER
    lines = ["2026-11-21T10:00:00+05:00|ZZ0000000101|ZZ9000000001|120.00|USD|BOOKED",
             "2026-11-22T10:00:00+05:00|ZZ9000000001|ZZ0000000100|115.00|USD|BOOKED"]
    lines += [f"2026-11-23T09:00:00+05:00|ZZ{9100000000 + 2 * i:010d}|ZZ{9100000001 + 2 * i:010d}|77.00|USD|BOOKED"
              for i in range(rows - len(lines))]
    path.write_text(HEADER + "\n" + COLUMNS + "\n" + "\n".join(lines) + "\n", encoding="utf-8")


def findings_view(case: Path) -> dict:
    from alibi import graph
    from alibi.rules import load_findings
    db = graph.connect(case, read_only=True)
    try:
        rows = load_findings(db)
    finally:
        db.close()
    return {f["id"]: {"rule": f["rule"], "title": f["title"], "severity": f["severity"], "facts": f["facts"],
                      "explanation": f["explanation"], "evidence": sorted(f["evidence"]),
                      "subjects": sorted(f["subjects"]),
                      "corroborated_by": sorted((c["id"], c["score"], c["independent"]) for c in f["corroborated_by"])}
            for f in rows}


def run(events: int, work: Path) -> dict:
    from alibi import graph
    from alibi.pipeline import build, ingest_new
    from alibi.rules import run_rules, write_findings
    from benchmark_ledger import generate
    quiet = lambda *a: None
    src = work / "ledgers"
    src.mkdir()
    generate(src, events)
    base = work / "base.rl"
    t = time.perf_counter()
    build(src, base, source="structured_ledger", log=quiet)
    db = graph.connect(base)
    try:
        write_findings(db, run_rules(db))
    finally:
        db.close()
    build_s = time.perf_counter() - t
    extra = work / "ledger_new.txt"
    new_ledger(extra)
    out = {"events_in_case": events, "events_added": 100, "build_and_first_rule_run_seconds": round(build_s, 2)}
    reports = {}
    for mode in ("full", "reactive"):
        case = work / f"{mode}.rl"
        shutil.copy(base, case)
        t = time.perf_counter()
        reports[mode] = ingest_new(case, [extra], source="llm", cache_dir=work / f"cache_{mode}", log=quiet,
                                   reactive=mode == "reactive")
        out[f"{mode}_add_seconds"] = round(time.perf_counter() - t, 3)
    views = {mode: findings_view(work / f"{mode}.rl") for mode in reports}
    new = {mode: sorted(f["id"] for f in reports[mode]["new_findings"]) for mode in reports}
    info = reports["reactive"]["rule_check"]
    out.update({
        "reactive": {k: info.get(k) for k in ("mode", "reason", "rules_run", "rules_reused", "r4_touched_accounts",
                                               "r4_searched_accounts", "rule_seconds", "enrich_seconds", "enrich")},
        "full_rule_seconds": reports["full"]["rule_check"]["rule_seconds"],
        "full_enrich_seconds": reports["full"]["rule_check"]["enrich_seconds"],
        "findings": len(views["full"]),
        "new_findings": [views["full"][i]["title"] for i in new["full"]],
        "identical_findings": views["full"] == views["reactive"],
        "identical_new_findings": new["full"] == new["reactive"],
        "speedup": round(out["full_add_seconds"] / out["reactive_add_seconds"], 2),
    })
    out["passed"] = bool(out["identical_findings"] and out["identical_new_findings"] and info.get("mode") == "reactive"
                         and any("zz9000000001" in t.lower() for t in out["new_findings"]))
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--events", type=int, default=10000)
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    if not 100 <= a.events <= 100000:
        p.error("events 100-100000")
    with tempfile.TemporaryDirectory() as td:
        result = run(a.events, Path(td))
    result.update({"python": platform.python_version(), "relate_db": version("relate-db"), "platform": platform.platform()})
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
