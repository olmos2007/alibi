"""Controlled same-input batch-size comparison. No accuracy or end-to-end claim."""
import json
from pathlib import Path
from statistics import median
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from alibi.hybrid_search import native_indexes,rank_candidates

def run(n):
    rows=[{"id":str(i),"text":("invoice payment alpha" if i==0 else "flight airport record "+str(i)),"sources":[]} for i in range(n)]
    results={1:[],128:[]}
    expected=None
    for order in [(1,128),(128,1),(1,128)]:
        for size in order:
            t=time.perf_counter()
            lex,sem,status=native_indexes("invoice alpha",rows,batch_size=size)
            hits=rank_candidates("invoice alpha",rows,[],lex,sem)
            elapsed=time.perf_counter()-t
            if status!={"fulltext":"native","vector":"native"} or [x["id"] for x in hits]!=["0"]:
                raise RuntimeError("Native search or relevance gate failed")
            if expected is None:
                expected=hits
            if hits!=expected:
                raise RuntimeError("Batched ranking differs")
            results[size].append(elapsed)
    old,new=median(results[1]),median(results[128])
    return {"events":n,"batch1_seconds":results[1],"batch128_seconds":results[128],"median_batch1":old,"median_batch128":new,"speedup":old/new,"ranking_equal":True}

if __name__=="__main__":
    output={"scope":"synthetic index construction and ranking; batch 1 vs 128, same native queries, 3 repetitions per configuration","runs":[run(n) for n in (100,500,2000)]}
    Path(sys.argv[1]).write_text(json.dumps(output,indent=2),encoding="utf-8")
    print(json.dumps(output,indent=2))
