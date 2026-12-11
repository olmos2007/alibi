"""Native evidence-tree answers for the browser case explorer's parity check.

The explorer recomputes the same Steiner connector in JavaScript on Relate WebAssembly. This script
records what the native Python connector returns on the bundled synthetic case for every entity pair,
each finding's parties and a fixed sample of triples, so the browser can compare edge for edge.
"""
from itertools import combinations
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from alibi import graph
from alibi.evidence_tree import ELIGIBLE_EDGES, MAX_EDGES, _eligible_edges, connecting_edges, finding_parties, tree_entities
from alibi.schema import RELATION_TYPES

FIELDS = ("source", "target", "relation", "document", "line", "quote")


def main(out):
    path = ROOT / "case.rl"
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    ids = [e["id"] for e in tree_entities(path)]
    db = graph.connect(path, read_only=True)
    try:
        edges = _eligible_edges(db)
        findings = [r["id"] for r in graph.q(db, "MATCH (f:Finding) RETURN f.id AS id ORDER BY id")]
    finally:
        db.close()
    selections = [list(p) for p in combinations(ids, 2)]
    selections += [p for p in (finding_parties(path, f) for f in findings) if len(p) >= 2]
    triples = list(combinations(ids, 3))
    selections += [list(t) for t in random.Random(20261211).sample(triples, min(300, len(triples)))]
    cases = []
    for terminals in selections:
        try:
            tree = [{k: e[k] for k in FIELDS} for e in connecting_edges(terminals, edges)]
        except ValueError as exc:
            tree = {"error": str(exc)}
        cases.append({"terminals": terminals, "expected": tree})
    if hashlib.sha256(path.read_bytes()).hexdigest() != before:
        raise RuntimeError("Source case changed")
    out.write_text(json.dumps({"format": "contranexis-steiner-parity/1", "case_sha256": before,
                               "eligible_query": ELIGIBLE_EDGES, "relations": sorted(RELATION_TYPES),
                               "limit": MAX_EDGES + 1,
                               "cases": cases}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(cases)} selections written to {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
