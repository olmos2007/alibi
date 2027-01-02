# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Build case.rl from a folder of documents.

--source code          everything read by code, without a model: bank formats, records, what people say
                       (case_reader.py). What it does not understand is listed for a person
--source auto          the same into a new case file of its own, one transaction per document
--source llm           a local model writes out every document, its output cached in data/extracted/
--source cache         only model output already in the cache
--source ground_truth  reference extraction data/ground_truth.json
--source structured_ledger  explicit ALIBI-LEDGER/1 booked transfers, nothing else
--source structured_csv     booked-payment CSV/TSV with exact source rows, nothing else
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import audit, graph
from .case_reader import CODE, read_case
from .structured import EXACT_SOURCES, LABELS, ROW_ORIGINS, check_exact, read_exact, signatures
from .documents import SUFFIXES, Scan, page_starts, parser_for, read_ahead, read_document, scan_of
from .extract import (CACHE_META, PROMPT_SHA256, Registry, cached_extraction, extract_document, normalise, save_raw_cache,
                      text_sha256, validate_normalised)
from .llm import LLM
from .private import refuse_locked, write_private
from .schema import DEFAULT_TZ
from .settings import CaseSettings, from_db, settings_for, store, zones_of_places

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ("code", "auto", "llm", "cache", "ground_truth", "structured_ledger", "structured_csv")
SEPARATE = {"structured_ledger", "structured_csv", "auto"}      # never into the bundled case or an existing one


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
    reg.zone, reg.places = zone, zones_of_places(gaz["locations"], gaz.get("timezones") or {})
    for l in gaz["locations"]:
        reg.add({"id": l["id"], "type": "Location", "name": l["name"], "aliases": l.get("aliases", [])})


def _doc_record(doc_id: str, text: str, norm: dict, origin: str, prov: dict) -> dict:
    """What the audit trail keeps about a document written into the case. `read_as`: short names and whom they
    were taken to mean; `unread`: lines of statements that no model read."""
    items = norm["events"] + norm["relations"]
    more = {k: norm[k] for k in ("read_as", "unread", "doubts") if norm.get(k)}
    if "scan, read by" in (prov.get("parser") or ""):
        more["parser"] = prov["parser"]                 # which recogniser, and who compared its lines with the page
    return {**more, "id": doc_id, "sha256": hashlib.sha256(text.encode()).hexdigest(), "file_sha256": prov.get("file_sha256"),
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
        elif out.exists():
            shutil.copymode(out, new)       # whoever could read the case can read the new one
        os.replace(new, out)
    except PermissionError as e:            # Windows: the file is open in another program
        raise RuntimeError(f"{out} is in use by another program (the app?) and was not replaced; the "
                           "previous case is unchanged. Close it and build again (extractions are cached).") from e


@dataclass
class CaseFacts:
    """The checked facts of a folder of documents, before anything is written."""
    documents: list[tuple[Path, str, dict, str, dict]]      # (path, id, normalised extraction, origin, provenance)
    registry: Registry
    texts: dict[str, str]
    duplicates: list[dict]
    warnings: int = 0
    ungrounded: int = 0
    held: int = 0


def read_facts(case_dir: Path, source: str, settings: CaseSettings, *, cache_dir: Path | None = None, ground_truth: Path | None = None,
               llm: LLM | None = None, log=print, acceleration=None, require_structured: bool = False) -> CaseFacts:
    """Read and check every document of a folder; nothing is written but a model's output in `cache_dir` ('llm')."""
    cache_dir = cache_dir or ROOT / "data" / "extracted"
    gt = json.loads((ground_truth or ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8")) \
        if source == "ground_truth" else None
    gaz = settings.gazetteer
    registry = Registry()
    seed_registry(registry, gaz, settings.timezone)

    docs = sorted(p for p in case_dir.iterdir() if p.suffix.lower() in SUFFIXES)
    if not docs:
        raise SystemExit(f"No documents found in {case_dir}")
    if left := sorted(p.name for p in case_dir.iterdir() if p.is_file() and p not in docs and p.suffix.lower() != ".json" and not p.name.startswith(".")):
        log(f"  ! not read, the format is not supported: {', '.join(left)}")
    facts = CaseFacts([], registry, {}, [])
    texts, seen, ledger_signatures = facts.texts, {}, set()
    if source in SEPARATE and len({p.stem for p in docs}) != len(docs):
        raise ValueError("Structured or auto documents must have unique file stems")
    read_ahead(docs, log)
    prepared = acceleration.prepare(docs) if acceleration is not None else ((p, read_document(p)) for p in docs)
    found: list[tuple[Path, str, tuple[str, dict] | None, bool]] = []       # (path, id, (origin, extraction) if there is one, exact)
    shown = Registry()                                                      # whom the earlier documents named, for the prompt
    if source == "llm":
        llm = llm or LLM()
        seed_registry(shown, gaz, settings.timezone)
    for path, text in prepared:
        doc_id = path.stem
        sha = hashlib.sha256(text.encode()).hexdigest()
        if sha in seen:
            facts.duplicates.append({"id": doc_id, "same_as": seen[sha]})
            log(f"  = {doc_id}: same content as {seen[sha]}, not added")
            continue
        seen[sha] = doc_id
        texts[doc_id] = text
        exact = read_exact(path, text, EXACT_SOURCES[source], parse_ledger=acceleration.parse_ledger if acceleration is not None else None,
                           zone=settings.timezone) if source in EXACT_SOURCES else None
        if require_structured and exact is None:
            raise ValueError(f"{doc_id}: not read by a deterministic adapter; model and cache not contacted")
        one: tuple[str, dict] | None = exact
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
            one = "reference", raw
        elif source in ("cache", "llm"):
            one = _from_model(path, doc_id, text, source, cache_dir, llm, shown, gaz, log)
            if source == "llm":
                normalise(one[1], doc_id, text, shown)
        found.append((path, doc_id, one, exact is not None))

    # the documents read by code are read together: who 'KARIMOVA D.' is, the whole case decides
    by_code = [doc_id for _, doc_id, one, _ in found if one is None]
    reading = None
    if by_code:
        known = [e for _, _, one, _ in found if one is not None for e in one[1].get("entities") or ()
                 if isinstance(e, dict) and e.get("id") and e.get("name") and e.get("type")]
        told = [r for _, _, one, _ in found if one is not None for r in one[1].get("relations") or ()
                if isinstance(r, dict) and r.get("type") and r.get("from") and r.get("to")]
        reading = read_case([(d, texts[d]) for d in by_code], settings, known=known, relations=told, log=log)
        for e in reading.entities:
            registry.add(e)
    for path, doc_id, one, is_exact in found:
        t0 = time.time()
        own = reading.documents[doc_id] if one is None else None
        origin, raw = (CODE, own.raw) if own else one
        scan = scan_of(path) or Scan()
        norm = normalise(raw, doc_id, texts[doc_id], registry, exact=is_exact, held=own.held if own else (), doubts=scan.doubts)
        validate_normalised(norm)
        if is_exact:
            check_exact(origin, raw, norm)
        if own:
            norm["warnings"] += own.warnings
            norm["read_as"], norm["unread"] = [list(x) for x in own.read_as], own.unread
        scan.noted(norm, texts[doc_id])
        hq = sum(1 for x in norm["events"] + norm["relations"] if not x["admissible"]) + len(norm["held"])
        facts.warnings += len(norm["warnings"])
        facts.ungrounded += sum(1 for x in norm["events"] + norm["relations"] if not x["grounded"])
        facts.held += hq
        facts.documents.append((path, doc_id, norm, origin, provenance(path, raw)))
        log(f"  - {doc_id}: {len(norm['entities'])} entities, {len(norm['relations'])} relations, "
            f"{len(norm['events'])} events" + (f", {hq} held for review" if hq else "") +
            (f", {len(norm['warnings'])} warnings" if norm["warnings"] else "") + f" ({time.time() - t0:.1f}s)")
        for w in norm["warnings"]:
            log(f"      warning: {w}")
        if norm.get("read_as"):
            log("      read as the only one of the case who fits: " + "; ".join(f"{a} = {b}" for a, b in norm["read_as"]))
    return facts


def build(case_dir: Path, out: Path, source: str = "ground_truth", cache_dir: Path | None = None,
          ground_truth: Path | None = None, llm: LLM | None = None, log=print, fresh: bool = True, *, observe=None, acceleration=None, require_structured: bool = False,
          settings: CaseSettings | None = None) -> dict:
    """`settings`: the time zone, places and rule thresholds of the case; without them, case_settings.json in
    `case_dir`, else those of the bundled demo case (alibi/settings.py)."""
    if require_structured and source not in SEPARATE:
        raise ValueError("require_structured needs a structured or auto source")
    if source not in SOURCES:
        raise ValueError(f"Unsupported extraction source: {source}")
    if source in SEPARATE and (not fresh or out.resolve() == (ROOT / "case.rl").resolve()):
        raise ValueError("Structured or auto mode requires a fresh, separate case output")
    refuse_locked(out)
    settings = settings or settings_for(case_dir)
    if settings.source != "default":
        log(f"  settings: {settings.source} (time zone {settings.timezone}, {len(settings.locations)} places, "
            f"{len(settings.rules)} rules with other thresholds)")
    # 1. extract + normalise
    started = time.perf_counter()
    facts = read_facts(case_dir, source, settings, cache_dir=cache_dir, ground_truth=ground_truth, llm=llm, log=log,
                       acceleration=acceleration, require_structured=require_structured)
    if observe is not None:
        observe("extract_normalise", time.perf_counter() - started)
    result = write_facts(facts, out, source, settings, fresh=fresh, observe=observe)
    if kept := result.get("entries_kept"):
        log(f"  ! people entered facts in the case that was replaced. They are kept in {kept}; enter them again with\n"
            f"    python -m alibi review --case {out.name} --enter {kept}")
    return result


def write_facts(facts: CaseFacts, out: Path, source: str, settings: CaseSettings, *, fresh: bool = True, observe=None) -> dict:
    """Write the facts of a case into a graph, derive what follows from them, and return a summary."""
    normalised, texts, registry, duplicates = facts.documents, facts.texts, facts.registry, facts.duplicates
    gaz = settings.gazetteer
    started = time.perf_counter()

    # 2. write the graph. A fresh build goes into a new file next to `out`, which takes the place of
    #    `out` only when it is complete: a failure leaves the previous case.rl as it was. Writing into
    #    an existing case (fresh=False) is one transaction instead.
    from .by_hand import keep_entries
    work, kept = building_path(out) if fresh else out, None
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
                graph.write_entities(db, registry.entities, batch_accounts=(source in SEPARATE))
                if observe is not None:
                    observe("write_entities", time.perf_counter() - t_write)
                t_write = time.perf_counter()
                for path, doc_id, norm, origin, prov in normalised:
                    with graph.transaction(db) if source in SEPARATE else contextlib.nullcontext():
                        graph.write_document(db, doc_id, path, texts[doc_id], norm, extraction=origin, provenance=prov)
                if observe is not None:
                    observe("write_documents", time.perf_counter() - t_write)
                t_write = time.perf_counter()
                enr = graph.enrich(db)
                if observe is not None:
                    observe("enrichment", time.perf_counter() - t_write)
                store(db, settings)
                audit.append(db, "build", {"source": source, "duplicates": duplicates, "warnings": facts.warnings,
                                           "settings": settings.source, "settings_sha256": settings.sha256,
                                           "documents": [_doc_record(doc_id, texts[doc_id], norm, origin, prov)
                                                         for _, doc_id, norm, origin, prov in normalised]})
                graph.mark_schema(db)
                st = graph.stats(db)
        finally:
            db.close()
        if fresh:
            kept = keep_entries(out)        # what people entered in the case that is about to be replaced
            _publish(work, out)
    except BaseException:
        if fresh:
            _discard(work)
        raise
    if observe is not None:
        observe("graph_write_publish", time.perf_counter() - started)
    return {"documents": len(normalised), "enrichment": enr, "stats": st,
            "warnings": facts.warnings, "ungrounded": facts.ungrounded, "quarantined": facts.held,
            "duplicates": duplicates, **({"entries_kept": kept.name} if kept else {}),
            "coverage": [{"id": doc_id, "source": origin, "unread_lines": norm.get("unread") or [],
                          "event_candidates": len(norm["events"]),
                          "admitted_events": sum(e["admissible"] for e in norm["events"]),
                          "relation_candidates": len(norm["relations"]),
                          "admitted_relations": sum(r["admissible"] for r in norm["relations"]),
                          "quarantined": sum(not x["admissible"] for x in norm["events"] + norm["relations"]) + len(norm["held"]),
                          "warnings": len(norm["warnings"])}
                         for _, doc_id, norm, origin, _ in normalised]}


def _from_model(path: Path, doc_id: str, text: str, source: str, cache_dir: Path, llm: LLM | None, registry: Registry, gaz: dict, log) -> tuple[str, dict]:
    """(origin, extraction) of a document that a model writes out whole: from the cache, else (source 'llm') now."""
    raw, status = cached_extraction(cache_dir, doc_id, text, llm.cfg.model if source == "llm" else None)
    if source == "cache":
        if status == "outdated":
            log(f"  ! {doc_id}: cached extraction made with another version of the instructions")
        if raw is None:
            raise SystemExit(f"No usable cached extraction for {doc_id} ({status}); run with --source llm first, or with --source code, which needs no model")
        return "cache", raw
    if raw is not None and status != "outdated":
        return "cache", raw
    if status == "outdated":
        log(f"  ~ {doc_id}: cached extraction made by another model or with other instructions; reading it again")
    raw = extract_document(llm, path, registry, gaz, text)
    return "llm:" + llm.cfg.model, save_raw_cache(cache_dir, doc_id, raw, text, run_meta(llm))


def _written_out(path: Path, doc_id: str, text: str, llm: LLM | None, allow_reference: bool, cache_dir: Path, registry: Registry, gaz: dict, log) -> tuple[str, dict]:
    """(origin, extraction) of a document for `ingest_new(source='llm')`, in this order: an earlier extraction of exactly
    this text; the local model; an older cache entry with no record of its text (only without a model); the reference,
    only for the exact file it was made for."""
    cached, status = cached_extraction(cache_dir, doc_id, text, llm.cfg.model if llm else None)
    if status == "verified":
        return "cache", cached
    why = ""
    if status == "stale":
        why = "the cached extraction was made from another version of this file"
        log(f"  ! {doc_id}: {why}, not used")
    if llm:
        raw = extract_document(llm, path, registry, gaz, text)
        return "llm:" + llm.cfg.model, save_raw_cache(cache_dir, doc_id, raw, text, run_meta(llm))
    if status == "unverified":
        log(f"  ! {doc_id}: cached extraction without a record of the text it was made from")
        return "cache", cached
    if status == "outdated":
        log(f"  ! {doc_id}: no model is running; the cached extraction was made with other instructions")
        return "cache", cached
    if allow_reference:
        raw, why_not = reference_for(doc_id, text)
        if raw is not None:
            return "reference", raw
        why = why or why_not
    raise RuntimeError(f"{doc_id}: no local LLM reachable and no usable extraction" + (f" ({why})" if why else ""))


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
    write_private(part, b"")                # nobody else can read it while it is being written
    shutil.copy2(case, part)
    os.replace(part, copy)
    return copy


def _already_known(db) -> tuple[list[dict], list[tuple[str, str]]]:
    """(the relations of the case, (person, place) of its entrance records): what a statement is read with."""
    relations = graph.q(db, """MATCH (a)-[r:PARTY_TO|DIRECTOR_OF|OWNS|RELATED_TO|EMPLOYED_BY|HOLDS]->(b) WHERE r.admissible = true
                               RETURN DISTINCT type(r) AS type, a.id AS from, b.id AS to""")
    cards = graph.q(db, """MATCH (p:Person)<-[:INVOLVES]-(e:Event {basis: 'record'})-[:AT]->(l:Location)
                           WHERE e.kind IN ['BADGE_IN', 'BADGE_OUT'] RETURN DISTINCT p.id AS person, l.id AS place""")
    return relations, [(r["person"], r["place"]) for r in cards]


def ingest_new(case_path: Path, files: list[Path], llm: LLM | None = None, allow_reference: bool = True,
               cache_dir: Path | None = None, log=print, *, acceleration=None, reactive: bool = False, source: str | None = None) -> dict:
    """Add new documents to the graph, re-run rules, return only new findings.

    All or nothing: every file is read, extracted and checked first, with nothing written to the case;
    then the documents, the audit entry, the rule run and the findings are written in one transaction.
    A file that cannot be read or extracted, or a failure while writing, leaves the case as it was
    (a model's output is still kept in the extraction cache, so a retry need not ask the model again).

    `source`: 'code' reads the documents as `build --source code` does, with the people, companies and places the case
    already knows, and needs no model. 'llm' takes what a model wrote out of each document: an earlier extraction, `llm`
    now, or the reference stored for exactly this file. Without `source`: 'llm' if a model is given, else 'code'.

    A ledger, a payment CSV or a bank message is parsed as `build` parses it, with no model; a transfer already booked in
    the case or repeated across the new ledgers stops the import. With reactive=True only what the new
    documents can change is re-derived and re-checked (alibi/reactive.py); the findings are the ones the
    full re-run gives, and anything the reactive reasoning does not cover takes the full path."""
    from .rules import run_rules, write_findings
    from . import reactive as reactive_engine
    from .extract import case_day
    from .structured_ledger import ORIGIN as LEDGER_ORIGIN
    from .schema import label_for_id
    source = source or ("llm" if llm is not None else "code")
    if source not in ("code", "llm"):
        raise ValueError(f"Unsupported source for an import: {source}")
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
        llm_up = source == "llm" and llm is not None and llm.available()
        ready: list[tuple[Path, str, str, dict, str, dict, bool]] = []
        later: list[tuple[int, Path, str, str, bool]] = []      # documents read by code, together: (place in `ready`, path, id, text, replaces)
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
            elif source == "code":
                later.append((len(ready) + len(later), path, doc_id, text, doc_id in known))
            else:
                origin, raw = _written_out(path, doc_id, text, llm if llm_up else None, allow_reference, cache_dir, registry, gaz, log)
                scan = scan_of(path) or Scan()
                norm = scan.noted(normalise(raw, doc_id, text, registry, doubts=scan.doubts), text)
                validate_normalised(norm)
                ready.append((path, doc_id, text, norm, origin, raw, doc_id in known))
            known[doc_id], by_sha[sha] = sha, doc_id
        if later:
            relations, cards = _already_known(db)
            reading = read_case([(doc_id, text) for _, _, doc_id, text, _ in later], settings, log=log, relations=relations, cards=cards,
                                known=[e for e in registry.entities.values() if e["type"] != "Location"])
            for e in reading.entities:
                registry.add(e)
            for at, path, doc_id, text, replaces in later:
                own = reading.documents[doc_id]
                scan = scan_of(path) or Scan()
                norm = normalise(own.raw, doc_id, text, registry, held=own.held, doubts=scan.doubts)
                validate_normalised(norm)
                norm["warnings"] += own.warnings
                norm["read_as"], norm["unread"] = [list(x) for x in own.read_as], own.unread
                scan.noted(norm, text)
                ready.insert(at, (path, doc_id, text, norm, CODE, own.raw, replaces))

        # 2. write everything in one transaction: the whole import lands, or none of it
        written: list[dict] = []
        with graph.transaction(db):
            mentioned = {e["id"] for r in ready for e in r[3]["entities"]}
            before = reactive_engine.snapshot(db, mentioned) if reactive else {}
            for path, doc_id, text, norm, origin, raw, replaces in ready:
                if replaces:
                    # a new version of a document already in the case: its old facts must not stay behind
                    old = graph.forget_document(db, doc_id)
                    report["replaced"].append({"id": doc_id, **old})
                    log(f"  ~ {doc_id}: changed since it was added; {old['events']} old events, "
                        f"{old['relations']} relations and {old['quarantine']} held items replaced"
                        + (f", {old['by_hand']} of them entered by hand: enter them again if they still hold" if old.get("by_hand") else ""))
                graph.write_entities(db, {e["id"]: registry.entities[e["id"]] for e in norm["entities"]},
                                     batch_accounts=origin == LEDGER_ORIGIN)
                prov = provenance(path, raw)
                graph.write_document(db, doc_id, path, text, norm, extraction=origin, provenance=prov)
                written.append(_doc_record(doc_id, text, norm, origin, prov))
                ug = sum(1 for e in norm["events"] if not e["grounded"])
                hq = sum(1 for x in norm["events"] + norm["relations"] if not x["admissible"]) + len(norm["held"])
                report["documents"].append({"id": doc_id, "source": origin, "events": len(norm["events"]), "entities": len(norm["entities"]),
                                            "ungrounded": ug, "quarantined": hq, "unread_lines": norm.get("unread") or []})
                label = {"reference": "stored reference extraction - NOT a live AI run",
                         "cache": "cached extraction from an earlier run",
                         CODE: "read now by code, no AI model",
                         **LABELS}.get(
                             origin, "read now by the local AI, " + origin[4:])
                log(f"  + {doc_id} [{label}]: {sum(e['admissible'] for e in norm['events'])} events added"
                    + (f", {hq} held for review" if hq else ""))
            graph.settle_holders(db)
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
                           "m.last_ingest_docs = $docs, m.last_new_findings = $ids, m.last_ingest_by = NULL",
                           {"now": datetime.now().astimezone().isoformat(timespec="seconds"),
                            "docs": [d["id"] for d in report["documents"]], "ids": sorted(new_ids)})
    except Exception:
        log("  ! the import stopped; nothing was added to the case")
        raise
    finally:
        db.close()
    return report
