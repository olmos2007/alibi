"""Read-only bridge from the bundled synthetic case to a typed WASM fixture.

Exports the graph and exact existing rule queries, not a second rule implementation.
Never accepts an arbitrary case path: the public demo may contain only bundled data.
"""
from collections import defaultdict
from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path
import re
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from alibi import graph
from alibi.integrity import check
from alibi.rules import RULES, CORROBORATE, INADMISSIBLE_EVENTS, INADMISSIBLE_RELATIONS, rules_sha256
from alibi.schema import ENTITY_LABELS, RELATION_TYPES

LABELS=set(ENTITY_LABELS)|{"Document","Event","Finding"}
RELATIONS=set(RELATION_TYPES)|set("INVOLVES AT ON_DEVICE TOUCHES CONCERNS FROM_ACCOUNT TO_ACCOUNT CLAIMED_BY DENIES SOURCED_FROM DERIVED_FROM PAID MENTIONED_IN EVIDENCE IMPLICATES".split())
R10_READ="""MATCH (a:Finding)-[c:CORROBORATES]->(b:Finding)
RETURN a.id AS a,b.id AS b,c.shared_events AS shared_events,c.entities AS entities,
c.documents AS documents,c.near_in_time AS near,c.independent AS independent,c.score AS score
ORDER BY a,b"""

def scalar(v):
    if isinstance(v,bool) or isinstance(v,str):
        return v
    if isinstance(v,int) and abs(v)<=9007199254740991:
        return v
    if isinstance(v,float) and math.isfinite(v):
        return v
    if isinstance(v,(list,tuple)):
        return [scalar(x) for x in v]
    raise ValueError(f"Unsupported portable property type: {type(v).__name__}")

def split_props(props):
    plain, dates, stamps={}, {}, {}
    for k,v in props.items():
        if v is None:
            continue
        if isinstance(v,datetime):
            if v.utcoffset() is None:
                raise ValueError("Naive datetime in fixture")
            stamps[k]=v.isoformat()
        elif isinstance(v,date):
            dates[k]=v.isoformat()
        else:
            plain[k]=scalar(v)
    return plain,dates,stamps

def assignment(variable,dates,stamps):
    for k in (*dates,*stamps):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*",k):
            raise ValueError("Invalid typed property name")
    return "".join(f" SET {variable}.{k}=date(row.dates.{k})" for k in sorted(dates))+ "".join(f" SET {variable}.{k}=datetime(row.stamps.{k})" for k in sorted(stamps))

def pack_graph(db):
    groups=defaultdict(list)
    nodes=graph.q(db,"MATCH (n) WHERE any(l IN labels(n) WHERE l IN $labels) RETURN labels(n) AS labs,n.id AS id,n {.*} AS props",{"labels":sorted(LABELS)})
    if len(nodes)>2000:
        raise ValueError("Demo node budget exceeded")
    ids={}
    for n in nodes:
        if len(n["labs"])!=1 or n["labs"][0] not in LABELS or not n["id"] or n["id"] in ids:
            raise ValueError("Unexpected node identity or labels")
        lab=n["labs"][0];ids[n["id"]]=lab
        plain,dates,stamps=split_props(n["props"])
        stmt=f"UNWIND $rows AS row CREATE (n:{lab}) SET n += row.props"+assignment("n",dates,stamps)
        groups[stmt].append({"props":plain,"dates":dates,"stamps":stamps})
    rels=graph.q(db,"MATCH (a)-[r]->(b) WHERE a.id IN $ids AND b.id IN $ids AND type(r)<>'CORROBORATES' RETURN a.id AS a,b.id AS b,type(r) AS type,r {.*} AS props",{"ids":sorted(ids)})
    if len(rels)>10000:
        raise ValueError("Demo relationship budget exceeded")
    for r in rels:
        typ=r["type"]
        if typ not in RELATIONS:
            raise ValueError(f"Unexpected edge: {typ}")
        plain,dates,stamps=split_props(r["props"])
        stmt=f"UNWIND $rows AS row MATCH (a:{ids[r['a']]} {{id:row.a}}),(b:{ids[r['b']]} {{id:row.b}}) CREATE (a)-[r:{typ}]->(b) SET r += row.props"+assignment("r",dates,stamps)
        groups[stmt].append({"a":r["a"],"b":r["b"],"props":plain,"dates":dates,"stamps":stamps})
    return [{"query":q,"params":{"rows":rows[i:i+100]}} for q,rows in groups.items() for i in range(0,len(rows),100)],ids

def refs(value,events):
    if isinstance(value,str):
        return {value} if value in events else set()
    if isinstance(value,dict):
        value=value.values()
    if isinstance(value,(list,tuple)) or type(value).__name__=="dict_values":
        return set().union(*(refs(x,events) for x in value))
    return set()

def signature(rows,events):
    return sorted(json.dumps(sorted(refs(r,events)),separators=(",",":")) for r in rows)

def r10_rows(db):
    return [{**r,"entities":sorted(r["entities"] or []),"documents":sorted(r["documents"] or [])} for r in graph.q(db,R10_READ)]

def main(out):
    path=ROOT/"case.rl"
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    db=graph.connect(path,read_only=True)
    try:
        integrity=check(db)
        counts=integrity["counts"]
        if not integrity["ok"] or counts["events"]!=104 or counts["documents"]!=30:
            raise ValueError("Expected the verified bundled synthetic demo only")
        if graph.q(db,INADMISSIBLE_EVENTS) or graph.q(db,INADMISSIBLE_RELATIONS,{"types":sorted(RELATION_TYPES)}):
            raise ValueError("Graph contains facts rejected by the native guard")
        setup,ids=pack_graph(db)
        event_ids={k for k,v in ids.items() if v=="Event"}
        rules=[]
        for rule in RULES:
            rows=graph.q(db,rule.cypher,rule.params)
            rules.append({"id":rule.id,"check":rule.check,"query":rule.cypher,"params":rule.params,
                          "count":len(rows),"event_refs":signature(rows,event_ids)})
        fixture={"format":"contranexis-wasm-graph/1","source":"bundled synthetic case",
                 "case_sha256":before,"rules_sha256":rules_sha256(),"setup":setup,
                 "counts":counts,"event_ids":sorted(event_ids),"rules":rules,
                 "r10":{"queries":CORROBORATE,"read":R10_READ,"expected":r10_rows(db)}}
    finally:
        db.close()
    if hashlib.sha256(path.read_bytes()).hexdigest()!=before:
        raise RuntimeError("Source case changed")
    out.write_text(json.dumps(fixture,ensure_ascii=False,separators=(",",":"),allow_nan=False),encoding="utf-8")

if __name__=="__main__":
    main(Path(sys.argv[1]))
