"""Differential tests for acceleration; no network, no LLM."""
from pathlib import Path
from threading import Barrier
import hashlib
import pytest
from alibi import graph,pipeline
from alibi.acceleration import AccelerationContext
from alibi.judge import sample_documents
from alibi.rules import run_rules,R4_LOOP,write_findings
from alibi.integrity import check

def test_parallel_order_and_overlap(monkeypatch):
    gate=Barrier(2,timeout=5)
    def read(p):
        gate.wait()
        return str(p)
    monkeypatch.setattr("alibi.acceleration.read_document",read)
    paths=[Path("b"),Path("a")]
    assert list(AccelerationContext(workers=2).prepare(paths))==[(p,str(p)) for p in paths]

def test_cache_content_and_copy_isolation():
    text=next(iter(sample_documents(True,1000).values())).decode()
    c=AccelerationContext(max_entries=1)
    raw=c.parse_ledger(text)
    raw["events"][0]["amount"]=0
    assert c.parse_ledger(text)["events"][0]["amount"]==1000
    changed=text.replace("1000.00","1100.00")
    assert c.parse_ledger(changed)["events"][0]["amount"]==1100
    assert c.stats()["parse_hits"]==1 and c.stats()["parse_misses"]==2
    assert c.stats()["cache_entries"]==1
    with pytest.raises(ValueError):
        c.parse_ledger("invalid")
    assert c.stats()["cache_entries"]==1

def test_parallel_build_and_repeat_cache(tmp_path):
    src=tmp_path/"src";src.mkdir()
    for name,raw in sample_documents(True,1000).items():
        (src/name).write_bytes(raw)
    c=AccelerationContext(workers=2)
    reports=[]
    for i,context in enumerate((None,c,c)):
        case=tmp_path/f"case{i}.rl"
        pipeline.build(src,case,source="structured_ledger",acceleration=context,log=lambda *a:None)
        db=graph.connect(case)
        try:
            with graph.transaction(db):
                f=run_rules(db);write_findings(db,f)
            assert check(db)["ok"]
            reports.append(f)
        finally:
            db.close()
    assert reports[0]==reports[1]==reports[2]
    assert c.stats()["parse_hits"]==3 and c.stats()["parse_misses"]==3

def test_incremental_financial_query_after_unrelated_and_related_change(tmp_path):
    src=tmp_path/"src";src.mkdir()
    for name,raw in sample_documents(True,1000).items():
        (src/name).write_bytes(raw)
    case=tmp_path/"case.rl"
    pipeline.build(src,case,source="structured_ledger",log=lambda *a:None)
    db=graph.connect(case)
    ctx=AccelerationContext()
    try:
        with graph.transaction(db):
            first=run_rules(db,acceleration=ctx)
            assert first==run_rules(db) and any(f["rule"]=="R4" for f in first)
            db.execute("CREATE (:Person {id:'person:unrelated',name:'Unrelated'})")
            second=run_rules(db,acceleration=ctx)
            assert second==run_rules(db)
            assert ctx.rule_hits==1
            db.execute("MATCH (:Account)-[r:PAID]->(:Account) DELETE r")
            third=run_rules(db,acceleration=ctx)
            assert third==run_rules(db)
            assert not any(f["rule"]=="R4" for f in third)
            assert ctx.rule_misses==2
    finally:
        ctx.clear_rule()
        db.close()

def test_cache_never_crosses_connections(tmp_path):
    ctx=AccelerationContext()
    for i in range(2):
        db=graph.connect(":memory:")
        try:
            assert ctx.rule_rows(db,R4_LOOP)==[]
        finally:
            db.close()
    assert ctx.rule_hits==0
    ctx.clear_rule()


def test_parallel_preview_matches_native_and_preserves_file():
    from alibi.acceleration import parallel_preview
    path=Path(__file__).resolve().parents[1]/"case.rl"
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    db=graph.connect(path,read_only=True)
    try:
        expected=run_rules(db)
    finally:
        db.close()
    one=parallel_preview(path,workers=1)
    four=parallel_preview(path,workers=4)
    assert one["findings"]==four["findings"]==expected
    assert four["mode"]=="parallel"
    assert one["case_sha256"]==four["case_sha256"]==before
    assert hashlib.sha256(path.read_bytes()).hexdigest()==before

def test_parallel_preview_falls_back_on_worker_failure(monkeypatch):
    from alibi.acceleration import parallel_preview
    import alibi.acceleration as acceleration
    class BrokenPool:
        def __init__(self,**kwargs): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def map(self,*args): raise RuntimeError("test worker failure")
    path=Path(__file__).resolve().parents[1]/"case.rl"
    expected=parallel_preview(path,workers=1)
    monkeypatch.setattr(acceleration,"ThreadPoolExecutor",BrokenPool)
    actual=parallel_preview(path,workers=4)
    assert actual["mode"]=="sequential fallback"
    assert actual["findings"]==expected["findings"]
