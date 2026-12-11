"""Approximate an unweighted Steiner tree over source-backed entity relationships."""
from collections import defaultdict, deque
from pathlib import Path

from . import graph
from .integrity import _quoted_on_line
from .schema import RELATION_TYPES


MAX_TERMINALS = 16
MAX_EDGES = 20000


def _shortest_paths(adjacent, start):
    queue = deque([start])
    parent, distance = {}, {start: 0}
    while queue:
        node = queue.popleft()
        for neighbor, edge in adjacent[node]:
            if neighbor not in distance:
                parent[neighbor] = (node, edge)
                distance[neighbor] = distance[node] + 1
                queue.append(neighbor)
    return parent, distance


def connecting_edges(terminals, edges):
    """Minimize edge count exactly for two or three terminals; approximate for larger sets."""
    remaining = set(terminals)
    if not 2 <= len(remaining) <= MAX_TERMINALS:
        raise ValueError(f"Choose 2 to {MAX_TERMINALS} distinct entity IDs")
    adjacent = defaultdict(list)
    # Sort ties by stable source details, including parallel edges with different provenance.
    for edge in sorted(edges, key=lambda e: (e["source"], e["target"], e["relation"],
                                             e["document"], e["line"], e["quote"])):
        adjacent[edge["source"]].append((edge["target"], edge))
        adjacent[edge["target"]].append((edge["source"], edge))
    missing = remaining.difference(adjacent)
    if missing:
        raise ValueError("No supported evidence edges for: " + ", ".join(sorted(missing)))
    if len(remaining) == 3:
        paths = [_shortest_paths(adjacent, t) for t in sorted(remaining)]
        shared = set.intersection(*(set(distance) for _, distance in paths))
        if not shared:
            raise ValueError("No connected evidence tree for these entities")
        # Any optimal three-terminal tree has a junction (possibly a terminal).
        junction = min(shared, key=lambda v: (sum(d[v] for _, d in paths), v))
        selected = []
        for parent, _ in paths:
            node = junction
            while node in parent:
                node, edge = parent[node]
                selected.append(edge)
        return selected
    tree = {min(remaining)}
    remaining -= tree
    selected = []
    while remaining:
        queue = deque(sorted(tree))
        seen = set(tree)
        parent = {}
        while queue:
            node = queue.popleft()
            if node in remaining:
                break
            for neighbor, edge in adjacent[node]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    parent[neighbor] = (node, edge)
                    queue.append(neighbor)
        else:
            raise ValueError("No connected evidence tree for these entities")
        remaining.remove(node)
        while node not in tree:
            tree.add(node)
            node, edge = parent[node]
            selected.append(edge)
    return selected


ELIGIBLE_EDGES = """
    MATCH (a)-[r]->(b)
    WHERE type(r) IN $relations AND r.admissible = true AND r.grounded = true
      AND r.doc IS NOT NULL AND r.line > 0 AND r.quote IS NOT NULL
    RETURN a.id AS source, b.id AS target, type(r) AS relation,
           r.doc AS document, r.line AS line, r.quote AS quote
    LIMIT $limit
"""


def _eligible_edges(db):
    edges = graph.q(db, ELIGIBLE_EDGES, {"relations": sorted(RELATION_TYPES), "limit": MAX_EDGES + 1})
    if len(edges) > MAX_EDGES:
        raise ValueError("Case exceeds the supported evidence-edge limit")
    return edges


def _describe(db, ids):
    rows = graph.q(db, "MATCH (n) WHERE n.id IN $ids "
                       "RETURN n.id AS id, labels(n)[0] AS label, coalesce(n.name, n.id) AS name, "
                       "[(o)-[:HOLDS]->(n) | o.name] AS holders",
                   {"ids": sorted(ids)})
    out = {}
    for row in rows:
        name = row["name"]
        holders = sorted({h for h in row["holders"] or [] if h})
        if row["label"] == "Account" and holders:
            name = f"{', '.join(holders)} account {name}"
        out[row["id"]] = {"label": row["label"], "name": name}
    return out


def tree_entities(path):
    """Entities that at least one admitted, source-cited relationship touches, sorted by name."""
    if not Path(path).is_file():
        raise ValueError("Choose an existing case")
    db = graph.connect(path, read_only=True)
    try:
        ids = {e[k] for e in _eligible_edges(db) for k in ("source", "target")}
        nodes = _describe(db, ids)
    finally:
        db.close()
    return sorted(({"id": i, **v} for i, v in nodes.items()), key=lambda n: (n["name"].lower(), n["id"]))


def finding_parties(path, finding_id):
    """IDs a stored finding implicates, limited to entities the evidence tree can reach."""
    if not Path(path).is_file():
        raise ValueError("Choose an existing case")
    db = graph.connect(path, read_only=True)
    try:
        implicated = {r["id"] for r in graph.q(
            db, "MATCH (:Finding {id:$f})-[:IMPLICATES]->(x) RETURN x.id AS id", {"f": finding_id})}
        reachable = {e[k] for e in _eligible_edges(db) for k in ("source", "target")}
    finally:
        db.close()
    return sorted(implicated & reachable)


def evidence_tree(path, terminals):
    if not Path(path).is_file():
        raise ValueError("Choose an existing case")
    db = graph.connect(path, read_only=True)
    try:
        db.autocommit = False
        edges = _eligible_edges(db)
        selected = connecting_edges(terminals, edges)
        ids = sorted({edge["document"] for edge in selected})
        rows = graph.q(db, "MATCH (d:Document) WHERE d.id IN $ids RETURN d.id AS id, d.text AS text",
                       {"ids": ids})
        lines = {row["id"]: (row["text"] or "").splitlines() for row in rows}
        for edge in selected:
            if not _quoted_on_line(edge["quote"], lines.get(edge["document"], []), edge["line"]):
                raise ValueError(f"Unverified source citation: {edge['document']} line {edge['line']}")
        method = "exact unweighted Steiner tree" if len(set(terminals)) <= 3 else "nearest-terminal Steiner heuristic"
        nodes = _describe(db, {e[k] for e in selected for k in ("source", "target")} | set(terminals))
        return {"method": method, "terminals": sorted(set(terminals)),
                "edges": selected, "nodes": nodes}
    finally:
        db.close()
