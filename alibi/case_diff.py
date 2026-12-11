"""Read-only comparisons of the evidence graph in two saved Relate cases."""
import difflib
import json
from collections import Counter
from pathlib import Path

from . import graph
from .schema import ENTITY_LABELS


def _key(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def snapshot(path):
    if not Path(path).is_file():
        raise ValueError("Choose an existing case file")
    db = graph.connect(path, read_only=True)
    labels = [*ENTITY_LABELS, "Document", "Event", "Finding"]
    try:
        # Use a single read transaction for both queries.
        db.autocommit = False
        nodes = graph.q(db, "MATCH (n) WHERE labels(n)[0] IN $labels "
                        "RETURN labels(n)[0] AS label, properties(n) AS props", {"labels": labels})
        edges = graph.q(db, "MATCH (a)-[r]->(b) WHERE labels(a)[0] IN $labels AND labels(b)[0] IN $labels "
                        "RETURN labels(a)[0] AS source_type, a.id AS source, type(r) AS relation, "
                        "labels(b)[0] AS target_type, b.id AS target, properties(r) AS attributes", {"labels": labels})
    finally:
        db.close()
    records = {}
    for row in nodes:
        props = row["props"]
        key = (row["label"], props["id"])
        if key in records:
            raise ValueError(f"Ambiguous graph identity: {key}")
        if row["label"] == "Document":
            props.pop("extracted_at", None)
        if row["label"] == "Finding":
            props.pop("first_seen", None)
        records[key] = props
    return records, Counter(map(_key, edges))


def compare(base, target):
    old, before_edges = snapshot(base)
    new, after_edges = snapshot(target)
    changes = []
    for key in sorted(old.keys() | new.keys()):
        before, after = old.get(key), new.get(key)
        if before == after:
            continue
        kind = "added" if before is None else "removed" if after is None else "changed"
        fields = {}
        for field in sorted((before or {}).keys() | (after or {}).keys()):
            values = {side: props[field] for side, props in (("before", before), ("after", after))
                      if props is not None and field in props}
            if len(values) == 2 and values["before"] == values["after"]:
                continue
            if key[0] == "Document" and field == "text":
                lines = [str(values.get(side) or "").splitlines(keepends=True) for side in ("before", "after")]
                fields[field] = {"unified_diff": list(difflib.unified_diff(*lines, fromfile="before", tofile="after"))}
            else:
                fields[field] = values
        changes.append({"type": key[0], "id": key[1], "change": kind, "fields": fields})
    edges = []
    for kind, counts in (("removed", before_edges-after_edges), ("added", after_edges-before_edges)):
        edges.extend({"change": kind, "count": counts[key], **json.loads(key)} for key in sorted(counts))
    return {"nodes": changes, "edges": edges}


def simulate(workspace, baseline, scenario):
    """Both inputs are source ledgers. Both graphs and all findings are disposable."""
    from tempfile import TemporaryDirectory
    from .judge import build_challenge
    with TemporaryDirectory(dir=workspace) as tmp:
        before, _ = build_challenge(Path(tmp), baseline)
        after, _ = build_challenge(Path(tmp), scenario)
        return {"scope": "hypothetical", **compare(before, after)}


def exclude_sources(case_bytes, document_ids):
    """Explore withdrawal of documents from an uploaded, closed case snapshot."""
    from tempfile import TemporaryDirectory
    from .integrity import check
    from .rules import run_rules, write_findings

    with TemporaryDirectory() as tmp:
        base = Path(tmp) / "base.rl"
        scenario = Path(tmp) / "scenario.rl"
        base.write_bytes(case_bytes)
        db = graph.connect(base)
        try:
            if not check(db)["ok"]:
                raise ValueError("Baseline case failed integrity checks")
            ids = {r["id"] for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id")}
            unknown = set(document_ids) - ids
            if unknown:
                raise ValueError("Unknown document IDs: " + ", ".join(sorted(unknown)))
            with graph.transaction(db):
                write_findings(db, run_rules(db))
        finally:
            db.close()
        import shutil
        shutil.copyfile(base, scenario)
        db = graph.connect(scenario)
        try:
            with graph.transaction(db):
                for doc in sorted(set(document_ids)):
                    graph.forget_document(db, doc)
                    db.execute("MATCH (d:Document {id:$doc}) DETACH DELETE d", {"doc":doc})
                graph.enrich(db)
                write_findings(db, run_rules(db))
        finally:
            db.close()
        return {"scope":"hypothetical document withdrawal", **compare(base, scenario)}
