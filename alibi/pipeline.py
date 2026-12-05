"""Build case.rl from a folder of documents.

Sources of raw extractions (per document):
  --source llm           call the local LLM, cache raw JSON in data/extracted/<doc>.json
  --source cache         only use data/extracted/ (no LLM calls; fails on missing docs)
  --source ground_truth  use the hand-labelled reference in data/ground_truth.json
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from datetime import datetime
from pathlib import Path

from . import graph
from .extract import Registry, extract_document, load_raw_cache, normalise, save_raw_cache
from .llm import LLM

ROOT = Path(__file__).resolve().parent.parent


def load_gazetteer(path: Path | None = None) -> dict:
    return json.loads((path or ROOT / "config" / "gazetteer.json").read_text(encoding="utf-8"))


REFERENCE_FILES = ["ground_truth.json", "ground_truth_extra.json"]


def load_reference(doc_id: str) -> dict | None:
    """Hand-labelled extraction for a document, if one exists (used without an LLM and by tests)."""
    for name in REFERENCE_FILES:
        p = ROOT / "data" / name
        if p.exists():
            ref = json.loads(p.read_text(encoding="utf-8")).get(doc_id)
            if ref is not None:
                return ref
    return None


def seed_registry(reg: Registry, gaz: dict) -> None:
    for l in gaz["locations"]:
        reg.add({"id": l["id"], "type": "Location", "name": l["name"], "aliases": l.get("aliases", [])})


def build(case_dir: Path, out: Path, source: str = "ground_truth", cache_dir: Path | None = None,
          ground_truth: Path | None = None, llm: LLM | None = None, log=print, fresh: bool = True) -> dict:
    cache_dir = cache_dir or ROOT / "data" / "extracted"
    gt = json.loads((ground_truth or ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8")) \
        if source == "ground_truth" else None
    gaz = load_gazetteer()
    registry = Registry()
    seed_registry(registry, gaz)

    docs = sorted(p for p in case_dir.iterdir() if p.suffix.lower() in (".txt", ".md", ".log", ".csv", ".eml"))
    if not docs:
        raise SystemExit(f"No documents found in {case_dir}")

    # ---- 1. extract (LLM or cache) + normalise ------------------------------------------
    normalised: list[tuple[Path, str, dict]] = []
    warnings_total, ungrounded = 0, 0
    for path in docs:
        doc_id = path.stem
        text = path.read_text(encoding="utf-8")
        t0 = time.time()
        if source == "ground_truth":
            raw = gt.get(doc_id) if ground_truth else load_reference(doc_id)
            if raw is None:
                log(f"  ! {doc_id}: no ground-truth entry, skipped")
                continue
        elif source == "cache":
            raw = load_raw_cache(cache_dir, doc_id)
            if raw is None:
                raise SystemExit(f"No cached extraction for {doc_id}; run with --source llm first")
        else:
            raw = load_raw_cache(cache_dir, doc_id)
            if raw is None:
                raw = extract_document(llm or LLM(), path, registry, gaz)
                save_raw_cache(cache_dir, doc_id, raw)
        norm = normalise(raw, doc_id, text, registry)
        ug = sum(1 for e in norm["events"] if not e["grounded"]) + sum(1 for r in norm["relations"] if not r["grounded"])
        warnings_total += len(norm["warnings"])
        ungrounded += ug
        normalised.append((path, doc_id, norm))
        log(f"  - {doc_id}: {len(norm['entities'])} entities, {len(norm['relations'])} relations, "
            f"{len(norm['events'])} events" + (f", {ug} UNGROUNDED" if ug else "") +
            (f", {len(norm['warnings'])} warnings" if norm["warnings"] else "") + f" ({time.time() - t0:.1f}s)")
        for w in norm["warnings"]:
            log(f"      warning: {w}")

    # ---- 2. write graph --------------------------------------------------------------------
    if fresh and out.exists():
        shutil.rmtree(out) if out.is_dir() else out.unlink()
    db = graph.connect(out)
    try:
        graph.init_schema(db)
        graph.write_locations(db, gaz)
        graph.write_entities(db, registry.entities)
        for path, doc_id, norm in normalised:
            graph.write_document(db, doc_id, path, path.read_text(encoding="utf-8"), norm)
        enr = graph.enrich(db)
        st = graph.stats(db)
    finally:
        db.close()
    return {"documents": len(normalised), "enrichment": enr, "stats": st,
            "warnings": warnings_total, "ungrounded": ungrounded}


# --------------------------------------------------------------------------------------
# Incremental: add documents to an existing case.rl
# --------------------------------------------------------------------------------------
def registry_from_db(db, gaz: dict) -> Registry:
    reg = Registry()
    seed_registry(reg, gaz)
    for r in graph.q(db, """
        MATCH (n) WHERE n:Person OR n:Organization OR n:Account OR n:Device OR n:File OR n:Contract
        RETURN n.id AS id, labels(n)[0] AS type, n.name AS name, n.aliases AS aliases"""):
        reg.add({"id": r["id"], "type": r["type"], "name": r["name"] or r["id"], "aliases": r["aliases"] or []})
    return reg


def ingest_new(case_path: Path, files: list[Path], llm: LLM | None = None, allow_reference: bool = True,
               cache_dir: Path | None = None, log=print) -> dict:
    """Extract new documents (local LLM, else cached or reference extraction), merge them into the existing
    case graph, re-run all rules and return the findings that did not exist before."""
    from .rules import run_rules, write_findings
    cache_dir = cache_dir or ROOT / "data" / "extracted"
    gaz = load_gazetteer()
    db = graph.connect(case_path)
    report = {"documents": [], "skipped": [], "new_findings": [], "total_findings": 0}
    try:
        registry = registry_from_db(db, gaz)
        known = {r["id"]: r["sha"] for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.sha256 AS sha")}
        llm_up = llm is not None and llm.available()
        for path in files:
            path = Path(path)
            doc_id, text = path.stem, path.read_text(encoding="utf-8", errors="replace")
            if known.get(doc_id) == hashlib.sha256(text.encode()).hexdigest():
                report["skipped"].append(doc_id)
                log(f"  = {doc_id}: already in the case, unchanged")
                continue
            raw, source = load_raw_cache(cache_dir, doc_id), "cache"
            if raw is None and llm_up:
                raw, source = extract_document(llm, path, registry, gaz), "llm:" + llm.cfg.model
                save_raw_cache(cache_dir, doc_id, raw)
            if raw is None and allow_reference:
                raw, source = load_reference(doc_id), "reference"
            if raw is None:
                raise RuntimeError(f"{doc_id}: no local LLM reachable and no cached/reference extraction")
            norm = normalise(raw, doc_id, text, registry)
            graph.write_entities(db, {e["id"]: registry.entities[e["id"]] for e in norm["entities"]})
            graph.write_document(db, doc_id, path, text, norm)
            ug = sum(1 for e in norm["events"] if not e["grounded"])
            report["documents"].append({"id": doc_id, "source": source, "events": len(norm["events"]),
                                        "entities": len(norm["entities"]), "ungrounded": ug})
            log(f"  + {doc_id} [{source}]: {len(norm['events'])} events, {len(norm['entities'])} entities"
                + (f", {ug} UNGROUNDED" if ug else ""))
        graph.enrich(db)
        findings = run_rules(db)
        new_ids = set(write_findings(db, findings))
        report["new_findings"] = [f for f in findings if f["id"] in new_ids]
        report["total_findings"] = len(findings)
        if report["documents"]:
            # remember the last ingest in the case file itself, so NEW markers survive a reload
            db.execute("MERGE (m:CaseMeta {id: 'meta'}) SET m.last_ingest_at = datetime($now), m.last_ingest_docs = $docs, "
                       "m.last_new_findings = $ids",
                       {"now": datetime.now().astimezone().isoformat(timespec="seconds"), "docs": [d["id"] for d in report["documents"]], "ids": sorted(new_ids)})
    finally:
        db.close()
    return report
