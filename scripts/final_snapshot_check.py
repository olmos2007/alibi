"""Final release verification: synthetic layered graph plus controlled money loop.
Run from the pinned product checkout; no runtime source modifications.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from alibi import graph, pipeline
from alibi.integrity import check
from alibi.report import evidence_report
from alibi.rules import run_rules, write_findings, load_findings
from alibi.structured_ledger import HEADER, COLUMNS

PIN = "6329e70287227b28c4adefeb597b80cbeee9dd30"
assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == PIN

def account(n):
    return f"ZZ{n:010d}"

def row(day, a, b, amount, currency="USD"):
    return f"2026-11-{day:02d}T09:00:00+05:00|{account(a)}|{account(b)}|{amount}.00|{currency}|BOOKED"

def generate(src, closed):
    # 8 layers of 6 accounts, fully connected between adjacent layers.
    # All DAG edges point forward; no cycle is possible in this component.
    entries = [row(10+layer, 100+layer*6+a, 100+(layer+1)*6+b, 100)
               for layer in range(7) for a in range(6) for b in range(6)]
    # One forward bridge links the layered graph and the isolated 3-hop control.
    entries.append(row(19, 147, 1, 50))
    entries += [row(20, 1, 2, 1000), row(21, 2, 3, 900),
                row(22, 3, 1 if closed else 4, 800)]
    head = HEADER + "\n" + COLUMNS + "\n"
    for i in range(0,len(entries),64):
        (src/f"layer_{i//64:02d}.txt").write_text(head+"\n".join(entries[i:i+64])+"\n",encoding="utf-8")
    return entries

def case(root, label, closed):
    src=root/label;src.mkdir()
    rows=generate(src,closed)
    path=root/(label+".rl")
    t=time.perf_counter()
    result=pipeline.build(src,path,source="structured_ledger",log=lambda *a:None)
    build_s=time.perf_counter()-t
    db=graph.connect(path)
    try:
        t=time.perf_counter()
        with graph.transaction(db):
            found=run_rules(db)
            write_findings(db,found)
        rules_s=time.perf_counter()-t
        t=time.perf_counter()
        verified=check(db)
        integrity_s=time.perf_counter()-t
        assert verified["ok"], verified
        assert verified["counts"]["events"]==len(rows)==256
        assert result["quarantined"]==0
        assert graph.q(db,"MATCH (:Account)-[p:PAID]->(:Account) RETURN count(p) AS n")[0]["n"]==len(rows)
        assert len(found)==int(closed),found
        if closed:
            assert found[0]["rule"]=="R4"
        stored=load_findings(db)
        ids=sorted(f["id"] for f in stored)
        assert len(ids)==int(closed)
    finally:
        db.close()
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    report=evidence_report(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest()==before
    assert report["integrity"]["ok"] and len(report["findings"])==int(closed)
    if closed:
        f=report["findings"][0]
        quotes={s["quote"] for e in f["evidence"] for s in e["sources"]}
        assert quotes==set(rows[-3:]),quotes
    return {"case":label,"events":len(rows),"findings":len(ids),"ids":ids,
            "build_seconds":round(build_s,3),"rules_seconds":round(rules_s,3),
            "integrity_seconds":round(integrity_s,3),"integrity_ok":True,"read_only_export":True}

def main():
    bundled=Path("case.rl")
    initial=hashlib.sha256(bundled.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        a=case(root,"closed_a",True)
        b=case(root,"closed_b",True)
        c=case(root,"open",False)
        assert a["ids"]==b["ids"],(a,b)
    assert hashlib.sha256(bundled.read_bytes()).hexdigest()==initial
    output={"status":"passed","commit":PIN,"platform":sys.platform,
            "workload":"layered connected DAG plus positive/negative three-hop control",
            "repeat_finding_ids_equal":True,"bundled_case_unchanged":True,"cases":[a,b,c]}
    dest=Path(sys.argv[1])
    dest.write_text(json.dumps(output,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(output,indent=2))

if __name__=="__main__":
    main()
