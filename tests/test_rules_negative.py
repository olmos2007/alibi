# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Rules on small hand-built graphs: each rule must fire on its pattern and stay silent on
near-misses that have an innocent explanation. Facts are written as admissible, as write_document
does; anything without that flag is moved to the review zone before the rules run."""
import pytest

from alibi import graph
from alibi.rules import R1, run_rules

TASHKENT = {"id": "loc:tashkent", "name": "Tashkent office", "lat": 41.31, "lon": 69.28}
DUBAI = {"id": "loc:dubai", "name": "Dubai office", "lat": 25.20, "lon": 55.27}
SAMARKAND = {"id": "loc:samarkand", "name": "Samarkand office", "lat": 39.65, "lon": 66.96}
CHIRCHIQ = {"id": "loc:chirchiq", "name": "Chirchiq depot", "lat": 41.47, "lon": 69.58}


@pytest.fixture
def db(tmp_path):
    d = graph.connect(tmp_path / "t.rl")
    graph.init_schema(d)
    d.execute("CREATE (:Person {id: 'person:x', name: 'X'})")
    for loc in (TASHKENT, DUBAI, SAMARKAND, CHIRCHIQ):
        d.execute("CREATE (:Location {id: $id, name: $name, lat: $lat, lon: $lon})", loc)
    yield d
    d.close()


def visit(db, eid, loc, at, basis="record", precision=0, kind="SIGNATURE"):
    db.execute("""
        MATCH (p:Person {id: 'person:x'}), (l:Location {id: $loc})
        CREATE (e:Event {admissible: true, id: $eid, kind: $kind, basis: $basis, physical: true, at: datetime($at),
                         precision_min: $prec})
        CREATE (e)-[:INVOLVES {role: 'signer', physical: true}]->(p), (e)-[:AT]->(l)
    """, {"eid": eid, "loc": loc["id"], "at": at, "basis": basis, "prec": precision, "kind": kind})


def r1(db):
    return [f for f in run_rules(db, [R1])]


# --- R1 ---
def test_r1_fires_on_tashkent_then_dubai_100_min_later(db):
    visit(db, "ev:a", TASHKENT, "2026-03-12T09:00:00+05:00")
    visit(db, "ev:b", DUBAI, "2026-03-12T10:40:00+05:00")
    assert len(r1(db)) == 1


def test_r1_silent_when_a_flight_fits(db):
    visit(db, "ev:a", TASHKENT, "2026-03-12T09:00:00+05:00")
    visit(db, "ev:b", DUBAI, "2026-03-12T16:00:00+05:00")
    assert r1(db) == []


def test_r1_silent_for_a_short_drive(db):
    """~30 km in 40 min is possible by car."""
    visit(db, "ev:a", TASHKENT, "2026-03-12T09:00:00+05:00")
    visit(db, "ev:b", CHIRCHIQ, "2026-03-12T09:40:00+05:00")
    assert r1(db) == []


def test_r1_flags_a_drive_that_is_too_fast(db):
    """~270 km in 40 min: no car does that, and the airport overhead rules out flying."""
    visit(db, "ev:a", TASHKENT, "2026-03-12T09:00:00+05:00")
    visit(db, "ev:b", SAMARKAND, "2026-03-12T09:40:00+05:00")
    assert len(r1(db)) == 1


def test_r1_time_uncertainty_goes_to_the_person(db):
    """Two timestamps that are only 'around noon' (+/-2 h) leave enough time for the flight."""
    visit(db, "ev:a", TASHKENT, "2026-03-12T12:00:00+05:00", precision=120)
    visit(db, "ev:b", DUBAI, "2026-03-12T13:40:00+05:00", precision=120)
    assert r1(db) == []


def test_r1_ignores_testimony(db):
    visit(db, "ev:a", TASHKENT, "2026-03-12T09:00:00+05:00")
    visit(db, "ev:b", DUBAI, "2026-03-12T10:40:00+05:00", basis="testimony")
    assert r1(db) == []


def test_r1_leaves_records_made_during_a_flight_to_r2(db):
    visit(db, "ev:a", TASHKENT, "2026-03-12T09:00:00+05:00", kind="LOGIN")
    visit(db, "ev:b", DUBAI, "2026-03-12T10:40:00+05:00")
    db.execute("""
        MATCH (p:Person {id: 'person:x'})
        CREATE (f:Event {admissible: true, id: 'ev:f', kind: 'FLIGHT', basis: 'record', physical: true, interval_scope: 'site',
                         at: datetime('2026-03-12T08:30:00+05:00'), end_at: datetime('2026-03-12T10:20:00+05:00')})
        CREATE (f)-[:INVOLVES {role: 'passenger', physical: true}]->(p)
    """)
    assert r1(db) == []


def test_r1_wording_is_a_signal_not_a_verdict(db):
    visit(db, "ev:a", TASHKENT, "2026-03-12T09:00:00+05:00")
    visit(db, "ev:b", DUBAI, "2026-03-12T10:40:00+05:00")
    text = r1(db)[0]["explanation"]
    assert "signal, not a verdict" in text and "wrong timestamp" in text


# --- R4 ---
from alibi.rules import R4_KICKBACK, R4_LOOP  # noqa: E402


@pytest.fixture
def money_db(tmp_path):
    d = graph.connect(tmp_path / "m.rl")
    graph.init_schema(d)
    for x in "abcd":
        d.execute("CREATE (:Organization {id: $o, name: $n})-[:HOLDS {admissible: true}]->(:Account {id: $a})",
                  {"o": f"org:{x}", "n": x.upper(), "a": f"acct:{x}"})
    yield d
    d.close()


def pay(db, eid, src, dst, amount, day, currency="USD"):
    db.execute("""
        MATCH (a:Account {id: $src}), (b:Account {id: $dst})
        CREATE (a)-[:PAID {event_id: $eid, amount: $amount, currency: $cur, at: datetime($at)}]->(b)
    """, {"eid": eid, "src": f"acct:{src}", "dst": f"acct:{dst}", "amount": amount, "cur": currency,
          "at": f"2026-03-{day:02d}T10:00:00+05:00"})


def loops(db):
    return run_rules(db, [R4_LOOP])


def test_r4_loop_fires_when_money_is_passed_on(money_db):
    pay(money_db, "p1", "a", "b", 100_000, 1)
    pay(money_db, "p2", "b", "c", 95_000, 3)
    pay(money_db, "p3", "c", "a", 90_000, 5)
    assert len(loops(money_db)) == 1


def test_r4_loop_silent_when_currency_changes(money_db):
    """No FX rates in the case: a USD -> UZS -> USD chain cannot be compared."""
    pay(money_db, "p1", "a", "b", 100_000, 1)
    pay(money_db, "p2", "b", "c", 1_200_000_000, 3, currency="UZS")
    pay(money_db, "p3", "c", "a", 90_000, 5)
    assert loops(money_db) == []


def test_r4_loop_silent_when_hop_is_bigger_than_what_came_in(money_db):
    """B pays C far more than it got from A: that money has another source, the chain is a coincidence."""
    pay(money_db, "p1", "a", "b", 5_000, 1)
    pay(money_db, "p2", "b", "c", 400_000, 3)
    pay(money_db, "p3", "c", "a", 390_000, 5)
    assert loops(money_db) == []


def test_r4_loop_silent_when_money_leaves_before_it_arrives(money_db):
    pay(money_db, "p2", "b", "c", 95_000, 1)
    pay(money_db, "p1", "a", "b", 100_000, 3)
    pay(money_db, "p3", "c", "a", 90_000, 5)
    assert loops(money_db) == []


def test_r4_loop_adds_up_several_incoming_payments(money_db):
    """Three invoices paid to B, then one onward transfer covering them: still a chain."""
    for i, day in enumerate((1, 2, 3)):
        pay(money_db, f"p1{i}", "a", "b", 40_000, day)
    pay(money_db, "p2", "b", "c", 115_000, 5)
    pay(money_db, "p3", "c", "a", 110_000, 7)
    assert len(loops(money_db)) == 1


def approve(db, eid, day, amount=50_000):
    db.execute("""
        MATCH (o:Organization {id: 'org:b'})
        MERGE (p:Person {id: 'person:approver', name: 'Approver'})
        MERGE (p)-[:HOLDS {admissible: true}]->(:Account {id: 'acct:personal'})
        CREATE (e:Event {admissible: true, id: $eid, kind: 'APPROVAL', basis: 'record', amount: $amount,
                         at: datetime($at)})
        CREATE (e)-[:INVOLVES {role: 'approver'}]->(p), (e)-[:INVOLVES {role: 'payee'}]->(o)
    """, {"eid": eid, "amount": amount, "at": f"2026-03-{day:02d}T09:00:00+05:00"})


def kickbacks(db):
    return run_rules(db, [R4_KICKBACK])


def test_r4_kickback_fires(money_db):
    approve(money_db, "ap1", 1)
    pay(money_db, "p1", "a", "b", 50_000, 2)
    pay(money_db, "k1", "b", "personal", 5_000, 6)
    assert len(kickbacks(money_db)) == 1


def test_r4_kickback_silent_before_the_first_approval(money_db):
    pay(money_db, "p0", "a", "b", 50_000, 1)
    pay(money_db, "k0", "b", "personal", 5_000, 2)
    approve(money_db, "ap1", 10)
    assert kickbacks(money_db) == []


def test_r4_kickback_silent_when_vendor_had_no_money_to_pass_on(money_db):
    """The vendor pays the approver before it has received anything: not money flowing back."""
    approve(money_db, "ap1", 1)
    pay(money_db, "k1", "b", "personal", 5_000, 2)
    pay(money_db, "p1", "a", "b", 50_000, 6)
    assert kickbacks(money_db) == []


def test_r4_wording_is_a_signal(money_db):
    approve(money_db, "ap1", 1)
    pay(money_db, "p1", "a", "b", 50_000, 2)
    pay(money_db, "k1", "b", "personal", 5_000, 6)
    text = kickbacks(money_db)[0]["explanation"]
    assert "definition of a kickback" not in text and "purpose must be checked" in text


# --- R6 ---
from alibi.rules import R6  # noqa: E402


@pytest.fixture
def coi_db(tmp_path):
    d = graph.connect(tmp_path / "c.rl")
    graph.init_schema(d)
    d.execute("""
        CREATE (p:Person {id: 'person:approver', name: 'Approver'}),
               (s:Person {id: 'person:sister', name: 'Sister'}),
               (n:Person {id: 'person:stranger', name: 'Stranger'}),
               (o:Organization {id: 'org:v', name: 'Vendor'}),
               (p)-[:RELATED_TO {kind: 'sister', doc: 'hr', admissible: true}]->(s)
    """)
    d.execute("""
        MATCH (p:Person {id: 'person:approver'}), (o:Organization {id: 'org:v'})
        CREATE (a:Event {admissible: true, id: 'ap1', kind: 'APPROVAL', basis: 'record', amount: 10000.0, currency: 'USD',
                         at: datetime('2026-03-10T09:00:00+05:00')})
        CREATE (a)-[:INVOLVES {role: 'approver'}]->(p), (a)-[:INVOLVES {role: 'payee'}]->(o)
    """)
    yield d
    d.close()


def director(db, person):
    db.execute("MATCH (q:Person {id: $q}), (o:Organization {id: 'org:v'}) CREATE (q)-[:DIRECTOR_OF {doc: 'reg', admissible: true}]->(o)",
               {"q": person})


def declare(db, day):
    db.execute("""
        MATCH (p:Person {id: 'person:approver'}), (o:Organization {id: 'org:v'})
        CREATE (d:Event {admissible: true, id: 'decl', kind: 'INTEREST_DECLARATION', basis: 'record', at: datetime($at)})
        CREATE (d)-[:INVOLVES {role: 'party'}]->(p), (d)-[:INVOLVES {role: 'subject'}]->(o)
    """, {"at": f"2026-03-{day:02d}T09:00:00+05:00"})


def test_r6_fires_for_relative_without_declaration(coi_db):
    director(coi_db, "person:sister")
    [f] = run_rules(coi_db, [R6])
    assert "potential conflict of interest" in f["explanation"] and "not proof" in f["explanation"]
    assert f["rule_name"] == "Potential conflict of interest"


def test_r6_fires_for_own_company(coi_db):
    director(coi_db, "person:approver")
    assert len(run_rules(coi_db, [R6])) == 1


def test_r6_silent_when_payee_is_run_by_an_unrelated_person(coi_db):
    director(coi_db, "person:stranger")
    assert run_rules(coi_db, [R6]) == []


def test_r6_silent_when_interest_was_declared_before(coi_db):
    director(coi_db, "person:sister")
    declare(coi_db, 1)
    assert run_rules(coi_db, [R6]) == []


def test_r6_declaration_after_the_approval_does_not_clear_it(coi_db):
    director(coi_db, "person:sister")
    declare(coi_db, 20)
    assert len(run_rules(coi_db, [R6])) == 1
