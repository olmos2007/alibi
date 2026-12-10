# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Parity of optimized checks with the previous algorithm, plus transaction rollback."""
from collections import Counter
import hashlib
import random
import re

import pytest
from alibi import graph, pipeline
from alibi.extract import ground_quote
from alibi.integrity import check, _quoted_on_line, _paid_edges_without_payments
from alibi.judge import sample_documents
from alibi.rules import run_rules, write_findings

OLD_PAID = ("MATCH (:Account)-[p:PAID]->(:Account) WHERE NOT EXISTS { MATCH "
            "(e:Event {kind: 'PAYMENT'}) WHERE e.id = p.event_id } RETURN p.event_id AS e")

@pytest.mark.parametrize("quote,lines,line",[
    ("exact",["other","Exact"],2), ("word",["word","some word"],2),
    ("word",["word","some word"],1), ("one two",["one","two","three"],1),
    ("one two three",["one","two","three"],1), ("one two",["one","two","one","two"],3),
    ("alpha beta",["alpha beto","x"],1), ("alpha beta",["alpha beto","alpha beto"],2),
    ("x",["x"],None), ("x",["x"],0), ("x",["x"],2), ("x",["x"],True),
    ("  ",["  "],1), ("\tA   B\n",["a b"],1), ("nope",["a","b"],1), (None,[],None),
])
def test_quote_parity(quote,lines,line):
    n,ok=ground_quote(quote,lines,prefer=lambda x:x==line)
    assert _quoted_on_line(quote,lines,line)==(ok and n==line)

def test_many_quote_cases_preserve_matching_and_preference():
    rng=random.Random(42)
    pool=["alpha beta","Alpha   Beta","gamma","beta delta","", "one","two","three","alpha beto"]
    for _ in range(350):
        lines=rng.choices(pool,k=rng.randint(0,15))
        q=rng.choice(pool+["one two three","absent","beta delta gamma",None])
        n=rng.randint(-1,len(lines)+1)
        ref=ground_quote(q,lines,prefer=lambda x:x==n)
        assert _quoted_on_line(q,lines,n)==(ref[1] and ref[0]==n)
        flat=[re.sub(r"\s+"," ",l).strip().lower() for l in lines]
        assert ground_quote(q,lines,prefer=lambda x:x==n,_flat=flat)==ref

@pytest.fixture
def ledger(tmp_path):
    src=tmp_path/"src";src.mkdir()
    for name,data in sample_documents(True,1000).items(): (src/name).write_bytes(data)
    out=tmp_path/"case.rl"
    pipeline.build(src,out,source="structured_ledger",log=lambda *a:None)
    db=graph.connect(out)
    try:
        with graph.transaction(db):write_findings(db,run_rules(db))
        yield db
    finally:db.close()

def test_paid_parity_on_real_relate(ledger):
    assert _paid_edges_without_payments(ledger)==[]
    assert graph.q(ledger,OLD_PAID)==[]
    assert check(ledger)["ok"]

def test_paid_parity_preserves_each_invalid_edge(ledger):
    # Only synthetic local fixture; compare violation multiplicity and missing values.
    ledger.execute("MATCH (a:Account)-[p:PAID]->(b:Account) WITH p LIMIT 1 SET p.event_id = 'missing'")
    ledger.execute("MATCH (a:Account)-[p:PAID]->(b:Account) WHERE p.event_id <> 'missing' WITH p LIMIT 1 SET p.event_id = null")
    old=[str(r["e"]) for r in graph.q(ledger,OLD_PAID)]
    new=_paid_edges_without_payments(ledger)
    assert Counter(new)==Counter(old) and len(new)==2
    res=next(c for c in check(ledger)["checks"] if c["check"]=="paid_edges_have_payments")
    assert res["violations"]==2 and not res["ok"]

def test_paid_parity_rejects_nonpayment_event(ledger):
    ledger.execute("MATCH (e:Event {kind:'PAYMENT'}) WITH e LIMIT 1 SET e.kind='OTHER'")
    assert Counter(_paid_edges_without_payments(ledger))==Counter(str(r["e"]) for r in graph.q(ledger,OLD_PAID))
    assert len(_paid_edges_without_payments(ledger))==1

def test_timing_is_observational(ledger):
    measured={}
    assert check(ledger,observe=lambda k,v:measured.update({k:v}))==check(ledger)
    assert set(measured)=={c["check"] for c in check(ledger)["checks"]}
    assert all(v>=0 for v in measured.values())

def test_failed_structured_transaction_preserves_published_case(tmp_path,monkeypatch):
    src=tmp_path/"src";src.mkdir()
    for name,data in sample_documents(True,1000).items(): (src/name).write_bytes(data)
    out=tmp_path/"case.rl";out.write_bytes(b"previous")
    orig=graph.write_document
    count=0
    def fail_after_one(*a,**kw):
        nonlocal count
        count+=1
        orig(*a,**kw)
        if count==2:raise RuntimeError("fixture write failure")
    monkeypatch.setattr(graph,"write_document",fail_after_one)
    with pytest.raises(RuntimeError,match="fixture write failure"):
        pipeline.build(src,out,source="structured_ledger",log=lambda *a:None)
    assert count==2 and out.read_bytes()==b"previous"
    assert not pipeline.building_path(out).exists()
