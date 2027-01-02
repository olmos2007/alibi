# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Reading the documents of a case by code, without a model (D45, D46).

1. Each document is read on its own, with names as it writes them: tables, logs, registers and forms by
   record_reader.py; who speaks in an interview or a statement by prose_reader.read_head().
2. linking.py decides over all documents who is who.
3. What people say is read with the names of the whole case at hand (prose_reader.read_statements()).
4. extract.normalise() admits or holds every fact, as it does for any other source.

What code does not understand it leaves, and says so: DocumentReading.unread lists the lines that may hold a fact and
gave none (unread.py), so that a person knows what to read."""
from __future__ import annotations

from dataclasses import dataclass, field

from .linking import link
from .prose_reader import Case, read_head, read_statements
from .record_reader import read_records
from .unread import unread_lines, without_holder

CODE = "code"                           # the origin of a document read by this module


@dataclass
class DocumentReading:
    doc_id: str
    raw: dict                           # extraction with the ids of the case
    held: list[dict]                    # rows recognised, but lacking something
    warnings: list[str]
    read_as: list[tuple[str, str]]      # (as written, who or what it is taken to be)
    unread: list[int] = field(default_factory=list)     # lines for a person to read


@dataclass
class CaseReading:
    documents: dict[str, DocumentReading]
    entities: list[dict]                # every entity of the case with all its names


def read_case(docs: list[tuple[str, str]], settings, *, known: list[dict] = (), relations: list[dict] = (), cards: list[tuple[str, str]] = (),
              log=lambda *a: None) -> CaseReading:
    """`docs`: (id, text). `known`, `relations`, `cards`: what the case already holds when documents are added to it: its
    entities, its relations, and (person, place) of its entrance records."""
    readings = [read_records(doc_id, text, zone=settings.timezone, places=settings.timezones, locations=[dict(x) for x in settings.locations]) for doc_id, text in docs]
    heads = [read_head(f) for f in readings]                    # who speaks is named like anyone else, so the speaker is joined with the records
    linked = link([f.raw() for f in readings], known)
    case = Case(linked.entities, [*relations, *(r for raw in linked.documents for r in raw["relations"])], _workplaces(cards, linked.documents))
    for i, item in without_holder(linked.documents, [text for _, text in docs], relations):
        linked.documents[i].setdefault("held", []).append(item)
    out = {}
    for f, head, raw, warnings, read_as in zip(readings, heads, linked.documents, linked.warnings, linked.read_as):
        held = raw.pop("held", [])
        if head:
            said = read_statements(f, head, raw["entities"][0]["id"] if raw["entities"] else None, case)
            raw["events"] += said.events
            raw["entities"] += said.entities
            unread = said.unread
            read_as = read_as + [x for x in said.read_as if x not in read_as]
        else:
            unread = unread_lines(f)
        if unread:
            log(f"  ? {f.doc_id}: not read by code, for a person to read: line{'s' * (len(unread) > 1)} {', '.join(map(str, unread[:12]))}" + (", ..." if len(unread) > 12 else ""))
        out[f.doc_id] = DocumentReading(f.doc_id, raw, held, warnings, read_as, unread)
    return CaseReading(out, linked.entities)


def _workplaces(cards: list[tuple[str, str]], documents: list[dict]) -> dict[str, str]:
    """person -> the place, if the entrance records of the case show their card at one place only."""
    seen: dict[str, set[str]] = {}
    for person, place in [*cards, *((p["id"], ev["location"]) for raw in documents for ev in raw["events"]
                                    if ev["kind"] in ("BADGE_IN", "BADGE_OUT") and ev.get("location") for p in ev["participants"])]:
        seen.setdefault(person, set()).add(place)
    return {person: next(iter(at)) for person, at in seen.items() if len(at) == 1}


__all__ = ["CODE", "CaseReading", "DocumentReading", "read_case"]
