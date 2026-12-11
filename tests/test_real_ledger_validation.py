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


# --- every native XLM transfer, carried exactly in stroops (2026-12-11) ---
import random
import pytest
from collections import defaultdict
from scripts.real_ledger_validation import transfer, stroops, cycle_components, prepare, PAGES, PAGE_SIZE

G = ["G" + c * 55 for c in "ABCDEFGH"]


def test_every_native_xlm_transfer_is_read_and_everything_else_has_a_reason():
    ok = {"transaction_successful": True}
    assert transfer(dict(ok, type="payment", asset_type="native", **{"from": G[0]}, to=G[1], amount="0.0000001")) == (G[0], G[1], "0.0000001")
    assert transfer(dict(ok, type="create_account", funder=G[0], account=G[1], starting_balance="1.5000000")) == (G[0], G[1], "1.5000000")
    assert transfer(dict(ok, type="payment", asset_type="credit_alphanum4", **{"from": G[0]}, to=G[1], amount="5.0000000")) == "issued_asset_payment"
    assert transfer(dict(ok, type="path_payment_strict_send", **{"from": G[0]}, to=G[1])) == "path_payment_converts_assets"
    assert transfer(dict(ok, type="account_merge", account=G[0], into=G[1])) == "account_merge_amount_not_in_record"
    assert transfer(dict(ok, type="manage_data")) == "other_operation_type"
    assert transfer({"type": "payment", "asset_type": "native", "transaction_successful": False}) == "unsuccessful_transaction"


def test_amounts_become_whole_stroops_without_rounding():
    assert stroops("0.0000001") == 1
    assert stroops("12.3456789") == 123456789
    assert stroops("100.0000000") == 1_000_000_000
    assert stroops("99999999.9999999") == 999_999_999_999_999
    for bad in ("0.00000001", "0.0000000", "100000000.0000000", "-1.0000000", "NaN", "Infinity"):
        assert stroops(bad) is None, bad


def _page(records):
    import hashlib, json
    body = json.dumps({"_embedded": {"records": records}})
    return {"url": "synthetic", "sha256": hashlib.sha256(body.encode()).hexdigest(), "body": body}


def test_prepare_counts_the_funnel_and_keeps_exact_amounts():
    recs = []
    for i in range(PAGES * PAGE_SIZE):
        r = {"id": str(i), "transaction_successful": True, "created_at": "2026-12-11T00:44:11Z",
             "type": "payment", "asset_type": "native", "from": G[0], "to": G[1], "amount": f"0.{i:07d}"}
        if i == 0:
            r = dict(r, type="create_account", funder=G[2], account=G[3], starting_balance="1.0000000")
        if i == 1:
            r = dict(r, asset_type="credit_alphanum4")
        if i in (2, 3):
            r = dict(r, amount="7.0000000")          # the same transfer twice that day: both left out
        if i == 4:
            r = dict(r, to=G[0])                      # to itself
        recs.append(r)
    pages = [_page(recs[k:k + PAGE_SIZE]) for k in range(0, len(recs), PAGE_SIZE)]
    rows, aliases, excluded, transfers = prepare(pages)
    assert transfers == PAGES * PAGE_SIZE - 1
    assert excluded == {"issued_asset_payment": 1, "ambiguous_same_day_signature": 2, "unsupported_or_self_account": 1}
    assert len(rows) == transfers - 3 and len(aliases) == 4
    assert {r[4] for r in rows if r[0] == "0"} == {10_000_000}
    assert {r[4] for r in rows if r[0] == "5"} == {5}


def _oracle_without_components(rows):
    """The search as it was before components were used: every operation is a start."""
    from datetime import timedelta
    outgoing, pair = defaultdict(list), defaultdict(list)
    for r in rows:
        outgoing[r[1]].append(r)
        pair[r[1], r[2]].append(r)
    window, positives = timedelta(days=45), set()
    def visit(path, used):
        first, last = path[0], path[-1]
        if len(path) >= 3 and last[2] == first[1]:
            positives.update(used)
        if len(path) == 6:
            return
        for nxt in outgoing[last[2]]:
            if nxt[0] in used or nxt[3] < last[3] or nxt[3] - first[3] > window:
                continue
            if nxt[4] * 99 > sum(x[4] for x in pair[last[1], last[2]] if nxt[3] - window <= x[3] <= nxt[3]) * 100:
                continue
            visit(path + [nxt], used | {nxt[0]})
    for r in rows:
        visit([r], {r[0]})
    return positives


def test_searching_only_inside_components_finds_the_same_round_trips():
    t = datetime(2026, 11, 20, tzinfo=timezone.utc)
    for seed in range(60):
        rnd = random.Random(seed)
        names = [f"a{i}" for i in range(rnd.randint(3, 9))]
        rows = []
        for k in range(rnd.randint(3, 22)):
            a, b = rnd.sample(names, 2)
            rows.append((str(k), a, b, t + timedelta(hours=rnd.randint(0, 72)), rnd.choice([100, 99, 98, 50, 120, 1])))
        assert oracle(rows)[0] == _oracle_without_components(rows), seed


def test_components_split_one_way_flows_from_cycles():
    t = datetime(2026, 11, 20, tzinfo=timezone.utc)
    rows = [("1", "a", "b", t, 1), ("2", "b", "c", t, 1), ("3", "c", "a", t, 1), ("4", "c", "d", t, 1), ("5", "e", "a", t, 1)]
    comp = cycle_components(rows)
    assert comp["a"] == comp["b"] == comp["c"]
    assert len({comp["a"], comp["d"], comp["e"]}) == 3


def test_walks_count_every_path_a_variable_length_match_goes_through():
    from scripts.real_ledger_validation import walks
    t = datetime(2026, 11, 20, tzinfo=timezone.utc)
    assert walks([("1", "a", "b", t, 1), ("2", "b", "c", t, 1)]) == 3          # a-b, b-c, a-b-c
    assert walks([("1", "a", "b", t, 1), ("2", "b", "a", t, 1)]) == 2 * 6      # two walks of every length 1..6
    assert walks([]) == 0


def test_a_component_too_dense_to_walk_is_left_out_whole_and_reported():
    from scripts.real_ledger_validation import comparison_plan, walks
    t = datetime(2026, 11, 20, tzinfo=timezone.utc)
    small = [("s1", "x", "y", t, 100), ("s2", "y", "z", t + timedelta(hours=1), 99), ("s3", "z", "x", t + timedelta(hours=2), 98)]
    hub = []
    for i in range(12):   # users who pay the hub and are paid by it: one dense cycle component
        hub.append((f"d{i}", f"u{i}", "hub", t + timedelta(minutes=i), 500))
        hub.append((f"w{i}", "hub", f"u{(i + 1) % 12}", t + timedelta(minutes=i, seconds=30), 400))
    chain = [("c1", "p", "q", t, 5), ("c2", "q", "r", t, 5)]   # one-way: in no cycle component
    rows = small + chain + hub
    keep, dropped, count = comparison_plan(rows, cap=walks(small + chain) + 100)
    assert dropped == [len(hub)] and {r[0] for r in keep} == {"s1", "s2", "s3", "c1", "c2"}
    assert count == walks(small + chain)
    assert oracle(keep)[0] == {"s1", "s2", "s3"}
    keep, dropped, _ = comparison_plan(rows, cap=10**12)
    assert dropped == [] and keep == rows
    with pytest.raises(RuntimeError, match="not compared"):   # the one-way chain alone is over the cap
        comparison_plan(rows, cap=2)


def test_saved_files_have_the_same_bytes_on_every_platform(tmp_path):
    """The snapshot's SHA-256 is computed on the saved file: Windows line endings would change it."""
    from scripts.real_ledger_validation import save
    save(tmp_path / "x.json", {"a": [1, 2]})
    assert (tmp_path / "x.json").read_bytes() == b'{\n  "a": [\n    1,\n    2\n  ]\n}\n'
