"""Read-only structural triage on cited ownership, personal and payment links."""
from pathlib import Path

import networkx as nx

from . import graph
from .evidence_tree import ELIGIBLE_EDGES
from .integrity import _quoted_on_line


RELATIONS = ("OWNS", "RELATED_TO", "PAID")
MAX_CITATIONS = 5000
MAX_NODES = 1200
PAYMENTS = """
    MATCH (a:Account)-[p:PAID]->(b:Account)
    MATCH (e:Event {id:p.event_id,kind:'PAYMENT'})-[:FROM_ACCOUNT]->(a),
          (e)-[:TO_ACCOUNT]->(b), (e)-[s:SOURCED_FROM]->(d:Document)
    WHERE e.basis = 'record' AND e.admissible = true AND e.grounded = true
      AND s.admissible = true AND s.grounded = true AND s.line > 0 AND s.quote IS NOT NULL
    RETURN a.id AS source, b.id AS target, 'PAID' AS relation, e.id AS event,
           d.id AS document, s.line AS line, s.quote AS quote LIMIT $limit
"""


def _pagerank(network):
    # Uniform teleportation and dangling redistribution. Pure Python avoids a SciPy dependency.
    n = len(network)
    rank = dict.fromkeys(network, 1 / n)
    for _ in range(200):
        sink = sum(rank[v] for v in network if not network[v])
        updated = dict.fromkeys(network, (0.15 + 0.85 * sink) / n)
        for v, neighbors in network.adjacency():
            if neighbors:
                share = 0.85 * rank[v] / len(neighbors)
                for w in neighbors:
                    updated[w] += share
        if sum(abs(updated[v] - rank[v]) for v in network) < 1e-10:
            return updated
        rank = updated
    raise ValueError("PageRank did not converge")


def _rank(edges):
    directed = nx.DiGraph()
    for edge in edges:
        a, b = edge["source"], edge["target"]
        directed.add_edge(a, b)
        if edge["relation"] == "RELATED_TO":
            directed.add_edge(b, a)
    if not directed:
        return []
    if len(directed) > MAX_NODES:
        raise ValueError(f"Projection exceeds {MAX_NODES} nodes. Select fewer relation types.")
    undirected = directed.to_undirected()
    bridges = nx.betweenness_centrality(undirected, normalized=True)
    prestige = _pagerank(directed)
    groups = nx.community.louvain_communities(undirected, weight=None, seed=0)
    communities = {v: i for i, group in enumerate(sorted(groups, key=min), 1) for v in group}
    return [{"id": v, "betweenness": bridges[v], "pagerank": prestige[v],
             "community": communities[v], "neighbors": undirected.degree(v)}
            for v in sorted(directed, key=lambda v: (-bridges[v], -prestige[v], v))]


def centrality(path, relations=RELATIONS):
    selected = set(relations)
    if not selected or selected.difference(RELATIONS):
        raise ValueError("Choose OWNS, RELATED_TO or PAID.")
    if not Path(path).is_file():
        raise ValueError("Choose an existing case.")
    db = graph.connect(path, read_only=True)
    try:
        db.autocommit = False
        direct = sorted(selected - {"PAID"})
        rows = graph.q(db, ELIGIBLE_EDGES, {"relations": direct, "limit": MAX_CITATIONS+1}) if direct else []
        if "PAID" in selected and len(rows) <= MAX_CITATIONS:
            rows.extend(graph.q(db, PAYMENTS, {"limit": MAX_CITATIONS+1-len(rows)}))
        if len(rows) > MAX_CITATIONS:
            raise ValueError(f"Projection exceeds {MAX_CITATIONS} citation rows. Select fewer relation types.")
        docs = graph.q(db, "MATCH (d:Document) WHERE d.id IN $ids RETURN d.id AS id, d.text AS text",
                       {"ids": sorted({r["document"] for r in rows})})
        lines = {d["id"]: (d["text"] or "").splitlines() for d in docs}
        edges = []
        for row in rows:
            if not row["source"] or not row["target"] or row["source"] == row["target"]:
                continue
            if not _quoted_on_line(row["quote"], lines.get(row["document"], []), row["line"]):
                raise ValueError(f"Unverified source citation: {row['document']} line {row['line']}")
            edges.append(row)
        edges.sort(key=lambda r: (r["source"], r["target"], r["relation"], r["document"],
                                  r["line"], r["quote"], r.get("event", "")))
        return {"relations": sorted(selected), "ranking": _rank(edges), "edges": edges,
                "methods": {"betweenness": "Exact, normalized, undirected shortest paths",
                            "pagerank": "Directed, damping 0.85, symmetric RELATED_TO",
                            "community": "Undirected Louvain, resolution 1, seed 0",
                            "weights": "Distinct neighbors. Repeated payments carry no extra weight."},
                "scope": "Structural review leads only. Accounts and holders are separate nodes."}
    finally:
        db.close()


def render_centrality(st, path):
    with st.expander("Who connects the network?"):
        st.caption("Betweenness ranks bridges. PageRank follows incoming links. Community numbers group close neighbors."
                   " Scores guide review and do not establish coordination.")
        selected = st.multiselect("Projected relationships", RELATIONS, default=list(RELATIONS))
        if st.checkbox("Show structural analysis") and selected:
            try:
                report = centrality(path, selected)
            except ValueError as exc:
                st.warning(str(exc))
                return
            if not report["ranking"]:
                st.info("No cited links in this projection.")
                return
            st.dataframe(report["ranking"], hide_index=True)
            node = st.selectbox("Inspect a ranked entity", [r["id"] for r in report["ranking"]])
            st.dataframe([e for e in report["edges"] if node in (e["source"], e["target"])], hide_index=True)
