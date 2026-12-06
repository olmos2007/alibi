"""Event identity: identical-looking transactions must not collapse, re-ingest must not duplicate,
and the same transfer seen in both banks' statements must stay one event."""
from alibi import graph
from alibi.extract import Registry, normalise

PAYER = "acct:uz44ttrb0000100000452201"
PAYEE = "acct:uz71ttrb0000202600317745"

OUR_STATEMENT = """BANK STATEMENT -- payer side
Account holder: AURELIS FREIGHT GROUP LLC
Account: UZ44 TTRB 0000 1000 0045 2201    Beneficiary account: UZ71 TTRB 0000 2026 0031 7745
12.03.2026  10:05  9,000.00   KESTREL SUPPLY LLC   ref A-1
12.03.2026  10:05  9,000.00   KESTREL SUPPLY LLC   ref A-2
"""
THEIR_STATEMENT = """BANK STATEMENT -- payee side
Account holder: KESTREL SUPPLY LLC
Account: UZ71 TTRB 0000 2026 0031 7745    Ordering account: UZ44 TTRB 0000 1000 0045 2201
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
