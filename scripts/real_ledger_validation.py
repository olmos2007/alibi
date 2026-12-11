"""R4 event-level agreement against an independent exact-cent oracle on public Stellar mainnet payments."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.request import Request, urlopen
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
URL = "https://horizon.stellar.org/payments"
PAGES = 200
PAGE_SIZE = 200

def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, default=str)+"\n", encoding="utf-8")

def collect(out):
    pages, cursor = [], None
    for i in range(PAGES):
        params = {"order": "desc", "limit": PAGE_SIZE, "include_failed": "false"}
        if cursor is not None:
            params["cursor"] = cursor
        url = URL+"?"+urlencode(params)
        for attempt in range(3):
            try:
                with urlopen(Request(url, headers={"Accept":"application/json","User-Agent":"CONTRANEXIS-research/1.0"}), timeout=20) as f:
                    raw = f.read(4_000_001)
                if len(raw)>4_000_000:
                    raise ValueError("Oversize response")
                data = json.loads(raw)
                records = data["_embedded"]["records"]
                break
            except OSError:
                if attempt==2:
                    raise
                time.sleep(2**attempt)
        if len(records)!=PAGE_SIZE:
            raise ValueError("Incomplete fixed-size snapshot")
        next_cursor = str(records[-1]["paging_token"])
        if not next_cursor.isdigit() or (cursor is not None and int(next_cursor)>=int(cursor)):
            raise ValueError("Invalid pagination")
        pages.append({"url":url,"sha256":hashlib.sha256(raw).hexdigest(),"body":raw.decode("utf-8")})
        if (i + 1) % 20 == 0 or i + 1 == PAGES:
            save(out/"snapshot.json",pages)
        cursor = next_cursor
    return pages

def prepare(pages):
    records = [r for p in pages for r in json.loads(p["body"])["_embedded"]["records"]]
    if len(records)!=PAGES*PAGE_SIZE or len({r["id"] for r in records})!=len(records):
        raise ValueError("Incomplete or repeated public operations")
    rejected, candidates = Counter(), []
    for r in records:
        if r.get("type")!="payment" or r.get("asset_type")!="native" or r.get("transaction_successful") is not True:
            rejected["not_successful_native_payment"]+=1
            continue
        a,b = r["from"],r["to"]
        if a==b or not all(re.fullmatch(r"G[A-Z2-7]{55}",x) for x in (a,b)):
            rejected["unsupported_or_self_account"]+=1
            continue
        amount = Decimal(r["amount"])
        if not amount.is_finite() or not Decimal("0.01")<=amount<=Decimal("999999999.99") or amount!=amount.quantize(Decimal("0.01")):
            rejected["outside_exact_cent_format"]+=1
            continue
        stamp = datetime.fromisoformat(r["created_at"].replace("Z","+00:00"))
        if stamp.utcoffset()!=timedelta(0) or stamp.microsecond or not 2000<=stamp.year<=2099:
            raise ValueError("Unexpected timestamp")
        cents = int(amount*100)
        candidates.append((str(r["id"]),a,b,stamp,cents))
    # Explicitly exclude ALL ambiguous signatures, not only later copies.
    def signature(r):
        return (r[1],r[2],r[4],r[3].astimezone(timezone(timedelta(hours=5))).date())
    counts = Counter(signature(r) for r in candidates)
    accepted = [r for r in candidates if counts[signature(r)]==1]
    rejected["ambiguous_same_day_signature"] = len(candidates)-len(accepted)
    aliases = {a:f"ZZ{i:010d}" for i,a in enumerate(sorted({x for r in accepted for x in r[1:3]}),1)}
    rows = [(i,aliases[a],aliases[b],stamp,cents) for i,a,b,stamp,cents in accepted]
    return rows, aliases, dict(rejected)

def oracle(rows):
    """Enumerate distinct-edge temporal closed walks, then take the union of participating edges.
    Integer cents, independent of Relate and the Cypher implementation.
    """
    outgoing, pair = defaultdict(list), defaultdict(list)
    for r in rows:
        outgoing[r[1]].append(r)
        pair[r[1],r[2]].append(r)
    window = timedelta(days=45)
    positives = set()
    explored = 0
    def visit(path, used):
        nonlocal explored
        first,last = path[0],path[-1]
        if len(path)>=3 and last[2]==first[1]:
            positives.update(used)
        if len(path)==6:
            return
        for nxt in outgoing[last[2]]:
            explored+=1
            if explored>2_000_000:
                raise RuntimeError("Oracle search budget exceeded; no partial metric")
            if nxt[0] in used or nxt[3]<last[3] or nxt[3]-first[3]>window:
                continue
            funded=sum(x[4] for x in pair[last[1],last[2]] if nxt[3]-window<=x[3]<=nxt[3])
            if nxt[4]*99>funded*100:
                continue
            visit(path+[nxt],used|{nxt[0]})
    for r in rows:
        visit([r],{r[0]})
    return positives, explored

def metrics(expected, actual, universe):
    if not expected<=universe or not actual<=universe:
        raise ValueError("Unknown operation in prediction")
    tp=len(expected&actual); fp=len(actual-expected); fn=len(expected-actual); tn=len(universe-(expected|actual))
    return {"tp":tp,"fp":fp,"fn":fn,"tn":tn,
            "precision":tp/(tp+fp) if tp+fp else None,
            "recall":tp/(tp+fn) if tp+fn else None,
            "f1":2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None,
            "accuracy":(tp+tn)/len(universe)}

def run(out, snapshot):
    from alibi import graph,pipeline
    from alibi.audit import code_commit
    from alibi.integrity import check
    from alibi.rules import run_rules,write_findings
    from alibi.structured_ledger import HEADER,COLUMNS
    state={"status":"running","source":URL,"commit":code_commit(),"scope":"R4 round-trip event participation on sampled public mainnet native XLM operations; not fraud classification","pages":PAGES}
    save(out/"result.json",state)
    try:
        pages=json.loads(snapshot.read_text(encoding="utf-8")) if snapshot else collect(out)
        for p in pages:
            if hashlib.sha256(p["body"].encode("utf-8")).hexdigest()!=p["sha256"]:
                raise ValueError("Snapshot hash mismatch")
        save(out/"snapshot.json",pages)
        rows,aliases,excluded=prepare(pages)
        state.update(raw_operations=PAGES*PAGE_SIZE,accepted=len(rows),accounts=len(aliases),excluded=excluded)
        save(out/"result.json",state)
        if len(rows)<50:
            raise ValueError(f"Insufficient compatible payments: {len(rows)}")
        state.update(                     first_at=min(r[3] for r in rows).isoformat(),last_at=max(r[3] for r in rows).isoformat(),
                     snapshot_sha256=hashlib.sha256((out/"snapshot.json").read_bytes()).hexdigest())
        save(out/"result.json",state)
        t=time.perf_counter()
        expected,explored=oracle(rows)
        state.update(oracle_seconds=time.perf_counter()-t,oracle_explored=explored,oracle_positive_events=len(expected))
        save(out/"result.json",state)
        with tempfile.TemporaryDirectory(prefix="real-ledger-") as tmp:
            root=Path(tmp);src=root/"input";src.mkdir();dest=root/"real.rl"
            quotes={}
            for i in range(0,len(rows),100):
                lines=[]
                for oid,a,b,stamp,cents in rows[i:i+100]:
                    line=f"{stamp.isoformat(timespec='seconds')}|{a}|{b}|{cents//100}.{cents%100:02d}|XLM|BOOKED"
                    if line in quotes:
                        raise ValueError("Duplicate adapted line")
                    quotes[line]=oid
                    lines.append(line)
                (src/f"payments_{i//100:04d}.txt").write_text(HEADER+"\n"+COLUMNS+"\n"+"\n".join(lines)+"\n",encoding="utf-8")
            t=time.perf_counter()
            built=pipeline.build(src,dest,source="structured_ledger",log=lambda *a:None)
            state["build_seconds"]=time.perf_counter()-t
            db=graph.connect(dest)
            try:
                t=time.perf_counter()
                with graph.transaction(db):
                    found=run_rules(db)
                    write_findings(db,found)
                state["rules_seconds"]=time.perf_counter()-t
                integrity=check(db)
                state.update(integrity=integrity["ok"],stored_events=integrity["counts"]["events"],quarantined=built["quarantined"])
                sources=graph.q(db,"MATCH (e:Event {kind:'PAYMENT'})-[s:SOURCED_FROM]->(:Document) RETURN e.id AS id,s.quote AS quote")
                mapping={r["id"]:quotes[r["quote"]] for r in sources}
                if not integrity["ok"] or built["quarantined"] or len(mapping)!=len(rows) or len(set(mapping.values()))!=len(rows) or state["stored_events"]!=len(rows):
                    raise ValueError("Input preservation/integrity gate failed")
                actual={mapping[e] for f in found if f["rule"]=="R4" and f["facts"].get("check")=="round trip" for e in f["evidence"]}
                state["metrics"]=metrics(expected,actual,{r[0] for r in rows})
                state["findings_by_rule"]=dict(Counter(f["rule"] for f in found))
                # No account-level accusation is published in the summary.
                state["status"]="passed" if expected==actual else "mismatch"
                save(out/"result.json",state)
                if expected!=actual:
                    raise RuntimeError("R4 differs from independent oracle")
            finally:
                db.close()
    except Exception as exc:
        if state["status"]!="mismatch":
            state["status"]="failed"
        state["error"]=str(exc)
        save(out/"result.json",state)
        raise
    finally:
        print(json.dumps(state,indent=2,default=str))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--snapshot",type=Path)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    run(args.out,args.snapshot)
