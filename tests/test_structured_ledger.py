# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Fresh bytes -> strict adapter -> shared core -> actual Relate -> rules -> audit.
The fixtures are synthetic; this is not an LLM accuracy benchmark.
"""
from pathlib import Path
import pytest
from alibi import graph, pipeline
from alibi.integrity import check
from alibi.rules import run_rules, write_findings, load_findings
from alibi.structured_ledger import HEADER, COLUMNS, ORIGIN, extract_ledger

HEAD = HEADER + "\n" + COLUMNS + "\n"
ROW = "2026-11-20T09:00:00+05:00|ZZ0000000101|ZZ0000000102|1000.00|USD|BOOKED"

@pytest.mark.parametrize("row", [
    ROW.replace("BOOKED", "PLANNED"), ROW.replace("BOOKED", "PENDING"),
    ROW.replace("1000.00", "-1.00"), ROW.replace("1000.00", "0.00"),
    ROW.replace("1000.00", "1e3"), ROW.replace("USD", "XXX"),
    ROW.replace("+05:00", ""), ROW.replace("+05:00", "+15:00"),
    ROW.replace("11-20", "02-30"), ROW.replace("ZZ0000000102", "ZZ0000000101"),
    ROW+"|extra", ROW+"\nnot a transfer", ROW+"\n"+ROW,
    # more than 15 significant digits: a float could not give the amount back unchanged
    ROW.replace("1000.00", "123456789012345.67"), ROW.replace("1000.00", "99999999999999.99"),
    ROW.replace("1000.00", "1000000000000000.00"), ROW.replace("USD", "stroop"),
])
def test_reject_bad_row(row):
    with pytest.raises(ValueError):
        extract_ledger(HEAD + row)

def test_exact_row():
    [e] = extract_ledger(HEAD+ROW)["events"]
    assert e["quote"] == ROW and e["from_account"] == "acct:zz0000000101"
    assert e["to_account"] == "acct:zz0000000102" and e["amount"] == 1000
    assert e["currency"] == "USD" and e["at"] == "2026-11-20T09:00:00+05:00"

def test_exact_large_amounts_and_stroops():
    """XLM is carried in whole stroops (1 XLM = 10,000,000 stroops); up to 15 significant digits are exact."""
    big = ROW.replace("1000.00", "999999999999999.00").replace("USD", "STROOP")
    [e] = extract_ledger(HEAD+big)["events"]
    assert e["amount"] == 999_999_999_999_999 and e["currency"] == "STROOP"
    [e] = extract_ledger(HEAD+ROW.replace("1000.00", "9999999999999.99"))["events"]
    assert repr(e["amount"]) == "9999999999999.99"

@pytest.mark.parametrize("variant,expected", [("cycle", 1), ("open", 0), ("currency", 0), ("chronology", 0), ("funding", 0), ("stroop", 1)])
def test_fresh_ledger_end_to_end(tmp_path, monkeypatch, variant, expected):
    cases = tmp_path/"input"
    cases.mkdir()
    # Fresh account ids and amounts absent from the reference/cache; no model call allowed.
    a,b,c,d = ("ZZ0000000201","ZZ0000000202","ZZ0000000203","ZZ0000000204")
    rows = [
        f"2026-11-23T10:00:00+05:00|{a}|{b}|1234.56|USD|BOOKED",
        f"2026-11-24T10:00:00+05:00|{b}|{c}|1100.00|USD|BOOKED",
        f"2026-11-25T10:00:00+05:00|{c}|{a}|1000.00|USD|BOOKED",
    ]
    if variant == "open": rows[2] = rows[2].replace(a,d)
    if variant == "currency": rows[2] = rows[2].replace("USD","EUR")
    if variant == "chronology": rows[2] = rows[2].replace("11-25","11-22")
    if variant == "funding": rows[2] = rows[2].replace("1000.00","2000.00")
    if variant == "stroop":
        big = {"1234.56": "123456789012345.00", "1100.00": "123456789012300.00", "1000.00": "122222222222222.00"}
        rows = [r.replace("|USD|", "|STROOP|") for r in rows]
        rows = [r.replace(k, v) for r in rows for k, v in big.items() if k in r]
    for i,row in enumerate(rows): (cases/f"fresh_{i}.txt").write_text(HEAD+row+"\n",encoding="utf-8")
    def forbidden(*args,**kwargs): raise AssertionError("Model/reference/cache must not be called")
    for name in ("LLM","reference_for","cached_extraction","extract_document"):
        monkeypatch.setattr(pipeline,name,forbidden)
    dest=tmp_path/"fresh.rl"
    result=pipeline.build(cases,dest,source="structured_ledger",log=lambda *a:None)
    assert result["documents"] == 3 and result["quarantined"] == 0
    db=graph.connect(dest)
    try:
        with graph.transaction(db):
            found=run_rules(db)
            write_findings(db,found)
        assert len(found)==expected, found
        if found:
            assert found[0]["rule"]=="R4" and len(found[0]["evidence_docs"])==3
        assert len(load_findings(db))==expected
        assert check(db)["ok"],check(db)
        docs=graph.q(db,"MATCH (d:Document) RETURN d.extraction AS source")
        assert len(docs)==3 and all(d["source"]==ORIGIN for d in docs)
        assert graph.q(db,"MATCH ()-[p:PAID]->() RETURN count(p) AS n")[0]["n"]==3
    finally: db.close()

def test_reject_invalid_before_publishing(tmp_path):
    cases=tmp_path/"input";cases.mkdir()
    (cases/"a.txt").write_text(HEAD+ROW,encoding="utf-8")
    (cases/"b.txt").write_text(HEAD+ROW.replace("09:00:00","10:00:00"),encoding="utf-8")
    out=tmp_path/"fresh.rl";out.write_bytes(b"previous case")
    with pytest.raises(ValueError,match="Repeated transfer"):
        pipeline.build(cases,out,source="structured_ledger")
    assert out.read_bytes()==b"previous case"

def test_protect_bundled_case():
    with pytest.raises(ValueError,match="separate case"):
        pipeline.build(pipeline.ROOT/"demo_ledger",pipeline.ROOT/"case.rl",source="structured_ledger")
