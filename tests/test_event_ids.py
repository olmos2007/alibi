# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Event identity: identical-looking transactions must not collapse, re-ingest must not duplicate,
and the same transfer seen in both banks' statements must stay one event."""
from alibi import graph
from alibi.extract import Registry, normalise

PAYER = "acct:uz44ttrb0000100000452201"
PAYEE = "acct:uz71ttrb0000202600317745"

OUR_STATEMENT = """BANK STATEMENT -- payer side
Account holder: AURELIS FREIGHT GROUP LLC
Account: UZ44 TTRB 0000 1000 0045 2201    Beneficiary account: UZ71 TTRB 0000 2026 0031 7745
Currency: USD
12.03.2026  10:05  9,000.00   KESTREL SUPPLY LLC   ref A-1
12.03.2026  10:05  9,000.00   KESTREL SUPPLY LLC   ref A-2
"""
THEIR_STATEMENT = """BANK STATEMENT -- payee side
Account holder: KESTREL SUPPLY LLC
Account: UZ71 TTRB 0000 2026 0031 7745    Ordering account: UZ44 TTRB 0000 1000 0045 2201
Currency: USD
12.03.2026  10:05  credit 9,000.00  AURELIS FREIGHT GROUP LLC  (1)
12.03.2026  10:05  credit 9,000.00  AURELIS FREIGHT GROUP LLC  (2)
"""


def payment(quote):
    return {"kind": "PAYMENT", "at": "2026-03-12T10:05:00+05:00", "basis": "record", "amount": 9000,
            "currency": "USD", "from_account": PAYER, "to_account": PAYEE, "quote": quote,
            "participants": [{"id": "org:aurelis_freight_group", "role": "payer"},
                             {"id": "org:kestrel_supply", "role": "payee"}]}


def raw(quotes):
    return {"doc_type": "bank_statement", "title": "t", "entities": [], "relations": [],
            "events": [payment(q) for q in quotes]}


def counts(db):
    ev = graph.q(db, "MATCH (e:Event {kind: 'PAYMENT'}) RETURN count(e) AS n")[0]["n"]
    paid = graph.q(db, "MATCH (:Account)-[p:PAID]->(:Account) RETURN count(p) AS n")[0]["n"]
    return ev, paid


def write(db, doc_id, text, quotes, reg):
    norm = normalise(raw(quotes), doc_id, text, reg)
    graph.write_document(db, doc_id, __import__("pathlib").Path(doc_id + ".txt"), text, norm)
    graph.enrich(db)
    return norm


def test_two_identical_payments_in_one_statement_stay_separate(tmp_path):
    reg = Registry()
    norm = normalise(raw(["ref A-1", "ref A-2"]), "ours", OUR_STATEMENT, reg)
    ids = [e["id"] for e in norm["events"]]
    assert len(set(ids)) == 2, ids

    db = graph.connect(tmp_path / "c.rl")
    graph.init_schema(db)
    write(db, "ours", OUR_STATEMENT, ["ref A-1", "ref A-2"], reg)
    assert counts(db) == (2, 2)
    db.close()


def test_reingest_same_document_does_not_duplicate(tmp_path):
    reg = Registry()
    db = graph.connect(tmp_path / "c.rl")
    graph.init_schema(db)
    write(db, "ours", OUR_STATEMENT, ["ref A-1", "ref A-2"], reg)
    write(db, "ours", OUR_STATEMENT, ["ref A-1", "ref A-2"], reg)
    assert counts(db) == (2, 2)
    db.close()


def test_counterparty_statement_merges_into_the_same_two_transfers(tmp_path):
    reg = Registry()
    db = graph.connect(tmp_path / "c.rl")
    graph.init_schema(db)
    write(db, "ours", OUR_STATEMENT, ["ref A-1", "ref A-2"], reg)
    write(db, "theirs", THEIR_STATEMENT, ["AURELIS FREIGHT GROUP LLC  (1)", "AURELIS FREIGHT GROUP LLC  (2)"], reg)
    assert counts(db) == (2, 2)
    sources = graph.q(db, "MATCH (e:Event {kind: 'PAYMENT'})-[:SOURCED_FROM]->(d) "
                          "RETURN e.id AS id, count(d) AS n")
    assert [r["n"] for r in sources] == [2, 2]
    db.close()


def test_first_occurrence_keeps_its_old_id():
    """Existing case files keep their event ids: only repeated look-alikes get a suffix."""
    a = normalise(raw(["ref A-1"]), "ours", OUR_STATEMENT, Registry())["events"][0]["id"]
    b = normalise(raw(["ref A-1", "ref A-2"]), "ours", OUR_STATEMENT, Registry())["events"][0]["id"]
    assert a == b


def test_same_amount_in_another_currency_is_another_transfer():
    eur = dict(payment("ref A-1"), currency="EUR")
    a = normalise(raw(["ref A-1"]), "ours", OUR_STATEMENT, Registry())["events"][0]["id"]
    b = normalise({**raw([]), "events": [eur]}, "ours", OUR_STATEMENT, Registry())["events"][0]["id"]
    assert a != b


# --- plan 1.2, P0.4: transaction identity ---
from alibi.extract import event_id  # noqa: E402

BASE = {"kind": "PAYMENT", "basis": "record", "from_account": PAYER, "to_account": PAYEE, "amount": 9000.0,
        "currency": "USD", "participants": []}


def test_currency_is_always_part_of_the_payment_key():
    """USD is not a special case: a payment with no stated currency is not assumed to be USD."""
    at = "2026-03-12T10:05:00+05:00"
    ids = {event_id("d", {**BASE, "at": at, "currency": c}) for c in ("USD", "EUR", None)}
    assert len(ids) == 3


def test_same_accounts_and_amount_on_other_days_are_other_transfers():
    assert event_id("d", {**BASE, "at": "2026-03-12T10:05:00+05:00"}) != event_id("d", {**BASE, "at": "2026-03-13T10:05:00+05:00"})


def test_the_same_instant_in_another_time_zone_is_the_same_day():
    """23:30 UTC on the 11th is 04:30 on the 12th in Tashkent: one transfer, one id."""
    assert event_id("a", {**BASE, "at": "2026-03-11T23:30:00+00:00"}) == event_id("b", {**BASE, "at": "2026-03-12T04:30:00+05:00"})


def _stmt(time):
    return OUR_STATEMENT.replace("10:05", time), {**payment("ref A-1"), "at": f"2026-03-12T{time}:00+05:00"}


def test_equal_payments_hours_apart_in_two_documents_are_not_merged():
    """Equal accounts, amount and day, but 10:05 in one statement and 16:40 in the other: two transfers
    (or one to review), never silently one event."""
    reg = Registry()
    t1, p1 = _stmt("10:05")
    t2, p2 = _stmt("16:40")
    a = normalise({**raw([]), "events": [p1]}, "ours", t1, reg)["events"][0]
    b = normalise({**raw([]), "events": [p2]}, "theirs", t2, reg)
    assert a["id"] != b["events"][0]["id"] and "6.6 h apart" in b["events"][0]["review"]
    assert any("kept as a separate transfer" in w for w in b["warnings"])


def test_equal_payments_minutes_apart_in_two_documents_merge():
    """Payer's statement 15:40, SWIFT copy 14:55: one transfer."""
    reg = Registry()
    t1, p1 = _stmt("15:40")
    t2, p2 = _stmt("14:55")
    a = normalise({**raw([]), "events": [p1]}, "ours", t1, reg)["events"][0]
    b = normalise({**raw([]), "events": [p2]}, "swift", t2, reg)["events"][0]
    assert a["id"] == b["id"] and "review" not in b


def test_a_date_only_record_merges_with_a_timed_one_that_day():
    reg = Registry()
    t1, p1 = _stmt("16:40")
    a = normalise({**raw([]), "events": [p1]}, "ours", t1, reg)["events"][0]
    dated = {**payment("12.03.2026  credit 9,000.00"), "at": "2026-03-12T00:00:00+05:00", "precision_min": 1440}
    text = "Account: UZ71 TTRB 0000 2026 0031 7745  Ordering account: UZ44 TTRB 0000 1000 0045 2201\n" \
           "Account holder: KESTREL SUPPLY LLC, payer AURELIS FREIGHT GROUP LLC\nCurrency: USD\n12.03.2026  credit 9,000.00\n"
    b = normalise({**raw([]), "events": [dated]}, "theirs", text, reg)["events"][0]
    assert b["admissible"], b["quarantine"]
    assert a["id"] == b["id"]


def test_ingest_remembers_payments_already_in_the_case(tmp_path):
    """registry_from_db loads the payments of the case, so a later statement is checked against them."""
    from alibi.pipeline import registry_from_db
    db = graph.connect(tmp_path / "c.rl")
    graph.init_schema(db)
    try:
        reg = Registry()
        t1, p1 = _stmt("10:05")
        write(db, "ours", t1, ["ref A-1"], reg)
        loaded = registry_from_db(db, {"locations": []})
        assert list(loaded.payments.values())[0][0] == "ours"
    finally:
        db.close()
