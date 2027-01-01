# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Build case.rl from a folder of documents.

--source llm           local LLM, results cached in data/extracted/
--source cache         only the cache, no LLM calls
--source ground_truth  reference extraction data/ground_truth.json
--source structured_ledger  explicit ALIBI-LEDGER/1 booked transfers, no model or cache
--source structured_csv     booked-payment CSV/TSV with exact source rows
--source auto               strict adapters first, then verified cache or configured LLM
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import time
from datetime import datetime
from pathlib import Path

from . import audit, graph
from .structured import EXACT_SOURCES, LABELS, ROW_ORIGINS, check_exact, read_exact, signatures
from .documents import SUFFIXES, page_starts, parser_for, read_document
from .extract import (CACHE_META, PROMPT_SHA256, Registry, cached_extraction, extract_document, load_raw_cache, normalise,
                      save_raw_cache, text_sha256, validate_normalised)
from .llm import LLM
from .schema import DEFAULT_TZ
from .settings import CaseSettings, from_db, settings_for, store

ROOT = Path(__file__).resolve().parent.parent


def load_gazetteer(path: Path | None = None) -> dict:
    return json.loads((path or ROOT / "config" / "gazetteer.json").read_text(encoding="utf-8"))


REFERENCE_FILES = ["ground_truth.json", "ground_truth_extra.json"]


def load_reference(doc_id: str) -> dict | None:
    """Stored reference extraction for a document, or None."""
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
            "page_starts": page_starts(path),
            "model": meta.get("model"), "prompt_sha256": meta.get("prompt_sha256"),
            "extracted_at": meta.get("extracted_at")}


REFERENCE_DIRS = ["case_files", "demo_upload"]


def reference_for(doc_id: str, text: str) -> tuple[dict | None, str]:
    """The reference extraction, but only for the exact file it was written for: an uploaded file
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


def seed_registry(reg: Registry, gaz: dict, zone: str = DEFAULT_TZ) -> None:
    """What a case knows before its first document: its places, their time zones and its own time zone."""
    reg.zone, reg.places = zone, {k: v for k, v in (gaz.get("timezones") or {}).items() if not k.startswith("_")}
    for l in gaz["locations"]:
        reg.add({"id": l["id"], "type": "Location", "name": l["name"], "aliases": l.get("aliases", [])})


def _doc_record(doc_id: str, text: str, norm: dict, origin: str, prov: dict) -> dict:
    """What the audit trail keeps about a document written into the case."""
    items = norm["events"] + norm["relations"]
    return {"id": doc_id, "sha256": hashlib.sha256(text.encode()).hexdigest(), "file_sha256": prov.get("file_sha256"),
            "extraction": origin, "model": prov.get("model"), "prompt_sha256": prov.get("prompt_sha256"),
            "admitted": sum(1 for x in items if x["admissible"]), "held": sum(1 for x in items if not x["admissible"]) + len(norm["held"])}


def building_path(out: Path) -> Path:
    """Where a fresh build is written before it replaces `out`: case.rl -> case.building.rl (Relate
    stores a path that does not end in .rl as a folder)."""
    return out.with_name(out.stem + ".building" + out.suffix)


def _discard(p: Path) -> None:
    if p.is_dir():
        shutil.rmtree(p)
    elif p.exists():
        p.unlink()


def _publish(new: Path, out: Path) -> None:
    """Put a complete case file in the place of `out`: one rename within the same folder."""
    try:
        if out.is_dir():                    # a case stored as a folder cannot be replaced by a rename
            shutil.rmtree(out)
        os.replace(new, out)
    except PermissionError as e:            # Windows: the file is open in another program
        raise RuntimeError(f"{out} is in use by another program (the app?) and was not replaced; the "
                           "previous case is unchanged. Close it and build again (extractions are cached).") from e


def build(case_dir: Path, out: Path, source: str = "ground_truth", cache_dir: Path | None = None,
          ground_truth: Path | None = None, llm: LLM | None = None, log=print, fresh: bool = True, *, observe=None, acceleration=None, require_structured: bool = False,
          settings: CaseSettings | None = None) -> dict:
    """`settings`: the time zone, places and rule thresholds of the case; without them, case_settings.json in
    `case_dir`, else those of the bundled demo case (alibi/settings.py)."""
    if require_structured and source not in {"structured_ledger", "structured_csv", "auto"}:
        raise ValueError("require_structured needs a structured or auto source")
    if source not in {"ground_truth", "cache", "llm", "structured_ledger", "structured_csv", "auto"}:
        raise ValueError(f"Unsupported extraction source: {source}")
    if source in {"structured_ledger", "structured_csv", "auto"} and (not fresh or out.resolve() == (ROOT / "case.rl").resolve()):
        raise ValueError("Structured or auto mode requires a fresh, separate case output")
    cache_dir = cache_dir or ROOT / "data" / "extracted"
    gt = json.loads((ground_truth or ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8")) \
        if source == "ground_truth" else None
    settings = settings or settings_for(case_dir)
    if settings.source != "default":
        log(f"  settings: {settings.source} (time zone {settings.timezone}, {len(settings.locations)} places, "
            f"{len(settings.rules)} rules with other thresholds)")
    gaz = settings.gazetteer
    registry = Registry()
    seed_registry(registry, gaz, settings.timezone)

    docs = sorted(p for p in case_dir.iterdir() if p.suffix.lower() in SUFFIXES)
    if not docs:
        raise SystemExit(f"No documents found in {case_dir}")

    # 1. extract + normalise
    started = time.perf_counter()
    normalised: list[tuple[Path, str, dict, str, dict]] = []
    texts: dict[str, str] = {}
    warnings_total, ungrounded, held = 0, 0, 0
    seen: dict[str, str] = {}
    duplicates = []
    ledger_signatures = set()
    if source in {"structured_ledger", "structured_csv", "auto"} and len({p.stem for p in docs}) != len(docs):
        raise ValueError("Structured or auto documents must have unique file stems")
    prepared = acceleration.prepare(docs) if acceleration is not None else ((p, read_document(p)) for p in docs)
    for path, text in prepared:
        doc_id = path.stem
        sha = hashlib.sha256(text.encode()).hexdigest()
        if sha in seen:
            duplicates.append({"id": doc_id, "same_as": seen[sha]})
            log(f"  = {doc_id}: same content as {seen[sha]}, not added")
            continue
        seen[sha] = doc_id
        texts[doc_id] = text
        t0 = time.time()
        exact = read_exact(path, text, source, parse_ledger=acceleration.parse_ledger if acceleration is not None else None,
                           zone=settings.timezone) if source in EXACT_SOURCES else None
        if require_structured and exact is None:
            raise ValueError(f"{doc_id}: not read by a deterministic adapter; model and cache not contacted")
        origin = {"ground_truth": "reference", "cache": "cache"}.get(source, "cache")
        if exact is not None:
            origin, raw = exact
            for signature in signatures(raw, settings.timezone) if origin in ROW_ORIGINS else ():
                if signature in ledger_signatures:
                    raise ValueError("Repeated transfer across ledger documents; reconciliation required")
                ledger_signatures.add(signature)
        elif source == "ground_truth":
            raw, why = (gt.get(doc_id), "no ground-truth entry") if ground_truth else reference_for(doc_id, text)
            if raw is None:
                log(f"  ! {doc_id}: {why}, skipped")
                continue
        elif source == "cache":
            raw, status = cached_extraction(cache_dir, doc_id, text)
            if status == "outdated":
                log(f"  ! {doc_id}: cached extraction made with another version of the instructions")
            if raw is None:
                raise SystemExit(f"No usable cached extraction for {doc_id} ({status}); run with --source llm first")
        else:
            llm = llm or LLM()
            raw, status = cached_extraction(cache_dir, doc_id, text, llm.cfg.model)
            if raw is None or status == "outdated" or (source == "auto" and status != "verified"):
                if status == "outdated":
                    log(f"  ~ {doc_id}: cached extraction made by another model or with other instructions; reading it again")
                raw, origin = extract_document(llm, path, registry, gaz, text), "llm:" + llm.cfg.model
                raw = save_raw_cache(cache_dir, doc_id, raw, text, run_meta(llm))
        norm = normalise(raw, doc_id, text, registry, exact=exact is not None)
        validate_normalised(norm)
        if exact is not None:
            check_exact(origin, raw, norm)
        ug = sum(1 for e in norm["events"] if not e["grounded"]) + sum(1 for r in norm["relations"] if not r["grounded"])
        hq = sum(1 for x in norm["events"] + norm["relations"] if not x["admissible"]) + len(norm["held"])
        warnings_total += len(norm["warnings"])
        ungrounded += ug
        held += hq
        normalised.append((path, doc_id, norm, origin, provenance(path, raw)))
        log(f"  - {doc_id}: {len(norm['entities'])} entities, {len(norm['relations'])} relations, "
            f"{len(norm['events'])} events" + (f", {hq} held for review" if hq else "") +
            (f", {len(norm['warnings'])} warnings" if norm["warnings"] else "") + f" ({time.time() - t0:.1f}s)")
        for w in norm["warnings"]:
            log(f"      warning: {w}")

    if observe is not None:
        observe("extract_normalise", time.perf_counter() - started)
    started = time.perf_counter()

    # 2. write the graph. A fresh build goes into a new file next to `out`, which takes the place of
    #    `out` only when it is complete: a failure leaves the previous case.rl as it was. Writing into
    #    an existing case (fresh=False) is one transaction instead.
    work = building_path(out) if fresh else out
    if fresh:
        _discard(work)                      # left over from a build that was stopped
    try:
        db = graph.connect(work)
        try:
            graph.init_schema(db)
            # Fresh output is private until the final atomic rename. Bound the
            # structured transaction to one document rather than the entire graph.
            # Existing-case imports retain their original all-or-nothing transaction.
            with contextlib.nullcontext() if fresh else graph.transaction(db):
                t_write = time.perf_counter()
                graph.write_locations(db, gaz)
                graph.write_entities(db, registry.entities, batch_accounts=(source in {"structured_ledger", "structured_csv", "auto"}))
                if observe is not None:
                    observe("write_entities", time.perf_counter() - t_write)
                t_write = time.perf_counter()
                for path, doc_id, norm, origin, prov in normalised:
                    with graph.transaction(db) if source in {"structured_ledger", "structured_csv", "auto"} else contextlib.nullcontext():
                        graph.write_document(db, doc_id, path, texts[doc_id], norm, extraction=origin, provenance=prov)
                if observe is not None:
                    observe("write_documents", time.perf_counter() - t_write)
                t_write = time.perf_counter()
                enr = graph.enrich(db)
                if observe is not None:
                    observe("enrichment", time.perf_counter() - t_write)
                store(db, settings)
                audit.append(db, "build", {"source": source, "duplicates": duplicates, "warnings": warnings_total,
                                           "settings": settings.source, "settings_sha256": settings.sha256,
                                           "documents": [_doc_record(doc_id, texts[doc_id], norm, origin, prov)
                                                         for _, doc_id, norm, origin, prov in normalised]})
                graph.mark_schema(db)
                st = graph.stats(db)
        finally:
            db.close()
        if fresh:
            _publish(work, out)
    except BaseException:
        if fresh:
            _discard(work)
        raise
    if observe is not None:
        observe("graph_write_publish", time.perf_counter() - started)
    return {"documents": len(normalised), "enrichment": enr, "stats": st,
            "warnings": warnings_total, "ungrounded": ungrounded, "quarantined": held,
            "duplicates": duplicates,
            "coverage": [{"id": doc_id, "source": origin,
                          "event_candidates": len(norm["events"]),
                          "admitted_events": sum(e["admissible"] for e in norm["events"]),
                          "relation_candidates": len(norm["relations"]),
                          "admitted_relations": sum(r["admissible"] for r in norm["relations"]),
                          "quarantined": sum(not x["admissible"] for x in norm["events"] + norm["relations"]) + len(norm["held"]),
                          "warnings": len(norm["warnings"])}
                         for _, doc_id, norm, origin, _ in normalised]}


# --- add documents to an existing case.rl ---
def registry_from_db(db, gaz: dict, zone: str = DEFAULT_TZ) -> Registry:
    reg = Registry()
    seed_registry(reg, gaz, zone)
    for r in graph.q(db, """
        MATCH (n) WHERE n:Person OR n:Organization OR n:Account OR n:Device OR n:File OR n:Contract
        RETURN n.id AS id, labels(n)[0] AS type, n.name AS name, n.aliases AS aliases"""):
        reg.add({"id": r["id"], "type": r["type"], "name": r["name"] or r["id"], "aliases": r["aliases"] or []})
    for r in graph.q(db, """MATCH (e:Event {kind: 'PAYMENT'})-[:SOURCED_FROM]->(d:Document)
                            WITH e, min(d.id) AS doc
                            RETURN e.id AS id, doc, toString(e.at) AS at, e.precision_min AS prec"""):
        reg.payments[r["id"]] = (r["doc"], r["at"], r["prec"] or 0)
    from .payment_refs import from_text
    for r in graph.q(db, """MATCH (a:Account)<-[:FROM_ACCOUNT]-(e:Event {kind: 'PAYMENT'})-[:TO_ACCOUNT]->(b:Account)
                            MATCH (e)-[s:SOURCED_FROM]->(d:Document) WHERE s.reference IS NOT NULL
                            RETURN e.id AS id, e.kind AS kind, a.id AS from_account, b.id AS to_account, e.amount AS amount,
                                   e.currency AS currency, toString(e.at) AS at, e.precision_min AS precision_min,
                                   d.id AS doc, s.reference AS reference ORDER BY d.id"""):
        reg.remember_payment(r["id"], r, r["doc"], from_text(r["reference"]))
    from .money_checks import acct_key
    for r in graph.q(db, "MATCH (h)-[r:HOLDS]->(a:Account) WHERE r.admissible = true RETURN h.id AS h, a.id AS a"):
        reg.holders.setdefault(acct_key(r["a"]), set()).add(r["h"])
    return reg


def _booked_transfers(db, transfers: list[dict], day_of, doc_id: str) -> set:
    """Signatures of the given transfers that other structured ledgers already booked in the case (the
    check `build` makes across its ledgers; a new version of `doc_id` replaces its own transfers).
    Looked up per account pair, so the cost follows the new rows, not the size of the case."""
    pairs = sorted({(t["from_account"], t["to_account"]) for t in transfers})
    rows = graph.q(db, """UNWIND $pairs AS pair
                          MATCH (a:Account {id: pair[0]})<-[:FROM_ACCOUNT]-(e:Event {kind: 'PAYMENT'})-[:TO_ACCOUNT]->(b:Account {id: pair[1]})
                          WHERE EXISTS { (e)-[:SOURCED_FROM]->(d:Document) WHERE d.extraction IN $origins AND d.id <> $doc }
                          RETURN DISTINCT a.id AS a, b.id AS b, e.amount AS amount, e.currency AS currency,
                                 toString(e.at) AS at""",
                   {"pairs": [list(p) for p in pairs], "origins": list(ROW_ORIGINS), "doc": doc_id})
    return {(r["a"], r["b"], r["amount"], r["currency"], day_of(r["at"])) for r in rows}


def backup_case(case: Path) -> Path:
    """Keep the case file as it is now next to it: case.rl -> case.backup.rl (Relate opens only *.rl). The old
    copy is replaced only when the new one is complete, so there is always one whole copy."""
    case = Path(case)
    copy = case.with_name(f"{case.stem}.backup{case.suffix}")
    part = copy.with_name(copy.name + ".part")
    shutil.copy2(case, part)
    os.replace(part, copy)
    return copy


def ingest_new(case_path: Path, files: list[Path], llm: LLM | None = None, allow_reference: bool = True,
               cache_dir: Path | None = None, log=print, *, acceleration=None, reactive: bool = False) -> dict:
    """Add new documents to the graph, re-run rules, return only new findings.

    All or nothing: every file is read, extracted and checked first, with nothing written to the case;
    then the documents, the audit entry, the rule run and the findings are written in one transaction.
    A file that cannot be read or extracted, or a failure while writing, leaves the case as it was
    (a model's output is still kept in the extraction cache, so a retry need not ask the model again).

    A ledger, a payment CSV or a bank message is parsed as `build` parses it, with no model; a transfer already booked in
    the case or repeated across the new ledgers stops the import. With reactive=True only what the new
    documents can change is re-derived and re-checked (alibi/reactive.py); the findings are the ones the
    full re-run gives, and anything the reactive reasoning does not cover takes the full path."""
    from .rules import run_rules, write_findings
    from . import reactive as reactive_engine
    from .extract import case_day
    from .structured_ledger import ORIGIN as LEDGER_ORIGIN
    from .schema import label_for_id
    cache_dir = cache_dir or ROOT / "data" / "extracted"
    db = graph.connect(case_path)
    try:
        graph.require_known_schema(db)
        settings = from_db(db)              # the values the case was built with, not today's files
    except (ValueError, graph.NewerCase):
        db.close()
        raise
    gaz, zone = settings.gazetteer, settings.timezone
    report = {"documents": [], "skipped": [], "duplicates": [], "replaced": [], "new_findings": [], "total_findings": 0}
    try:
        registry = registry_from_db(db, gaz, zone)
        known = {r["id"]: r["sha"] for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.sha256 AS sha")}
        by_sha = {sha: i for i, sha in known.items()}
        llm_up = llm is not None and llm.available()
        ready: list[tuple[Path, str, str, dict, str, dict, bool]] = []
        ledger_seen: set = set()           # signatures of transfers booked in the case or earlier in this import
        # 1. read and check every file; nothing is written to the case yet
        paths = [Path(p) for p in files]
        prepared = acceleration.prepare(paths) if acceleration is not None else ((p, read_document(p)) for p in paths)
        for path, text in prepared:
            doc_id = path.stem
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
            exact = read_exact(path, text, parse_ledger=acceleration.parse_ledger if acceleration is not None else None, zone=zone)
            if exact is not None:
                # a format with an exact reader is parsed, not read by a model: the path `build` takes
                origin, raw = exact
                if origin in ROW_ORIGINS:
                    ledger_seen |= _booked_transfers(db, raw["events"], lambda at: case_day(at, zone), doc_id)
                    for signature in signatures(raw, zone):
                        if signature in ledger_seen:
                            raise ValueError(f"{doc_id}: transfer {signature} is already booked; reconciliation required")
                        ledger_seen.add(signature)
                norm = normalise(raw, doc_id, text, registry, exact=True)
                validate_normalised(norm)
                check_exact(origin, raw, norm)
                ready.append((path, doc_id, text, norm, origin, raw, doc_id in known))
                known[doc_id], by_sha[sha] = sha, doc_id
                continue
            # where the facts come from, in order: an earlier extraction of exactly this text; the local
            # model; an older cache entry with no record of its text (only without a model); the
            # reference, only for the exact file it was made for
            cached, status = cached_extraction(cache_dir, doc_id, text, llm.cfg.model if llm_up else None)
            raw, source, why = (cached, "cache", "") if status == "verified" else (None, "", "")
            if status == "stale":
                why = "the cached extraction was made from another version of this file"
                log(f"  ! {doc_id}: {why}, not used")
            if raw is None and llm_up:
                raw, source = extract_document(llm, path, registry, gaz, text), "llm:" + llm.cfg.model
                raw = save_raw_cache(cache_dir, doc_id, raw, text, run_meta(llm))
            if raw is None and status == "unverified":
                raw, source = cached, "cache"
                log(f"  ! {doc_id}: cached extraction without a record of the text it was made from")
            if raw is None and status == "outdated":
                raw, source = cached, "cache"
                log(f"  ! {doc_id}: no model is running; the cached extraction was made with other instructions")
            if raw is None and allow_reference:
                raw, why_not = reference_for(doc_id, text)
                source, why = "reference", why or why_not
            if raw is None:
                raise RuntimeError(f"{doc_id}: no local LLM reachable and no usable extraction"
                                   + (f" ({why})" if why else ""))
            norm = normalise(raw, doc_id, text, registry)
            validate_normalised(norm)
            ready.append((path, doc_id, text, norm, source, raw, doc_id in known))
            known[doc_id], by_sha[sha] = sha, doc_id

        # 2. write everything in one transaction: the whole import lands, or none of it
        written: list[dict] = []
        with graph.transaction(db):
            mentioned = {e["id"] for r in ready for e in r[3]["entities"]}
            before = reactive_engine.snapshot(db, mentioned) if reactive else {}
            for path, doc_id, text, norm, source, raw, replaces in ready:
                if replaces:
                    # a new version of a document already in the case: its old facts must not stay behind
                    old = graph.forget_document(db, doc_id)
                    report["replaced"].append({"id": doc_id, **old})
                    log(f"  ~ {doc_id}: changed since it was added; {old['events']} old events, "
                        f"{old['relations']} relations and {old['quarantine']} held items replaced")
                graph.write_entities(db, {e["id"]: registry.entities[e["id"]] for e in norm["entities"]},
                                     batch_accounts=source == LEDGER_ORIGIN)
                prov = provenance(path, raw)
                graph.write_document(db, doc_id, path, text, norm, extraction=source, provenance=prov)
                written.append(_doc_record(doc_id, text, norm, source, prov))
                ug = sum(1 for e in norm["events"] if not e["grounded"])
                hq = sum(1 for x in norm["events"] + norm["relations"] if not x["admissible"]) + len(norm["held"])
                report["documents"].append({"id": doc_id, "source": source, "events": len(norm["events"]),
                                            "entities": len(norm["entities"]), "ungrounded": ug, "quarantined": hq})
                label = {"reference": "stored reference extraction - NOT a live AI run",
                         "cache": "cached extraction from an earlier run",
                         **LABELS}.get(
                             source, "read now by the local AI, " + source[4:])
                log(f"  + {doc_id} [{label}]: {sum(e['admissible'] for e in norm['events'])} events added"
                    + (f", {hq} held for review" if hq else ""))
            why_full, d = None, None
            if reactive:
                relations = [{"type": r["type"], "a": r["from"], "b": r["to"]} for x in ready for r in x[3]["relations"]
                             if r["admissible"] and label_for_id(r["from"]) and label_for_id(r["to"])]
                d = reactive_engine.delta(db, [x[1] for x in ready], before, relations)
                why_full = reactive_engine.full_path_reason(db, d, report["replaced"])
            started = time.perf_counter()
            if reactive and why_full is None:
                enriched = reactive_engine.enrich_local(db, d)
            else:
                enriched = graph.enrich(db)
            enrich_seconds = round(time.perf_counter() - started, 4)
            audit.append(db, "import", {"documents": written, "replaced": report["replaced"],
                                        "skipped": report["skipped"], "duplicates": report["duplicates"]})
            if reactive and why_full is None:
                findings, info = reactive_engine.run(db, d)
                info["enrich"] = enriched
            else:
                started = time.perf_counter()
                findings = run_rules(db)
                info = {"mode": "full", "rule_seconds": round(time.perf_counter() - started, 4)}
                if reactive:
                    info["reason"] = why_full
            info["enrich_seconds"] = enrich_seconds
            new_ids = set(write_findings(db, findings))
            report["rule_check"] = info
            if reactive:
                reactive_engine.record(db, info)
                log(f"  reactive check: {info['mode']}"
                    + (f" ({info['reason']})" if info.get("reason") else
                       f", {len(info.get('rules_run', []))} rule queries run, {len(info.get('rules_reused', []))} reused"))
            report["new_findings"] = [f for f in findings if f["id"] in new_ids]
            report["total_findings"] = len(findings)
            if report["documents"]:
                # saved in case.rl so NEW markers survive a reload
                graph.mark_schema(db)
                db.execute("MERGE (m:CaseMeta {id: 'meta'}) SET m.last_ingest_at = datetime($now), "
                           "m.last_ingest_docs = $docs, m.last_new_findings = $ids",
                           {"now": datetime.now().astimezone().isoformat(timespec="seconds"),
                            "docs": [d["id"] for d in report["documents"]], "ids": sorted(new_ids)})
    except Exception:
        log("  ! the import stopped; nothing was added to the case")
        raise
    finally:
        db.close()
    return report
