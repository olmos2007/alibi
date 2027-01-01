# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Reading the documents of a case (D45): records by code, statements by a model that only chooses, names over the
whole case.

1. Each document is read on its own, with names as it writes them: tables, logs, registers and forms by code
   (record_reader.py); what people say, by a local model (prose_reader.py). The model is asked only about the
   statements code found, and answers by choosing from lists; it writes no name, time, amount or quote itself.
   Its answer is stored per document and does not depend on the other documents.
2. linking.py decides over all documents who is who.
3. extract.normalise() admits or holds every fact, as it does for any other source.

Without a model the statements stay unread. They are listed, never guessed, so that a person knows what was not
read."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .extract import CACHE_META, load_raw_cache, save_raw_cache, text_sha256
from .linking import link
from .record_reader import read_records

RECORDS = "records"                     # the origin of a document read by code alone
ANSWER = "statements"                   # the key of a stored model answer


@dataclass
class DocumentReading:
    doc_id: str
    raw: dict                           # extraction with the ids of the case
    origin: str                         # 'records', or 'records+llm:<model>'
    held: list[dict]                    # rows recognised, but lacking something
    warnings: list[str]
    read_as: list[tuple[str, str]]      # (as written, who it is taken to be)
    statements: int = 0                 # statements that need a model or a person
    unread: list[int] = field(default_factory=list)     # their lines, if no model read them


@dataclass
class CaseReading:
    documents: dict[str, DocumentReading]
    entities: list[dict]                # every entity of the case with all its names


def stored_answer(cache_dir: Path | None, doc_id: str, text: str, prompt: str, model: str | None) -> dict | None:
    """The model's earlier answer, if it was given to exactly this text and these questions (and by this model)."""
    raw = load_raw_cache(cache_dir, doc_id) if cache_dir else None
    meta = raw.get(CACHE_META) if isinstance(raw, dict) else None
    if not isinstance(meta, dict) or ANSWER not in raw or meta.get("source_sha256") != text_sha256(text) \
            or meta.get("prompt_sha256") != prompt or (model is not None and meta.get("model") != model):
        return None
    return raw


def read_case(docs: list[tuple[str, str]], settings, *, known: list[dict] = (), llm=None, cache_dir: Path | None = None,
              log=lambda *a: None) -> CaseReading:
    """`docs`: (id, text). `known`: the entities of the case the documents are added to. `llm`: a model for the
    statements; None: only stored answers are used."""
    from .prose_reader import find_statements
    readings, origins, left = [], [], []
    for doc_id, text in docs:
        f = read_records(doc_id, text, zone=settings.timezone, places=settings.timezones, locations=[dict(x) for x in settings.locations])
        asked = find_statements(f)
        origin, unread = RECORDS, []
        if asked:
            prompt = hashlib.sha256(json.dumps([asked.system, asked.user, asked.schema], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            answer = stored_answer(cache_dir, doc_id, text, prompt, llm.cfg.model if llm else None)
            if answer is None and llm is not None:
                reply = llm.chat_json(asked.system, asked.user, schema=asked.schema)
                c = llm.cfg
                answer = {ANSWER: reply, CACHE_META: {
                    "source_sha256": text_sha256(text), "prompt_sha256": prompt, "model": c.model, "api": c.flavour, "temperature": c.temperature,
                    "num_ctx": c.num_ctx, "extracted_at": datetime.now().astimezone().isoformat(timespec="seconds")}}
                if cache_dir:
                    save_raw_cache(cache_dir, doc_id, answer)
            if answer is None:
                unread = asked.lines
                log(f"  ? {doc_id}: {len(asked.statements)} statement(s) not read, no model (lines {', '.join(map(str, unread[:12]))}"
                    + (", ..." if len(unread) > 12 else "") + ")")
            else:
                asked.apply(answer[ANSWER])
                origin = f"{RECORDS}+llm:{answer[CACHE_META]['model']}"
                f.meta = answer[CACHE_META]
        readings.append(f)
        origins.append(origin)
        left.append((len(asked.statements) if asked else 0, unread))
    linked = link([f.raw() for f in readings], known)
    out = {}
    for f, raw, origin, (n, unread), warnings, read_as in zip(readings, linked.documents, origins, left, linked.warnings, linked.read_as):
        held = raw.pop("held", [])
        if getattr(f, "meta", None):
            raw[CACHE_META] = f.meta
        out[f.doc_id] = DocumentReading(f.doc_id, raw, origin, held, warnings, read_as, n, unread)
    return CaseReading(out, linked.entities)


__all__ = ["ANSWER", "RECORDS", "CaseReading", "DocumentReading", "read_case", "stored_answer"]
