"""R4 event-level agreement against an independent exact oracle on public Stellar mainnet XLM transfers.

Amounts are whole stroops (1 XLM = 10,000,000 stroops), so every native XLM payment and account creation
is carried exactly; nothing is rounded. Operations that are not native XLM transfers are counted by reason."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import subprocess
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
    # "\n" on every platform: on Windows the snapshot file would otherwise get other bytes, so another SHA-256
    path.write_text(json.dumps(value, indent=2, sort_keys=True, default=str)+"\n", encoding="utf-8", newline="\n")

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

STROOPS_PER_XLM = 10_000_000          # Stellar's own smallest unit: every XLM amount is a whole number of stroops
MAX_STROOPS = 10**15 - 1              # the ledger format's limit, so amounts stay exact numbers in the graph


def transfer(r):
    """(from, to, amount text) of a native XLM transfer in a Horizon /payments record, or the reason it is
    not one. A payment of XLM and the creation of an account (the funder sends the starting balance) move
    XLM from one account to another. A path payment converts between assets inside one operation, an
    issued asset is not XLM, and an account merge does not state its amount in the operation record."""
    if r.get("transaction_successful") is not True:
        return "unsuccessful_transaction"
    kind = r.get("type")
    if kind=="payment":
        if r.get("asset_type")!="native":
            return "issued_asset_payment"
        return r["from"],r["to"],r["amount"]
    if kind=="create_account":
        return r["funder"],r["account"],r["starting_balance"]
    if kind in ("path_payment_strict_send","path_payment_strict_receive"):
        return "path_payment_converts_assets"
    if kind=="account_merge":
        return "account_merge_amount_not_in_record"
    return "other_operation_type"


def stroops(text):
    """Exact stroops of an XLM amount ('12.3456789' -> 123456789), or None if it is not a whole number of
    stroops or is out of range. Nothing is rounded."""
    amount = Decimal(text)
    if not amount.is_finite():
        return None
    units = amount*STROOPS_PER_XLM
    if units!=units.to_integral_value() or not 1<=units<=MAX_STROOPS:
        return None
    return int(units)


def prepare(pages):
    records = [r for p in pages for r in json.loads(p["body"])["_embedded"]["records"]]
    if len(records)!=PAGES*PAGE_SIZE or len({r["id"] for r in records})!=len(records):
        raise ValueError("Incomplete or repeated public operations")
    rejected, candidates, transfers = Counter(), [], 0
    for r in records:
        moved = transfer(r)
        if isinstance(moved, str):
            rejected[moved]+=1
            continue
        transfers+=1
        a,b,text = moved
        if a==b or not all(re.fullmatch(r"G[A-Z2-7]{55}",x) for x in (a,b)):
            rejected["unsupported_or_self_account"]+=1
            continue
        units = stroops(text)
        if units is None:
            rejected["amount_not_whole_stroops_or_out_of_range"]+=1
            continue
        stamp = datetime.fromisoformat(r["created_at"].replace("Z","+00:00"))
        if stamp.utcoffset()!=timedelta(0) or stamp.microsecond or not 2000<=stamp.year<=2099:
            raise ValueError("Unexpected timestamp")
        candidates.append((str(r["id"]),a,b,stamp,units))
    # Explicitly exclude ALL ambiguous signatures, not only later copies.
    def signature(r):
        return (r[1],r[2],r[4],r[3].astimezone(timezone(timedelta(hours=5))).date())
    counts = Counter(signature(r) for r in candidates)
    accepted = [r for r in candidates if counts[signature(r)]==1]
    rejected["ambiguous_same_day_signature"] = len(candidates)-len(accepted)
    aliases = {a:f"ZZ{i:010d}" for i,a in enumerate(sorted({x for r in accepted for x in r[1:3]}),1)}
    rows = [(i,aliases[a],aliases[b],stamp,units) for i,a,b,stamp,units in accepted]
    return rows, aliases, dict(rejected), transfers

ORACLE_BUDGET = 20_000_000   # candidate hops the search may look at; past it the run stops, no partial metric


def cycle_components(rows):
    """The strongly connected component of every account (Tarjan, without recursion). A closed walk
    never leaves its component, so an operation between two components cannot be part of a round trip."""
    succ = defaultdict(set)
    for r in rows:
        succ[r[1]].add(r[2])
    index, low, comp, stack, on = {}, {}, {}, [], set()
    for root in sorted({x for r in rows for x in r[1:3]}):
        if root in index:
            continue
        index[root] = low[root] = len(index)
        stack.append(root); on.add(root)
        work = [(root, iter(sorted(succ[root])))]
        while work:
            v, it = work[-1]
            for w in it:
                if w not in index:
                    index[w] = low[w] = len(index)
                    stack.append(w); on.add(w)
                    work.append((w, iter(sorted(succ[w]))))
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    while True:
                        w = stack.pop(); on.discard(w); comp[w] = v
                        if w == v:
                            break
    return comp


def oracle(rows, budget=ORACLE_BUDGET):
    """Enumerate distinct-edge temporal closed walks, then take the union of participating edges.
    Integer amounts (stroops), independent of Relate and the Cypher implementation. Only operations
    inside one strongly connected component are searched; no closed walk leaves its component, so the
    result is the one a search of every operation gives.
    """
    comp = cycle_components(rows)
    inside = [r for r in rows if comp[r[1]]==comp[r[2]]]
    outgoing, pair = defaultdict(list), defaultdict(list)
    for r in inside:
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
            if explored>budget:
                raise RuntimeError("Oracle search budget exceeded; no partial metric")
            if nxt[0] in used or nxt[3]<last[3] or nxt[3]-first[3]>window:
                continue
            funded=sum(x[4] for x in pair[last[1],last[2]] if nxt[3]-window<=x[3]<=nxt[3])
            if nxt[4]*99>funded*100:
                continue
            visit(path+[nxt],used|{nxt[0]})
    for r in inside:
        visit([r],{r[0]})
    return positives, explored

WALK_CAP = 300_000_000   # paths R4 may have to walk; Relate walked about 2 million a second in our test


def walks(rows, hops=6):
    """How many walks of 1..hops payments start anywhere in the graph: an upper bound on the paths a
    variable-length match such as R4's [:PAID*3..6] goes through before it can test whether one closes."""
    out = defaultdict(list)
    for r in rows:
        out[r[1]].append(r[2])
    ways = {v: 1 for r in rows for v in r[1:3]}
    total = 0
    for _ in range(hops):
        ways = {v: sum(ways[u] for u in out[v]) for v in ways}
        total += sum(ways.values())
    return total


def comparison_plan(rows, cap=WALK_CAP):
    """The transfers R4 and the oracle are compared on, the sizes of the cycle components left out, and
    the walks R4 has to go through. A round trip stays inside one cycle component, so leaving out a whole
    component changes nothing that is found in the others. Components are left out, largest first, only
    while R4 would have more than `cap` walks to go through; every transfer left out is reported."""
    comp = cycle_components(rows)
    members = defaultdict(set)
    for r in rows:
        if comp[r[1]]==comp[r[2]]:
            members[comp[r[1]]].add(r[0])
    keep, dropped, count = rows, [], walks(rows)
    for c in sorted(members, key=lambda c: (-len(members[c]), c)):
        if count<=cap:
            break
        keep = [r for r in keep if r[0] not in members[c]]
        dropped.append(len(members[c]))
        count = walks(keep)
    if count>cap:
        raise RuntimeError(f"R4 would go through about {count} walks even without cycle components; not compared")
    return keep, dropped, count


def build_case(rows, root, name):
    """Write the transfers as ALIBI-LEDGER/1 files and build a case from them through the shared pipeline.
    Returns the case path, the build result, and the operation id of every source line."""
    from alibi import pipeline
    from alibi.structured_ledger import HEADER,COLUMNS
    src=root/f"{name}-input";src.mkdir();dest=root/f"{name}.rl"
    quotes={}
    for i in range(0,len(rows),100):
        lines=[]
        for oid,a,b,stamp,units in rows[i:i+100]:
            # whole stroops, written with the format's two decimals: exact, nothing rounded
            line=f"{stamp.isoformat(timespec='seconds')}|{a}|{b}|{units}.00|STROOP|BOOKED"
            if line in quotes:
                raise ValueError("Duplicate adapted line")
            quotes[line]=oid
            lines.append(line)
        (src/f"payments_{i//100:04d}.txt").write_text(HEADER+"\n"+COLUMNS+"\n"+"\n".join(lines)+"\n",encoding="utf-8")
    built=pipeline.build(src,dest,source="structured_ledger",log=lambda *a:None)
    return dest,built,quotes


def stored(db, rows, built, quotes):
    """Event id -> operation id of every stored payment. Refuses a build that lost, changed or held back a row."""
    from alibi import graph
    sources=graph.q(db,"MATCH (e:Event {kind:'PAYMENT'})-[s:SOURCED_FROM]->(:Document) RETURN e.id AS id,s.quote AS quote")
    mapping={r["id"]:quotes[r["quote"]] for r in sources}
    if built["quarantined"] or len(mapping)!=len(rows) or len(set(mapping.values()))!=len(rows):
        raise ValueError("Input preservation gate failed")
    return mapping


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
    from alibi import graph
    from alibi.audit import code_commit
    from alibi.integrity import check
    from alibi.rules import run_rules,write_findings
    state={"status":"running","phase":"snapshot","source":URL,"commit":code_commit(),
           "scope":"R4 round-trip event participation on sampled public mainnet native XLM transfers; not fraud classification",
           "pages":PAGES}
    def phase(name):
        state["phase"]=name
        save(out/"result.json",state)
        return time.perf_counter()
    save(out/"result.json",state)
    try:
        pages=json.loads(snapshot.read_text(encoding="utf-8")) if snapshot else collect(out)
        for p in pages:
            if hashlib.sha256(p["body"].encode("utf-8")).hexdigest()!=p["sha256"]:
                raise ValueError("Snapshot hash mismatch")
        save(out/"snapshot.json",pages)
        phase("prepare")
        rows,aliases,excluded,transfers=prepare(pages)
        state.update(raw_operations=PAGES*PAGE_SIZE,xlm_transfers=transfers,accepted=len(rows),accounts=len(aliases),
                     accepted_share_of_operations=round(len(rows)/(PAGES*PAGE_SIZE),4),
                     accepted_share_of_xlm_transfers=round(len(rows)/transfers,4) if transfers else None,
                     excluded=excluded)
        save(out/"result.json",state)
        if len(rows)<50:
            raise ValueError(f"Insufficient compatible payments: {len(rows)}")
        comp=cycle_components(rows)
        state.update(first_at=min(r[3] for r in rows).isoformat(),last_at=max(r[3] for r in rows).isoformat(),
                     snapshot_sha256=hashlib.sha256((out/"snapshot.json").read_bytes()).hexdigest(),
                     accepted_inside_a_cycle_component=sum(comp[r[1]]==comp[r[2]] for r in rows))
        with tempfile.TemporaryDirectory(prefix="real-ledger-") as tmp:
            root=Path(tmp)
            t=phase("build")
            dest,built,quotes=build_case(rows,root,"real")
            state["build_seconds"]=time.perf_counter()-t
            db=graph.connect(dest)
            try:
                mapping=stored(db,rows,built,quotes)
                state.update(stored_events=len(mapping),quarantined=built["quarantined"])
                phase("plan")
                compared,dropped,walked=comparison_plan(rows)
                state.update(compared=len(compared),not_compared=len(rows)-len(compared),
                             left_out_cycle_components=dropped,r4_walks=walked)
                t=phase("oracle")
                expected,explored=oracle(compared)
                state.update(oracle_seconds=time.perf_counter()-t,oracle_explored=explored,oracle_positive_events=len(expected))
                rules_db,rules_map=db,mapping
                if len(compared)<len(rows):
                    # The whole case is checked as stored; R4 runs on a case of the compared transfers only.
                    t=phase("integrity_full_case")
                    whole=check(db)
                    state.update(integrity_full_case=whole["ok"],integrity_full_case_seconds=time.perf_counter()-t)
                    if not whole["ok"] or whole["counts"]["events"]!=len(rows):
                        raise ValueError("Input preservation/integrity gate failed")
                    t=phase("build_compared")
                    cdest,cbuilt,cquotes=build_case(compared,root,"compared")
                    rules_db=graph.connect(cdest)
                    rules_map=stored(rules_db,compared,cbuilt,cquotes)
                    state["build_compared_seconds"]=time.perf_counter()-t
                try:
                    t=phase("rules")
                    with graph.transaction(rules_db):
                        found=run_rules(rules_db)
                        write_findings(rules_db,found)
                    state["rules_seconds"]=time.perf_counter()-t
                    t=phase("integrity")
                    integrity=check(rules_db)
                    state.update(integrity=integrity["ok"],integrity_seconds=time.perf_counter()-t)
                    if not integrity["ok"] or integrity["counts"]["events"]!=len(compared):
                        raise ValueError("Input preservation/integrity gate failed")
                finally:
                    if rules_db is not db:
                        rules_db.close()
                actual={rules_map[e] for f in found if f["rule"]=="R4" and f["facts"].get("check")=="round trip" for e in f["evidence"]}
                state["metrics"]=metrics(expected,actual,{r[0] for r in compared})
                state["findings_by_rule"]=dict(Counter(f["rule"] for f in found))
                # No account-level accusation is published in the summary.
                state["status"]="passed" if expected==actual else "mismatch"
                state["phase"]="complete"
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


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--snapshot",type=Path)
    parser.add_argument("--timeout",type=int,default=1800,
                        help="seconds for the whole replay; on timeout the result keeps the phase it reached")
    parser.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    if args.worker:
        run(args.out,args.snapshot)
        return 0
    # The replay runs in a child process, so a graph too dense to search in time ends as a recorded
    # timeout with its phase, not as a run that never returns.
    cmd=[sys.executable,str(Path(__file__).resolve()),"--worker","--out",str(args.out)]
    if args.snapshot:
        cmd+=["--snapshot",str(args.snapshot)]
    t=time.perf_counter()
    try:
        code=subprocess.run(cmd,timeout=args.timeout).returncode
    except subprocess.TimeoutExpired:
        code=124
    path=args.out/"result.json"
    state=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"status":"failed","error":"no result written"}
    state.update(wall_seconds=round(time.perf_counter()-t,3),timeout_seconds=args.timeout)
    if code==124:
        state["status"]="timeout"
        state["error"]=f"stopped after {args.timeout} s in phase {state.get('phase')}"
    elif code and state.get("status") in ("running","passed"):
        state["status"]="failed"
    save(path,state)
    print(json.dumps(state,indent=2,default=str))
    return code


if __name__=="__main__":
    raise SystemExit(main())
