"""Independent oracle and exact native asset handling, no network needed."""
from datetime import datetime, timezone, timedelta
from scripts.real_ledger_validation import oracle, metrics
from alibi.structured_ledger import extract_ledger, HEADER, COLUMNS
from alibi.source_values import currencies_in

def test_native_asset_is_not_fiat():
    raw=extract_ledger(HEADER+"\n"+COLUMNS+"\n2026-11-20T09:00:00+00:00|ZZ0000000001|ZZ0000000002|10.25|XLM|BOOKED\n")
    assert raw["events"][0]["currency"]=="XLM"
    assert raw["events"][0]["amount"]==10.25
    assert currencies_in("10.25 XLM")=={"XLM"}

def test_oracle_temporal_and_funding_controls():
    t=datetime(2026,11,20,tzinfo=timezone.utc)
    rows=[("1","a","b",t,10000),("2","b","c",t+timedelta(days=1),9000),
          ("3","c","a",t+timedelta(days=2),8000),("4","d","e",t,500)]
    positive,_=oracle(rows)
    assert positive=={"1","2","3"}
    assert oracle(rows[:2]+[("3","c","f",t+timedelta(days=2),8000)])[0]==set()
    assert oracle(rows[:2]+[("3","c","a",t+timedelta(days=2),20000)])[0]==set()
    assert oracle(rows[:2]+[("3","c","a",t-timedelta(days=1),8000)])[0]==set()

def test_metrics_not_fabricated_when_no_positives():
    m=metrics(set(),set(),{"1","2"})
    assert m["precision"] is None and m["recall"] is None and m["f1"] is None
    assert m["tn"]==2
    m=metrics({"1","2"},{"1","3"},{"1","2","3","4"})
    assert m=={"tp":1,"fp":1,"fn":1,"tn":1,"precision":0.5,"recall":0.5,"f1":0.5,"accuracy":0.5}
