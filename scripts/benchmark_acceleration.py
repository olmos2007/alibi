"""Measure bounded parallel preview and warm/cold parser cache, with parity gates."""
import json
from pathlib import Path
import sys
import time
from statistics import median
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from alibi.acceleration import AccelerationContext,parallel_preview
from alibi.structured_ledger import HEADER,COLUMNS

def main(out):
    results={1:[],4:[]}
    reference=None
    for order in [(1,4),(4,1),(1,4)]:
        for workers in order:
            r=parallel_preview(ROOT/"case.rl",workers=workers)
            if workers==4 and r["mode"]!="parallel":
                raise RuntimeError("Parallel benchmark used fallback")
            if reference is None:
                reference=r["findings"]
            if reference!=r["findings"]:
                raise RuntimeError("Parallel finding parity failed")
            results[workers].append({k:r[k] for k in ("mode","rule_seconds","total_seconds")})
    text=HEADER+"\n"+COLUMNS+"\n"+"\n".join(
        f"2026-11-20T09:00:00+05:00|ZZ{i*2+100:010d}|ZZ{i*2+101:010d}|100.00|USD|BOOKED"
        for i in range(1000))+"\n"
    cold=[];warm=[]
    for _ in range(3):
        c=AccelerationContext()
        t=time.perf_counter();a=c.parse_ledger(text);cold.append(time.perf_counter()-t)
        t=time.perf_counter();b=c.parse_ledger(text);warm.append(time.perf_counter()-t)
        if a!=b or c.stats()["parse_hits"]!=1:
            raise RuntimeError("Parser cache parity failed")
    report={"scope":"Synthetic bundled preview and 1000-row raw parser; no claim of overall speedup",
            "preview":results,"preview_median_total_speedup":median(x["total_seconds"] for x in results[1])/median(x["total_seconds"] for x in results[4]),
            "parser_cache":{"cold_seconds":cold,"warm_seconds":warm,"median_speedup":median(cold)/median(warm)},
            "parity":True}
    Path(out).write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
if __name__=="__main__":
    main(sys.argv[1])
