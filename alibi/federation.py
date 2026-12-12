# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Cross-case federation: the same account, company, device or contract in separate case files.

Each investigation stays its own case file; nothing is copied between them. From each case,
federation reads strong identifiers:

- account numbers;
- company registration numbers;
- device serials and hostnames;
- contract numbers.

Each identifier becomes a keyed fingerprint: HMAC-SHA-256 of the normalised value under a federation
key the investigators share. Cases can then be compared by fingerprint alone. `fingerprints` exports
an index that holds no account number, name or quote, so a shared index of many cases need not
expose any of them.

A match lists, for each case, the entity, the findings that implicate it and the documents that
mention it. Strong identifiers are the only identities. Names and user logins are weak: two people
called Timur Saidov in two cases are listed as a possible namesake, never as one person, and only when
no strong identifier links them.

`write_graph` writes the result as a federation graph in its own Relate file:

    (:Case)-[:CONTAINS]->(:CaseEntity)-[:HAS_IDENTIFIER]->(:Identifier {fingerprint})

so the cross-case questions are Cypher queries over one graph, while the cases stay untouched.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from pathlib import Path

from . import graph

DEMO_KEY = "contranexis-federation-demo"   # for the bundled fictional cases only: set a shared secret for real ones
KEY_ENV = "ALIBI_FEDERATION_KEY"
FORMAT = "contranexis-federation-index/1"

# (label, property, kind, strength): what is read from each case and how far it can be trusted
IDENTIFIERS = [
    ("Account", "number", "account", "strong"),
    ("Organization", "reg_no", "company registration", "strong"),
    ("Device", "serial", "device serial", "strong"),
    ("Device", "hostname", "device hostname", "strong"),
    ("Contract", "number", "contract number", "strong"),
    ("Person", "login", "user login", "weak"),
    ("Person", "name", "person name", "weak"),
    ("Organization", "name", "company name", "weak"),
]


def federation_key(key: str | None = None) -> bytes:
    return (key or os.environ.get(KEY_ENV) or DEMO_KEY).encode("utf-8")


def normalise(kind: str, value) -> str:
    """Accounts, registrations, serials and contract numbers compare without spaces, dashes or case
    ('UZ71 TTRB 0000 ...' and 'uz71ttrb0000...' are one account); names compare case-folded."""
    text = str(value or "").strip()
    if kind in ("person name", "company name", "user login"):
        return " ".join(text.casefold().split())
    return re.sub(r"[^0-9A-Z]", "", text.upper())


def fingerprint(key: bytes, kind: str, value: str) -> str:
    return hmac.new(key, f"{kind}\x1f{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def _value(label: str, prop: str, row: dict) -> str | None:
    v = row["p"].get(prop)
    if v is None and label == "Account" and prop == "number":
        v = row["id"].split(":", 1)[-1]          # a ledger account carries its number only in its id
    return v if v not in (None, "") else None


def read_case(path: Path, key: bytes) -> dict:
    """Identifiers of one case file, with what the case says about each entity (read-only)."""
    path = Path(path)
    db = graph.connect(path, read_only=True)
    try:
        entities: dict[str, dict] = {}
        for label, prop, kind, strength in IDENTIFIERS:
            for row in graph.q(db, f"MATCH (n:{label}) RETURN n.id AS id, properties(n) AS p"):
                value = _value(label, prop, row)
                if value is None:
                    continue
                norm = normalise(kind, value)
                if not norm:
                    continue
                e = entities.setdefault(row["id"], {"id": row["id"], "label": label, "name": row["p"].get("name") or row["id"],
                                                    "identifiers": []})
                e["identifiers"].append({"kind": kind, "strength": strength, "value": str(value),
                                         "fingerprint": fingerprint(key, kind, norm)})
        ids = sorted(entities)
        for r in graph.q(db, """UNWIND $ids AS i MATCH (n {id: i})
                                OPTIONAL MATCH (f:Finding)-[:IMPLICATES]->(n)
                                WITH n, f ORDER BY f.id
                                RETURN n.id AS id, [x IN collect(f) | {id: x.id, rule: x.rule, severity: x.severity,
                                                                       title: x.title}] AS findings""", {"ids": ids}):
            entities[r["id"]]["findings"] = r["findings"]
        for r in graph.q(db, """UNWIND $ids AS i MATCH (n {id: i})
                                OPTIONAL MATCH (n)-[:MENTIONED_IN]->(d:Document)
                                WITH n, d ORDER BY d.id
                                RETURN n.id AS id, collect(d.id) AS docs""", {"ids": ids}):
            entities[r["id"]]["documents"] = r["docs"]
        meta = graph.q(db, "MATCH (d:Document) RETURN count(d) AS docs")[0]
    finally:
        db.close()
    return {"case": path.stem, "path": str(path), "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest()
            if path.is_file() else None, "documents": meta["docs"], "entities": entities}


def export_index(case: dict) -> dict:
    """A shareable index of one case: fingerprints and kinds only, no value, name, id or quote."""
    fps = sorted({(i["fingerprint"], i["kind"], i["strength"])
                  for e in case["entities"].values() for i in e["identifiers"]})
    return {"format": FORMAT, "case": case["case"], "file_sha256": case["file_sha256"],
            "identifiers": [{"fingerprint": f, "kind": k, "strength": s} for f, k, s in fps]}


def _load(source: Path, key: bytes) -> dict:
    source = Path(source)
    if source.suffix == ".json":
        index = json.loads(source.read_text(encoding="utf-8"))
        if index.get("format") != FORMAT:
            raise ValueError(f"{source}: not a federation index ({FORMAT})")
        # an index from elsewhere: fingerprints only, one opaque entity per identifier
        entities = {f"{index['case']}#{n}": {"id": None, "label": None, "name": None, "findings": [], "documents": [],
                                              "identifiers": [dict(i, value=None)]}
                    for n, i in enumerate(index["identifiers"])}
        return {"case": index["case"], "path": str(source), "file_sha256": index.get("file_sha256"),
                "documents": None, "entities": entities, "index_only": True}
    return read_case(source, key)


def federate(sources: list[Path], key: str | None = None) -> dict:
    """Identifiers shared by two or more cases, strong ones as matches, weak ones as leads to check."""
    k = federation_key(key)
    cases = [_load(s, k) for s in sources]
    names = [c["case"] for c in cases]
    if len(set(names)) != len(names):
        raise ValueError("two sources have the same case name; rename one file")
    by_fp: dict[str, dict] = {}
    for c in cases:
        for e in c["entities"].values():
            for i in e["identifiers"]:
                slot = by_fp.setdefault(i["fingerprint"], {"kind": i["kind"], "strength": i["strength"], "cases": {}})
                slot["cases"].setdefault(c["case"], []).append({
                    "entity": e["id"], "label": e["label"], "name": e["name"], "value": i["value"],
                    "findings": e.get("findings", []), "documents": e.get("documents", [])})
    shared = {fp: s for fp, s in by_fp.items() if len(s["cases"]) > 1}
    # an entity pair already linked by a strong identifier needs no weak lead
    linked = {(cn, x["entity"]) for s in shared.values() if s["strength"] == "strong"
              for cn, xs in s["cases"].items() for x in xs}
    matches, leads = [], []
    for fp, s in sorted(shared.items(), key=lambda kv: (kv[1]["kind"], kv[0])):
        item = {"fingerprint": fp, "kind": s["kind"], "strength": s["strength"],
                "cases": [{"case": cn, **x} for cn in sorted(s["cases"]) for x in s["cases"][cn]]}
        item["implicated_in"] = sorted({cn for cn, xs in s["cases"].items() for x in xs if x["findings"]})
        if s["strength"] == "strong":
            matches.append(item)
        elif not all((cn, x["entity"]) in linked for cn, xs in s["cases"].items() for x in xs):
            item["note"] = ("the same name or login in two cases is not the same person or company: "
                            "check a strong identifier before linking them")
            leads.append(item)
    matches.sort(key=lambda m: (-len(m["implicated_in"]), m["kind"], m["fingerprint"]))
    pairs = {}
    for m in matches:
        cs = sorted({c["case"] for c in m["cases"]})
        for a in range(len(cs)):
            for b in range(a + 1, len(cs)):
                pairs[(cs[a], cs[b])] = pairs.get((cs[a], cs[b]), 0) + 1
    return {"key": "demo key (set --key or " + KEY_ENV + " for real cases)" if k == DEMO_KEY.encode() else "custom key",
            "cases": [{"case": c["case"], "path": c["path"], "file_sha256": c["file_sha256"], "documents": c["documents"],
                       "identifiers": sum(len(e["identifiers"]) for e in c["entities"].values()),
                       "index_only": bool(c.get("index_only"))} for c in cases],
            "matches": matches, "leads": leads,
            "case_pairs": [{"cases": list(p), "shared_strong_identifiers": n} for p, n in sorted(pairs.items())]}


def write_graph(result: dict, cases: list[dict], out: Path) -> dict:
    """The federation as its own Relate graph: cases, their entities and the fingerprints they share.
    Raw identifier values are not written; names are, for the investigator's own machine."""
    out = Path(out)
    if out.exists():
        raise FileExistsError(f"{out} exists: choose a new file for the federation graph")
    db = graph.connect(out)
    try:
        for stmt in ("CREATE CONSTRAINT case_id IF NOT EXISTS FOR (n:Case) REQUIRE n.id IS UNIQUE",
                     "CREATE CONSTRAINT identifier_fp IF NOT EXISTS FOR (n:Identifier) REQUIRE n.fingerprint IS UNIQUE"):
            db.execute(stmt)
        for c in cases:
            db.execute("MERGE (c:Case {id: $id}) SET c.path = $path, c.file_sha256 = $sha, c.documents = $docs",
                       {"id": c["case"], "path": c["path"], "sha": c["file_sha256"], "docs": c["documents"]})
            rows = [{"key": f"{c['case']}|{eid}", "entity": e["id"], "label": e["label"], "name": e["name"],
                     "rules": sorted({f["rule"] for f in e.get("findings", [])}),
                     "findings": [f["title"] for f in e.get("findings", [])],
                     "documents": e.get("documents", []),
                     "ids": [{"fp": i["fingerprint"], "kind": i["kind"], "strength": i["strength"]} for i in e["identifiers"]]}
                    for eid, e in c["entities"].items()]
            db.execute("""UNWIND $rows AS r
                          MATCH (c:Case {id: $case})
                          MERGE (e:CaseEntity {key: r.key})
                          SET e.entity = r.entity, e.label = r.label, e.name = r.name, e.rules = r.rules,
                              e.findings = r.findings, e.documents = r.documents
                          MERGE (c)-[:CONTAINS]->(e)
                          WITH e, r UNWIND r.ids AS i
                          MERGE (x:Identifier {fingerprint: i.fp}) SET x.kind = i.kind, x.strength = i.strength
                          MERGE (e)-[:HAS_IDENTIFIER]->(x)""", {"rows": rows, "case": c["case"]})
        stats = graph.q(db, """MATCH (x:Identifier) WITH x, COUNT { (:CaseEntity)-[:HAS_IDENTIFIER]->(x) } AS n
                               RETURN count(x) AS identifiers, sum(CASE WHEN n > 1 THEN 1 ELSE 0 END) AS shared""")[0]
    finally:
        db.close()
    return {"graph": str(out), **stats}


SHARED_QUERY = """MATCH (c1:Case)-[:CONTAINS]->(e1:CaseEntity)-[:HAS_IDENTIFIER]->(x:Identifier {strength: 'strong'})
                        <-[:HAS_IDENTIFIER]-(e2:CaseEntity)<-[:CONTAINS]-(c2:Case)
WHERE c1.id < c2.id
RETURN x.kind AS kind, c1.id AS case_a, e1.name AS in_a, e1.rules AS rules_a,
       c2.id AS case_b, e2.name AS in_b, e2.rules AS rules_b
ORDER BY size(e1.rules) + size(e2.rules) DESC, kind"""
