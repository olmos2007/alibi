import hashlib
import json
from pathlib import Path

import pytest

from alibi import graph
from alibi.centrality import _rank, centrality
from alibi.cli import main


def edge(a, b, relation="OWNS"):
    return {"source": a, "target": b, "relation": relation}


def test_bridge_direction_and_duplicate_links():
    links = [edge("a", "b"), edge("b", "c"), edge("d", "e", "RELATED_TO")]
    ranking = _rank(links)
    assert _rank(links * 2) == ranking
    assert ranking[0]["id"] == "b"
    by_id = {r["id"]: r for r in ranking}
    assert by_id["b"]["betweenness"] == pytest.approx(1/6)
    assert by_id["c"]["pagerank"] > by_id["b"]["pagerank"] > by_id["a"]["pagerank"]
    assert by_id["d"]["pagerank"] == by_id["e"]["pagerank"]
    assert sum(r["pagerank"] for r in ranking) == pytest.approx(1)
    assert by_id["d"]["community"] == by_id["e"]["community"] != by_id["b"]["community"]
    assert _rank([]) == []


def test_cli_preserves_case_and_verifies_payments(capsys):
    path = Path(__file__).resolve().parents[1] / "case.rl"
    digest = hashlib.sha256(path.read_bytes()).digest()
    main(["centrality", "--case", str(path), "--relations", "PAID"])
    report = json.loads(capsys.readouterr().out)
    assert report["ranking"] and report["edges"]
    assert all(e["relation"] == "PAID" and e["event"] and e["quote"] and e["line"] > 0
               for e in report["edges"])
    assert hashlib.sha256(path.read_bytes()).digest() == digest


def test_payment_projection_matches_cited_event_endpoints(tmp_path):
    path = tmp_path / "case.rl"
    db = graph.connect(path)
    try:
        db.execute("""CREATE (a:Account {id:'a'}), (b:Account {id:'b'}), (c:Account {id:'c'}),
            (e:Event {id:'p',kind:'PAYMENT',basis:'record',admissible:true,grounded:true}),
            (d:Document {id:'doc',text:'Payment from a to b'}),
            (e)-[:FROM_ACCOUNT]->(a), (e)-[:TO_ACCOUNT]->(b),
            (e)-[:SOURCED_FROM {line:1,quote:'Payment from a to b',grounded:true,admissible:true}]->(d),
            (a)-[:PAID {event_id:'p'}]->(b), (a)-[:PAID {event_id:'p'}]->(c),
            (b)-[:PAID {event_id:'missing'}]->(a)""")
    finally:
        db.close()
    assert [(e["source"], e["target"]) for e in centrality(path)["edges"]] == [("a", "b")]
    assert centrality(path, ["OWNS"])["ranking"] == []
    db = graph.connect(path)
    try:
        db.execute("MATCH (d:Document) SET d.text='Changed'")
    finally:
        db.close()
    with pytest.raises(ValueError, match="Unverified source citation"):
        centrality(path)
