# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Two of the invariants of the review zone that had no test of their own (audit M04): a rule never uses a relation that is
not admitted, whoever wrote it, and never an on-site interval one of whose two badge events is not admitted."""
import pytest

from alibi import graph
from alibi.rules import run_rules
from tests.invented_cases import DEPOT, built


@pytest.fixture
def db(tmp_path):
    db = graph.connect(built(tmp_path, DEPOT))
    yield db
    db.close()


@pytest.mark.parametrize("admitted", ["true", "false", "null"])
def test_a_tie_that_is_not_admitted_proves_no_conflict_of_interest(db, admitted):
    db.execute("""MATCH (p:Person {name: 'Rano Saidova'}), (o:Organization {name: 'Sirdaryo Gips LLC'}), (d:Document {id: 'money'})
                  CREATE (p)-[:OWNS {doc: d.id, line: 8, quote: 'x', grounded: true, admissible: %s}]->(o)""" % admitted)
    found = [f["rule"] for f in run_rules(db)]
    assert ("R6" in found) == (admitted == "true"), found
    held = graph.q(db, "MATCH (x:Quarantine {item: 'relation', kind: 'OWNS'}) RETURN count(x) AS n")[0]["n"]
    assert held == (admitted != "true") and graph.q(db, "MATCH ()-[r:OWNS]->() RETURN count(r) AS n")[0]["n"] == (admitted == "true")


@pytest.mark.parametrize("parent", [None, "BADGE_IN", "BADGE_OUT"])
def test_an_interval_between_two_badge_events_falls_with_either_of_them(db, parent):
    # he signs at a notary 340 km away while the gate has him inside from 08:01 to 17:20
    db.execute("""MATCH (p:Person {name: 'Nodir Yakubov'}), (l:Location {id: 'loc:notary'}), (d:Document {id: 'notes'})
                  CREATE (e:Event {id: 'ev:signed', kind: 'SIGNATURE', basis: 'record', physical: true, grounded: true, admissible: true,
                                   at: datetime('2026-03-04T12:30:00+05:00'), precision_min: 0, summary: 'deed'}),
                         (e)-[:INVOLVES {role: 'signer', physical: true}]->(p), (e)-[:AT]->(l), (e)-[:SOURCED_FROM {quote: 'x', line: 4, grounded: true, admissible: true}]->(d)""")
    if parent:
        db.execute("MATCH (e:Event {kind: $kind})-[:INVOLVES]->(:Person {name: 'Nodir Yakubov'}) SET e.admissible = false", {"kind": parent})
    found = run_rules(db)
    inside = graph.q(db, "MATCH (s:Event {kind: 'ON_SITE'})-[:INVOLVES]->(:Person {name: 'Nodir Yakubov'}) RETURN count(s) AS n")[0]["n"]
    assert inside == (parent is None)
    assert any("onsite:" in i for f in found for i in f["evidence"]) == (parent is None), found


SIDE_GATE = """Depot, 3 Canal Road, side gate, log of 4 March 2026
time    holder             direction
07:02   Nodir Yakubov      in
07:40   Nodir Yakubov      out
12:10   Nodir Yakubov      out
13:05   Nodir Yakubov      in
07:30   Said Umarov        in
"""
INTERVALS = """MATCH (s:Event {kind: 'ON_SITE'})-[:INVOLVES]->(p:Person) MATCH (s)-[:DERIVED_FROM]->(e:Event)
               RETURN p.name AS who, toString(s.at) AS came, toString(s.end_at) AS left, collect(DISTINCT toString(e.at)) AS badges ORDER BY who, came"""


@pytest.mark.parametrize("reactive", [False, True])
def test_a_log_that_comes_later_gives_the_intervals_of_a_case_built_with_both(tmp_path, reactive):
    """Found while adding facts by hand (D49): an exit that came later made the interval shorter, and the old exit stayed
    its source; an earlier entry left the old interval beside the new one."""
    from alibi.pipeline import ingest_new
    for part in ("one", "both"):
        (tmp_path / part).mkdir()
    one, both = built(tmp_path / "one", DEPOT), built(tmp_path / "both", {**DEPOT, "docs": {**DEPOT["docs"], "side": SIDE_GATE}})
    (tmp_path / "side.txt").write_text(SIDE_GATE, encoding="utf-8")
    ingest_new(one, [tmp_path / "side.txt"], source="code", reactive=reactive, log=lambda *a: None)
    rows = []
    for path in (one, both):
        db = graph.connect(path, read_only=True)
        try:
            rows.append([{**r, "badges": sorted(r["badges"])} for r in graph.q(db, INTERVALS)])
        finally:
            db.close()
    assert rows[0] == rows[1] and [r["came"][11:16] + "-" + r["left"][11:16] for r in rows[0]] == ["07:02-07:40", "08:01-12:10", "13:05-17:20", "07:30-16:40"]
    assert all(len(r["badges"]) == 2 for r in rows[0])
