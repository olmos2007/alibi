"""Build case.rl from a folder of documents.

--source llm           local LLM, results cached in data/extracted/
--source cache         only the cache, no LLM calls
--source ground_truth  reference extraction data/ground_truth.json
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from datetime import datetime
from pathlib import Path

from . import audit, graph
from .documents import SUFFIXES, parser_for, read_document
from .extract import (CACHE_META, PROMPT_SHA256, Registry, cached_extraction, extract_document, load_raw_cache, normalise,
                      save_raw_cache, text_sha256, validate_normalised)
from .llm import LLM

ROOT = Path(__file__).resolve().parent.parent


def load_gazetteer(path: Path | None = None) -> dict:
    return json.loads((path or ROOT / "config" / "gazetteer.json").read_text(encoding="utf-8"))


REFERENCE_FILES = ["ground_truth.json", "ground_truth_extra.json"]


def load_reference(doc_id: str) -> dict | None:
    """Hand-labelled extraction for a document, or None."""
    for name in REFERENCE_FILES:
        p = ROOT / "data" / name
        if p.exists():
            ref = json.loads(p.read_text(encoding="utf-8")).get(doc_id)
            if ref is not None:
                return ref
    return None


def run_meta(llm: LLM) -> dict:
    """What a model extraction was made with: stored next to its output, so runs can be compared."""
    c = llm.cfg
    return {"model": c.model, "api": c.flavour, "temperature": c.temperature, "num_ctx": c.num_ctx,
            "prompt_sha256": PROMPT_SHA256, "extracted_at": datetime.now().astimezone().isoformat(timespec="seconds")}


def provenance(path: Path, raw: dict | None) -> dict:
    """SHA-256 of the file's bytes (the text's SHA-256 is d.sha256), the reader that turned it into text,
    and for a model extraction the model, prompt hash and time stored with it."""
    meta = (raw or {}).get(CACHE_META) or {}
    return {"file_sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(), "parser": parser_for(path),
            "model": meta.get("model"), "prompt_sha256": meta.get("prompt_sha256"),
            "extracted_at": meta.get("extracted_at")}


REFERENCE_DIRS = ["case_files", "demo_upload"]


def reference_for(doc_id: str, text: str) -> tuple[dict | None, str]:
    """The hand-labelled extraction, but only for the exact file it was labelled on: an uploaded file
    with the same name and other content gets none. (raw, why_not)."""
    copy = next((p for d in REFERENCE_DIRS for p in sorted((ROOT / d).glob(doc_id + ".*"))
                 if p.stem == doc_id and p.suffix.lower() in SUFFIXES), None)
    if copy is None:
        return None, "no reference extraction for this file name"
    if text_sha256(read_document(copy)) != text_sha256(text):
        return None, f"the reference extraction was made for {portable(copy)}, whose content differs"
    raw = load_reference(doc_id)
    return (raw, "") if raw is not None else (None, "no reference extraction for this file name")


def portable(p: Path) -> str:
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return p.name


def seed_registry(reg: Registry, gaz: dict) -> None:
    for l in gaz["locations"]:
        reg.add({"id": l["id"], "type": "Location", "name": l["name"], "aliases": l.get("aliases", [])})


def _doc_record(doc_id: str, text: str, norm: dict, origin: str, prov: dict) -> dict:
    """What the audit trail keeps about a document written into the case."""
    items = norm["events"] + norm["relations"]
    return {"id": doc_id, "sha256": hashlib.sha256(text.encode()).hexdigest(), "file_sha256": prov.get("file_sha256"),
            "extraction": origin, "model": prov.get("model"), "prompt_sha256": prov.get("prompt_sha256"),
            "admitted": sum(1 for x in items if x["admissible"]), "held": sum(1 for x in items if not x["admissible"]),
            **({"dual": norm["dual"]} if "dual" in norm else {})}


def build(case_dir: Path, out: Path, source: str = "ground_truth", cache_dir: Path | None = None,
          ground_truth: Path | None = None, llm: LLM | None = None, log=print, fresh: bool = True, dual_engine=None) -> dict:
    if source in ("dual", "dual-cache"):
        from .dual_engine import DualEngine, reconcile
        cache_dir = cache_dir or ROOT / "data" / "dual_extracted"
        if source == "dual":
            dual_engine = dual_engine or DualEngine()
    cache_dir = cache_dir or ROOT / "data" / "extracted"
    gt = json.loads((ground_truth or ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8")) \
        if source == "ground_truth" else None
    gaz = load_gazetteer()
    registry = Registry()
    seed_registry(registry, gaz)

    docs = sorted(p for p in case_dir.iterdir() if p.suffix.lower() in SUFFIXES)
    if not docs:
        raise SystemExit(f"No documents found in {case_dir}")

    # 1. extract + normalise
    normalised: list[tuple[Path, str, dict, str, dict]] = []
    texts: dict[str, str] = {}
    warnings_total, ungrounded, held = 0, 0, 0
    seen: dict[str, str] = {}
    duplicates = []
    for path in docs:
        doc_id = path.stem
        text = read_document(path)
        sha = hashlib.sha256(text.encode()).hexdigest()
        if sha in seen:
            duplicates.append({"id": doc_id, "same_as": seen[sha]})
            log(f"  = {doc_id}: same content as {seen[sha]}, not added")
            continue
        seen[sha] = doc_id
        texts[doc_id] = text
        t0 = time.time()
        origin = {"ground_truth": "reference", "cache": "cache"}.get(source, "cache")
        if source == "dual":
            raw, meta = dual_engine.extract(path, registry, gaz, text)
            raw = save_raw_cache(cache_dir, doc_id, raw, text, meta)
            origin = ("deterministic:" + meta["parser_version"] if raw.get("route") == "deterministic"
                      else "anchored:" + meta["model"] if raw.get("route") == "anchored"
                      else "dual:" + meta["model"])
        elif source == "dual-cache":
            raw, status = cached_extraction(cache_dir, doc_id, text)
            if raw is None or status != "verified":
                raise SystemExit(f"No verified dual extraction for {doc_id} ({status})")
            origin = ("deterministic-cache:" + str(raw.get(CACHE_META, {}).get("parser_version", "unknown"))
                      if raw.get("route") == "deterministic"
                      else "anchored-cache:" + str(raw.get(CACHE_META, {}).get("model", "unknown")) if raw.get("route") == "anchored"
                      else "dual-cache:" + str(raw.get(CACHE_META, {}).get("model", "unknown")))
        elif source == "ground_truth":
            raw, why = (gt.get(doc_id), "no ground-truth entry") if ground_truth else reference_for(doc_id, text)
            if raw is None:
                log(f"  ! {doc_id}: {why}, skipped")
                continue
        elif source == "cache":
            raw, status = cached_extraction(cache_dir, doc_id, text)
            if raw is None:
                raise SystemExit(f"No usable cached extraction for {doc_id} ({status}); run with --source llm first")
        else:
            raw, status = cached_extraction(cache_dir, doc_id, text)
            if raw is None:
                llm = llm or LLM()
                raw, origin = extract_document(llm, path, registry, gaz, text), "llm:" + llm.cfg.model
                raw = save_raw_cache(cache_dir, doc_id, raw, text, run_meta(llm))
        norm = (reconcile(raw, doc_id, text, registry) if source in ("dual", "dual-cache")
                else normalise(raw, doc_id, text, registry))
        validate_normalised(norm)
        ug = sum(1 for e in norm["events"] if not e["grounded"]) + sum(1 for r in norm["relations"] if not r["grounded"])
        hq = sum(1 for x in norm["events"] + norm["relations"] if not x["admissible"])
        warnings_total += len(norm["warnings"])
        ungrounded += ug
        held += hq
        normalised.append((path, doc_id, norm, origin, provenance(path, raw)))
        log(f"  - {doc_id}: {len(norm['entities'])} entities, {len(norm['relations'])} relations, "
            f"{len(norm['events'])} events" + (f", {hq} held for review" if hq else "") +
            (f", {len(norm['warnings'])} warnings" if norm["warnings"] else "") + f" ({time.time() - t0:.1f}s)")
        for w in norm["warnings"]:
            log(f"      warning: {w}")

    # 2. write graph
    if fresh and out.exists():
        shutil.rmtree(out) if out.is_dir() else out.unlink()
    db = graph.connect(out)
    try:
        graph.init_schema(db)
        graph.write_locations(db, gaz)
        graph.write_entities(db, registry.entities)
        for path, doc_id, norm, origin, prov in normalised:
            graph.write_document(db, doc_id, path, texts[doc_id], norm, extraction=origin, provenance=prov)
        enr = graph.enrich(db)
        audit.append(db, "build", {"source": source, "duplicates": duplicates, "warnings": warnings_total,
                                   "documents": [_doc_record(doc_id, texts[doc_id], norm, origin, prov)
                                                 for _, doc_id, norm, origin, prov in normalised]})
        st = graph.stats(db)
    finally:
        db.close()
    return {"documents": len(normalised), "enrichment": enr, "stats": st,
            "warnings": warnings_total, "ungrounded": ungrounded, "quarantined": held,
            "duplicates": duplicates,
            **({"dual": {doc_id: norm["dual"] for _, doc_id, norm, _, _ in normalised}}
               if source in ("dual", "dual-cache") else {})}


# --- add documents to an existing case.rl ---
def registry_from_db(db, gaz: dict) -> Registry:
    reg = Registry()
    seed_registry(reg, gaz)
    for r in graph.q(db, """
        MATCH (n) WHERE n:Person OR n:Organization OR n:Account OR n:Device OR n:File OR n:Contract
        RETURN n.id AS id, labels(n)[0] AS type, n.name AS name, n.aliases AS aliases"""):
        reg.add({"id": r["id"], "type": r["type"], "name": r["name"] or r["id"], "aliases": r["aliases"] or []})
    for r in graph.q(db, """MATCH (e:Event {kind: 'PAYMENT'})-[:SOURCED_FROM]->(d:Document)
                            WITH e, min(d.id) AS doc
                            RETURN e.id AS id, doc, toString(e.at) AS at, e.precision_min AS prec"""):
        reg.payments[r["id"]] = (r["doc"], r["at"], r["prec"] or 0)
    from .money_checks import acct_key
    for r in graph.q(db, "MATCH (h)-[r:HOLDS]->(a:Account) WHERE r.admissible = true RETURN h.id AS h, a.id AS a"):
        reg.holders.setdefault(acct_key(r["a"]), set()).add(r["h"])
    return reg


def ingest_new(case_path: Path, files: list[Path], llm: LLM | None = None, allow_reference: bool = True,
               cache_dir: Path | None = None, log=print, dual_engine=None) -> dict:
    """Add new documents to the graph, re-run rules, return only new findings."""
    from .rules import run_rules, write_findings
    if dual_engine is not None:
        from .dual_engine import reconcile
        cache_dir = cache_dir or ROOT / "data" / "dual_extracted"
    cache_dir = cache_dir or ROOT / "data" / "extracted"
    gaz = load_gazetteer()
    db = graph.connect(case_path)
    report = {"documents": [], "skipped": [], "duplicates": [], "replaced": [], "new_findings": [], "total_findings": 0}
    try:
        registry = registry_from_db(db, gaz)
        known = {r["id"]: r["sha"] for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.sha256 AS sha")}
        by_sha = {sha: i for i, sha in known.items()}
        llm_up = llm is not None and llm.available()
        written: list[dict] = []
        for path in files:
            path = Path(path)
            doc_id, text = path.stem, read_document(path)
            sha = hashlib.sha256(text.encode()).hexdigest()
            if known.get(doc_id) == sha:
                report["skipped"].append(doc_id)
                log(f"  = {doc_id}: already in the case, unchanged")
                continue
            if sha in by_sha:
                # a copy is not a second source: it would repeat every fact and every finding
                report["duplicates"].append({"id": doc_id, "same_as": by_sha[sha]})
                log(f"  = {doc_id}: same content as {by_sha[sha]}, not added")
                continue
            # 1. an earlier extraction of exactly this text; 2. the local model; 3. an older cache entry
            # with no record of its text (only without a model); 4. the reference, only for the exact file
            cached, status = (None, "none") if dual_engine is not None else cached_extraction(cache_dir, doc_id, text)
            raw, source, why = (cached, "cache", "") if status == "verified" else (None, "", "")
            if status == "stale":
                why = "the cached extraction was made from another version of this file"
                log(f"  ! {doc_id}: {why}, not used")
            if dual_engine is not None:
                raw, meta = dual_engine.extract(path, registry, gaz, text)
                raw = save_raw_cache(cache_dir, doc_id, raw, text, meta)
                source = ("deterministic:" + meta["parser_version"] if raw.get("route") == "deterministic"
                          else "anchored:" + meta["model"] if raw.get("route") == "anchored"
                          else "dual:" + meta["model"])
            if raw is None and llm_up:
                raw, source = extract_document(llm, path, registry, gaz, text), "llm:" + llm.cfg.model
                raw = save_raw_cache(cache_dir, doc_id, raw, text, run_meta(llm))
            if raw is None and status == "unverified":
                raw, source = cached, "cache"
                log(f"  ! {doc_id}: cached extraction without a record of the text it was made from")
            if raw is None and allow_reference:
                raw, why_not = reference_for(doc_id, text)
                source, why = "reference", why or why_not
            if raw is None:
                raise RuntimeError(f"{doc_id}: no local LLM reachable and no usable extraction"
                                   + (f" ({why})" if why else ""))
            norm = (reconcile(raw, doc_id, text, registry) if dual_engine is not None
                    else normalise(raw, doc_id, text, registry))
            validate_normalised(norm)
            if doc_id in known:
                # a new version of a document already in the case: its old facts must not stay behind
                old = graph.forget_document(db, doc_id)
                report["replaced"].append({"id": doc_id, **old})
                log(f"  ~ {doc_id}: changed since it was added; {old['events']} old events, "
                    f"{old['relations']} relations and {old['quarantine']} held items replaced")
            graph.write_entities(db, {e["id"]: registry.entities[e["id"]] for e in norm["entities"]})
            prov = provenance(path, raw)
            graph.write_document(db, doc_id, path, text, norm, extraction=source, provenance=prov)
            written.append(_doc_record(doc_id, text, norm, source, prov))
            known[doc_id], by_sha[sha] = sha, doc_id
            ug = sum(1 for e in norm["events"] if not e["grounded"])
            hq = sum(1 for x in norm["events"] + norm["relations"] if not x["admissible"])
            report["documents"].append({"id": doc_id, "source": source, "events": len(norm["events"]),
                                        "entities": len(norm["entities"]), "ungrounded": ug, "quarantined": hq,
                                        **({"dual": norm["dual"]} if "dual" in norm else {})})
            label = {"reference": "stored reference extraction - NOT a live AI run",
                     "cache": "cached extraction from an earlier run"}.get(source, source if source.startswith(("dual:", "deterministic:", "anchored:")) else "read now by the local AI, " + source[4:])
            log(f"  + {doc_id} [{label}]: {sum(e['admissible'] for e in norm['events'])} events added"
                + (f", {hq} held for review" if hq else ""))
        graph.enrich(db)
        audit.append(db, "import", {"documents": written, "replaced": report["replaced"], "skipped": report["skipped"],
                                    "duplicates": report["duplicates"]})
        findings = run_rules(db)
        new_ids = set(write_findings(db, findings))
        report["new_findings"] = [f for f in findings if f["id"] in new_ids]
        report["total_findings"] = len(findings)
        if report["documents"]:
            # saved in case.rl so NEW markers survive a reload
            db.execute("MERGE (m:CaseMeta {id: 'meta'}) SET m.last_ingest_at = datetime($now), m.last_ingest_docs = $docs, "
                       "m.last_new_findings = $ids",
                       {"now": datetime.now().astimezone().isoformat(timespec="seconds"), "docs": [d["id"] for d in report["documents"]], "ids": sorted(new_ids)})
    finally:
        db.close()
    return report
