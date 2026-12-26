# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Bank references decide whether two records are one transfer or two (ALIBI 2.0 plan, M06; D33)."""
from pathlib import Path

import pytest

from alibi import graph
from alibi.extract import Registry, normalise
from alibi.payment_refs import as_text, compare, from_text, payment_references
from alibi.pipeline import registry_from_db

A, B = "DE00AAAA000011112222", "DE00BBBB000033334444"
UETR1, UETR2 = "eb6305c9-1f7f-49de-aed0-16487c27b42d", "0f3b1a54-7f0e-4c1a-9a55-2f6f0c7d1e11"


def record(ref, time="10:00", day="2026-03-02"):
    text = f"{day} {time} +05:00 from {A} to {B} 5000.00 USD {ref}".rstrip()
    return text, {"entities": [], "relations": [], "events": [
        {"kind": "PAYMENT", "at": f"{day}T{time}:00+05:00", "basis": "record", "amount": 5000.0, "currency": "USD",
         "from_account": "acct:" + A, "to_account": "acct:" + B, "participants": [], "quote": text}]}


def place(reg, doc, ref, **kw):
    text, raw = record(ref, **kw)
    ev = normalise(raw, doc, text, reg)["events"][0]
    assert ev["admissible"], ev["quarantine"]
    return ev


@pytest.mark.parametrize("line,expected", [
    ("12.03.2026  10:05  9,000.00   KESTREL SUPPLY LLC   ref A-1", {"ref": "A1"}),
    ("9,000.00 USD TRN: 8837261", {"ref": "8837261"}),
    ("9 000,00 USD реф. 77-АБ-12", {"ref": "77AБ12"}),
    ("9 000,00 USD реф. ТХ-77", {"ref": "TX77"}),                         # Cyrillic letters, the same reference
    ("9 000,00 USD реф. № 77-12", {"ref": "7712"}),
    ("9,000.00 USD transaction id 55A/01", {"ref": "55A01"}),
    (f"9,000.00 USD {UETR1.upper()}", {"uetr": UETR1.replace("-", "").upper()}),
    ("9,000.00 USD EndToEndId: PAY-2026-7", {"e2e": "PAY20267"}),
    ("9,000.00 USD EndToEndId: NOTPROVIDED", {}),
    ("9,000.00 USD under contract ref C-2026-031", {}),
    ("9,000.00 USD invoice ref 771", {}),
    ("9,000.00 USD preferred supplier 2026", {}),
    ("9,000.00 USD ref A-1, ref A-2", {}),                                # which one is this payment's?
])
def test_references_are_read_from_the_quoted_line(line, expected):
    assert payment_references([line], 1) == expected


def test_a_swift_line_takes_the_reference_of_its_own_message():
    one = [":20:OT260330-01", ":32A:260330USD136500,00", ":50K:/AE07", ":59:/CY17"]
    two = [":20:BW260331-07", ":32A:260331USD131000,00", ":50K:/CY17", ":59:/UZ44"]
    separated = ["=== MESSAGE 1 ===", *one, "=== MESSAGE 2 ===", *two]
    assert payment_references(separated, 3) == {"swift": "OT26033001"}
    assert payment_references(separated, 8) == {"swift": "BW26033107"}
    # copied one after another, without separators: still each its own message
    assert payment_references(one + two, 2) == {"swift": "OT26033001"}
    assert payment_references(one + two, 6) == {"swift": "BW26033107"}


def test_swift_accounts_are_those_of_the_quoted_message_without_separators():
    from alibi.money_checks import swift_accounts
    lines = [":20:A1", ":32A:260330USD1,00", ":50K:/AE070331234567890123456", ":59:/CY17002001280000001200527600",
             ":20:B2", ":32A:260331USD2,00", ":50K:/UZ63TTRB0000100000880915", ":59:/AE070331234567890123456"]
    assert swift_accounts(lines, 1) != swift_accounts(lines, 5)


def test_only_references_of_one_scheme_are_compared():
    assert compare({"swift": "X1"}, {"ref": "77"}) == ("unknown", None)
    assert compare({"uetr": "1", "ref": "9"}, {"uetr": "1", "ref": "8"}) == ("same", "uetr")
    assert compare({"ref": "9"}, {"ref": "8"}) == ("different", "ref")
    refs = {"swift": "X1", "ref": "77"}
    assert from_text(as_text(refs)) == refs and as_text({}) is None and from_text(None) == {}


def test_two_transfers_with_other_references_stay_two():
    """The defect: equal accounts, amount and day within 2 h became one event and one transfer vanished."""
    reg = Registry()
    a, b = place(reg, "a", "ref TX-111"), place(reg, "b", "ref TX-222", time="11:00")
    assert a["id"] != b["id"] and "TX222" in b["review"] and "TX111" in b["review"]
    # a third document that records the second transfer joins it, not the first
    assert place(reg, "c", "ref TX-222", time="11:05")["id"] == b["id"]
    assert place(reg, "d", "ref TX-111", time="10:10")["id"] == a["id"]


def test_a_record_without_a_reference_still_joins_and_says_when_it_could_be_either():
    reg = Registry()
    a = place(reg, "a", "ref TX-111")
    alone = place(reg, "b", "")
    assert alone["id"] == a["id"] and "review" not in alone
    place(reg, "c", "ref TX-222", time="10:30")
    unsure = place(reg, "d", "", time="10:20")
    assert unsure["id"] == a["id"] and "2 transfers" in unsure["review"]


def test_the_same_uetr_is_one_transfer_even_when_the_banks_booked_it_on_other_days():
    reg = Registry()
    a = place(reg, "a", UETR1, time="23:30")
    b = place(reg, "b", UETR1, time="09:15", day="2026-03-04")
    assert a["id"] == b["id"] and "2026-03-02" in b["review"]
    assert place(reg, "c", UETR2, time="23:40")["id"] != a["id"]
    assert place(reg, "d", UETR1, day="2026-04-02")["id"] != a["id"]      # a month later is not the same booking


def test_a_statement_reference_does_not_join_days_or_hours_apart():
    """'ref RENT-1' can stand on every month's transfer: a bank's own reference never bridges a gap."""
    reg = Registry()
    a = place(reg, "a", "ref RENT-1")
    assert place(reg, "b", "ref RENT-1", day="2026-03-03")["id"] != a["id"]
    late = place(reg, "c", "ref RENT-1", time="16:40")
    assert late["id"] != a["id"] and "6.7 h apart" in late["review"]


def test_one_document_listing_transfers_in_another_order_is_paired_by_reference():
    lines = [record(f"ref T-{n}")[0] for n in (1, 2)]
    events = [record(f"ref T-{n}")[1]["events"][0] for n in (1, 2)]
    raw = {"entities": [], "relations": [], "events": events}
    reg = Registry()
    first = [e["id"] for e in normalise(raw, "ours", "\n".join(lines), reg)["events"]]
    turned = normalise({**raw, "events": events[::-1]}, "theirs", "\n".join(lines[::-1]) + "\n", reg)
    assert [e["id"] for e in turned["events"]] == first[::-1] and len(set(first)) == 2


def test_no_two_payments_of_one_document_share_an_id():
    reg = Registry()
    one = [record("ref T-1"), record("ref T-2")]
    normalise({"events": [r["events"][0] for _, r in one]}, "ours", "\n".join(t for t, _ in one), reg)
    two = [record("ref T-2"), record("", time="10:01"), record("ref T-3", time="10:02")]
    ids = [e["id"] for e in normalise({"events": [r["events"][0] for _, r in two]}, "theirs",
                                      "\n".join(t for t, _ in two), reg)["events"]]
    assert len(set(ids)) == 3


def test_references_survive_in_the_case_file_and_guide_later_imports(tmp_path):
    db = graph.connect(tmp_path / "c.rl")
    graph.init_schema(db)
    try:
        reg = Registry()
        ids = {}
        for doc, ref, time in (("a", "ref TX-111", "10:00"), ("b", "ref TX-222", "11:00")):
            text, raw = record(ref, time=time)
            norm = normalise(raw, doc, text, reg)
            graph.write_document(db, doc, Path(doc + ".txt"), text, norm)
            ids[doc] = norm["events"][0]["id"]
        graph.enrich(db)
        paid = graph.q(db, "MATCH (:Account)-[p:PAID]->(:Account) RETURN count(p) AS n")[0]["n"]
        stored = graph.q(db, "MATCH (e:Event)-[s:SOURCED_FROM]->(d) RETURN d.id AS d, s.reference AS r, e.review AS w ORDER BY d")
        assert paid == 2 and [r["r"] for r in stored] == ["ref:TX111", "ref:TX222"] and stored[1]["w"]
        later = registry_from_db(db, {"locations": []})
        assert place(later, "c", "ref TX-222", time="11:10")["id"] == ids["b"]
        assert place(later, "d", "ref TX-333", time="10:05")["id"] not in ids.values()
    finally:
        db.close()
