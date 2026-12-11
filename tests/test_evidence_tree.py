import hashlib
import json
from itertools import combinations

import pytest

from alibi import graph
from alibi.cli import main
from alibi.evidence_tree import connecting_edges, evidence_tree
from alibi.pipeline import ROOT


def edges(pairs):
    return [{"source": a, "target": b, "relation":"OWNS", "document":"doc", "line":1,
             "quote":"example"} for a,b in pairs]


def connects(terminals, subset):
    seen = {terminals[0]}
    for _ in subset:
        for e in subset:
            pair = {e["source"], e["target"]}
            if seen & pair:
                seen.update(pair)
    return set(terminals) <= seen


def test_steiner_star_matches_exhaustive_optimum():
    terminals = ["a","b","c","d"]
    fixture = edges([("a","x"),("b","x"),("c","x"),("d","x"),("a","y"),("y","z"),("z","c")])
    tree = connecting_edges(terminals, fixture)
    optimum = next(k for k in range(len(fixture)+1)
                   if any(connects(terminals, s) for s in combinations(fixture,k)))
    assert connects(terminals, tree) and len(tree) == optimum == 4
    assert connecting_edges(terminals[::-1], fixture[::-1]) == tree


@pytest.mark.parametrize("terminals", [["a"], ["a","missing"], ["a","z"]])
def test_invalid_or_disconnected(terminals):
    with pytest.raises(ValueError):
        connecting_edges(terminals, edges([("a","b"),("z","x")]))


def test_bundled_cli_quotes_and_original_case(capsys):
    path = ROOT / "case.rl"
    before = hashlib.sha256(path.read_bytes()).digest()
    ids = ["person:rustam_aliev","org:kestrel_supply","org:ostrava_trading_fze"]
    assert main(["evidence-tree", *ids, "--case", str(path)]) is None
    tree = json.loads(capsys.readouterr().out)
    assert connects(ids,tree["edges"])
    assert all(edge["line"] > 0 and edge["quote"] for edge in tree["edges"])
    assert hashlib.sha256(path.read_bytes()).digest() == before


def test_corrupted_citation_is_rejected(tmp_path):
    path = tmp_path/"evidence.rl"
    db = graph.connect(path)
    try:
        db.execute("CREATE (:Document {id:'d',text:'Original statement'})")
        db.execute("CREATE (:Person {id:'p'})-[:OWNS {doc:'d',line:1,quote:'Absent text', "
                   "admissible:true,grounded:true}]->(:Organization {id:'o'})")
    finally:
        db.close()
    with pytest.raises(ValueError, match="Unverified source citation"):
        evidence_tree(path, ["p","o"])


def test_three_terminal_solver_matches_exhaustive_subgraphs():
    pairs = list(combinations("abcd", 2))
    for mask in range(1 << len(pairs)):
        fixture = edges(pair for i, pair in enumerate(pairs) if mask & (1 << i))
        for terminals in combinations("abcd", 3):
            if not connects(terminals, fixture):
                continue
            optimum = next(k for k in range(2, len(fixture)+1)
                           if any(connects(terminals, s) for s in combinations(fixture, k)))
            result = connecting_edges(terminals, fixture)
            assert connects(terminals, result) and len(result) == optimum


def test_tree_entities_and_named_nodes_on_bundled_case():
    from alibi.evidence_tree import tree_entities
    path = ROOT / "case.rl"
    entities = {e["id"]: e for e in tree_entities(path)}
    assert {"person:rustam_aliev", "org:kestrel_supply", "org:ostrava_trading_fze"} <= set(entities)
    accounts = [e for e in entities.values() if e["label"] == "Account"]
    assert accounts and all(" account " in e["name"] for e in accounts)
    tree = evidence_tree(path, ["person:rustam_aliev", "org:kestrel_supply", "org:ostrava_trading_fze"])
    used = {e[k] for e in tree["edges"] for k in ("source", "target")}
    assert used == set(tree["nodes"]) and tree["nodes"]["person:rustam_aliev"]["name"] == "Rustam Aliev"


def test_finding_parties_are_reachable_implicated_entities():
    from alibi.evidence_tree import finding_parties, tree_entities
    path = ROOT / "case.rl"
    db = graph.connect(path, read_only=True)
    try:
        r4 = graph.q(db, "MATCH (f:Finding {rule:'R4'}) RETURN f.id AS id LIMIT 1")[0]["id"]
    finally:
        db.close()
    parties = finding_parties(path, r4)
    reachable = {e["id"] for e in tree_entities(path)}
    assert len(parties) >= 2 and set(parties) <= reachable
    assert connects(parties, evidence_tree(path, parties)["edges"])
    assert finding_parties(path, "finding:does-not-exist") == []
