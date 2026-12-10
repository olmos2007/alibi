# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Bounded end-to-end synthetic sparse-ledger benchmark; JSON status survives timeout.
Run from repo root: python scripts/benchmark_ledger.py --events 1000 --timeout 180 --out report.json
No model, cache, real records or prebuilt case. Child process records each completed phase.
"""
from __future__ import annotations
import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from importlib.metadata import version
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def save(path,data):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    os.replace(temp,path)

def generate(directory,n):
    from alibi.structured_ledger import HEADER,COLUMNS
    head=HEADER+"\n"+COLUMNS+"\n"
    a,b,c=("ZZ0000000001","ZZ0000000002","ZZ0000000003")
    rows=[f"2026-11-20T09:00:00+05:00|{a}|{b}|1000.00|USD|BOOKED",
          f"2026-11-21T09:00:00+05:00|{b}|{c}|900.00|USD|BOOKED",
          f"2026-11-22T09:00:00+05:00|{c}|{a}|800.00|USD|BOOKED"]
    # Disjoint one-hop records: one planted cycle, no dense or repeated paths.
    for i in range(n-3):
        rows.append(f"2026-11-20T09:00:00+05:00|ZZ{100+2*i:010d}|ZZ{101+2*i:010d}|123.45|USD|BOOKED")
    for i in range(0,n,100):
        (directory/f"ledger_{i//100:05d}.txt").write_text(head+"\n".join(rows[i:i+100])+"\n",encoding="utf-8")

def worker(n,out):
    from alibi import graph,pipeline
    from alibi.rules import run_rules,write_findings
    from alibi.integrity import check, _paid_edges_without_payments
    from alibi.audit import code_commit
    state={"requested_events":n,"workload":"sparse isolated transfers plus one three-hop cycle",
           "status":"running","phase":"generate","seconds":{},"python":platform.python_version(),
           "platform":platform.platform(),"cpu_count":os.cpu_count(),"relate":version("relate-db"),"commit":code_commit()}
    def phase(name):
        state["phase"]=name
        save(out,state)
        return time.perf_counter()
    def done(name,t):
        state["seconds"][name]=round(time.perf_counter()-t,3)
        save(out,state)
    def observe(group):
        def record(name, elapsed):
            state.setdefault(group, {})[name] = round(elapsed, 6)
            save(out,state)
        return record
    try:
        with tempfile.TemporaryDirectory(prefix="alibi-load-") as tdir:
            root=Path(tdir); src=root/"input";src.mkdir(); dest=root/"load.rl"
            t=phase("generate");generate(src,n);done("generate",t)
            t=phase("build");res=pipeline.build(src,dest,source="structured_ledger",log=lambda *a:None,observe=observe("build_sections"));done("build",t)
            db=graph.connect(dest)
            try:
                t=phase("rules")
                with graph.transaction(db):
                    found=run_rules(db);write_findings(db,found)
                done("rules",t)
                t=phase("integrity");integrity=check(db,observe=observe("integrity_sections"));done("integrity",t)
                state["counts"]=integrity["counts"];state["quarantined"]=res["quarantined"]
                state["finding_rules"]=[f["rule"] for f in found]
                if not integrity["ok"] or integrity["counts"]["events"]!=n or res["quarantined"] or state["finding_rules"]!=["R4"]:
                    raise RuntimeError("Benchmark correctness gate failed")
                # Isolate the old and new PAID check on the exact same graph.
                # Limit the legacy comparison to 1k so it cannot dominate the scale trials.
                if n == 1000:
                    from collections import Counter
                    t=phase("legacy_paid_comparison")
                    old=[str(r["e"]) for r in graph.q(db,
                        "MATCH (:Account)-[p:PAID]->(:Account) WHERE NOT EXISTS { MATCH "
                        "(e:Event {kind: 'PAYMENT'}) WHERE e.id = p.event_id } RETURN p.event_id AS e")]
                    done("legacy_paid_comparison",t)
                    t=phase("indexed_paid_comparison");new=_paid_edges_without_payments(db);done("indexed_paid_comparison",t)
                    state["paid_comparison_equal"]=Counter(old)==Counter(new)
                    if not state["paid_comparison_equal"]: raise RuntimeError("PAID verification mismatch")
            finally:
                db.close()
            state["case_bytes"]=dest.stat().st_size
            try:
                import resource
                state["peak_rss_bytes"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if sys.platform=="darwin" else 1024)
            except ImportError:
                state["peak_rss_bytes"]=None
            state["status"]="passed";state["phase"]="complete";save(out,state)
    except BaseException as e:
        state["status"]="failed";state["error"]=str(e);save(out,state)
        raise

def main():
    p=argparse.ArgumentParser();p.add_argument("--events",type=int,required=True);p.add_argument("--timeout",type=int,default=180)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--worker",action="store_true");a=p.parse_args()
    if not 3<=a.events<=100000 or not 1<=a.timeout<=1800: p.error("events 3–100000, timeout 1–1800")
    out=a.out.resolve();out.parent.mkdir(parents=True,exist_ok=True)
    if a.worker:
        worker(a.events,out);return 0
    save(out,{"requested_events":a.events,"status":"running","phase":"startup"})
    t=time.perf_counter()
    try:
        r=subprocess.run([sys.executable,__file__,"--worker","--events",str(a.events),"--out",str(out)],timeout=a.timeout)
        code=r.returncode
    except subprocess.TimeoutExpired:
        code=124
    state=json.loads(out.read_text(encoding="utf-8"))
    state["wall_seconds"]=round(time.perf_counter()-t,3);state["timeout_seconds"]=a.timeout
    if code==124: state["status"]="timeout"
    elif code or state.get("status")!="passed": state["status"]="failed";code=code or 1
    save(out,state);print(json.dumps(state,indent=2))
    return code
if __name__=="__main__": raise SystemExit(main())
