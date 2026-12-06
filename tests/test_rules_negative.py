"""Rules on small hand-built graphs: each rule must fire on its pattern and stay silent on
near-misses that have an innocent explanation."""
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
        CREATE (e:Event {id: $eid, kind: $kind, basis: $basis, physical: true, at: datetime($at),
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
        CREATE (f:Event {id: 'ev:f', kind: 'FLIGHT', basis: 'record', physical: true, interval_scope: 'site',
                         at: datetime('2026-03-12T08:30:00+05:00'), end_at: datetime('2026-03-12T10:20:00+05:00')})
        CREATE (f)-[:INVOLVES {role: 'passenger', physical: true}]->(p)
    """)
    assert r1(db) == []


def test_r1_wording_is_a_signal_not_a_verdict(db):
    visit(db, "ev:a", TASHKENT, "2026-03-12T09:00:00+05:00")
    visit(db, "ev:b", DUBAI, "2026-03-12T10:40:00+05:00")
    text = r1(db)[0]["explanation"]
    assert "signal, not a verdict" in text and "wrong timestamp" in text
