# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Actual Relate parity, not a mocked database. Compare batch and row writing."""
from collections import Counter
import json
from alibi import graph, pipeline
from alibi.integrity import check
from alibi.rules import run_rules, write_findings, load_findings
from alibi.structured_ledger import HEADER, COLUMNS


def _snapshot(db):
    # All stored domain nodes and edges including source and field status properties.
    nodes=graph.q(db,"MATCH (n) WHERE NOT n:AuditEntry AND NOT n:RuleRun AND NOT n:Finding "
                    "RETURN labels(n)[0] AS label,n {.*} AS props")
    edges=graph.q(db,"MATCH (a)-[r]->(b) WHERE NOT a:Finding AND NOT b:Finding "
                    "RETURN a.id AS a,b.id AS b,type(r) AS type,r {.*} AS props")
    return tuple(Counter(json.dumps(x,sort_keys=True,default=str) for x in rows) for rows in (nodes,edges))


def test_batch_and_row_graphs_are_equivalent(tmp_path,monkeypatch):
    src=tmp_path/"input";src.mkdir()
    header=HEADER+"\n"+COLUMNS+"\n"
    a,b,c=("ZZ0000000001","ZZ0000000002","ZZ0000000003")
    rows=[f"2026-11-20T09:00:00+05:00|{a}|{b}|1000.00|USD|BOOKED",
          f"2026-11-21T09:00:00+05:00|{b}|{c}|900.00|USD|BOOKED",
          f"2026-11-22T09:00:00+05:00|{c}|{a}|800.00|USD|BOOKED"]
    # 260 records cross the batch boundary; repeated accounts across documents.
    for i in range(260):
        rows.append(f"2026-11-20T10:00:00+05:00|ZZ{100+2*i:010d}|ZZ{101+2*i:010d}|12.34|EUR|BOOKED")
    (src/"a.txt").write_text(header+"\n".join(rows[:262])+"\n",encoding="utf-8")
    (src/"b.txt").write_text(header+rows[262]+"\n",encoding="utf-8")
    batch=tmp_path/"batch.rl";slow=tmp_path/"row.rl"
    pipeline.build(src,batch,source="structured_ledger",log=lambda *a:None)
    orig=graph.write_entities
    monkeypatch.setattr(graph,"write_entities",lambda db,entities,**kw:orig(db,entities))
    monkeypatch.setattr(graph,"_write_ledger_events",lambda db,doc,events:[graph.write_event(db,doc,e) for e in events])
    pipeline.build(src,slow,source="structured_ledger",log=lambda *a:None)
    left,right=graph.connect(batch),graph.connect(slow)
    try:
        assert _snapshot(left)==_snapshot(right)
        assert graph.stats(left)==graph.stats(right)
        outputs=[]
        for db in (left,right):
            with graph.transaction(db):
                findings=run_rules(db);write_findings(db,findings)
            assert check(db)["ok"]
            assert check(db)["counts"]["events"]==263
            assert len(findings)==1 and findings[0]["rule"]=="R4"
            outputs.append([(f["id"],f["rule"],f["facts"],sorted(f["evidence_docs"])) for f in load_findings(db)])
        assert outputs[0]==outputs[1]
    finally:
        left.close();right.close()
