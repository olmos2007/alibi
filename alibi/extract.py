"""Document -> structured facts (entities, relations, time-anchored events).

The LLM only *reads*; it never decides what is suspicious. Its output is validated,
normalised (ids, time zones, precision), resolved against a running entity registry,
and every event/relation is grounded: its supporting quote must be found in the source
document, otherwise it is marked grounded=false and shown as unverified in the UI.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .llm import LLM
from .schema import ALL_ROLES, DEFAULT_TZ, ENTITY_LABELS, EVENT_KINDS, RELATION_TYPES, label_for_id

# --------------------------------------------------------------------------------------
# Prompt
# --------------------------------------------------------------------------------------
SYSTEM_PROMPT = """You are a forensic analyst's extraction engine. You read ONE source document from an
investigation case file and output ONLY a JSON object with the facts it contains. You do not judge,
speculate or flag anything: a separate deterministic engine looks for contradictions.

Output schema:
{
  "doc_type": "interview|statement|bank_statement|swift|access_log|system_log|registry_extract|contract|hr_record|calendar|travel_record|chat|policy|report|other",
  "title": "short title",
  "entities": [ {"id": "...", "type": "Person|Organization|Account|Location|Device|File|Contract",
                 "name": "...", "aliases": ["..."], "props": {...}} ],
  "relations": [ {"type": "EMPLOYED_BY|DIRECTOR_OF|OWNS|RELATED_TO|HOLDS|ISSUED_TO|LOCATED_IN|PARTY_TO",
                  "from": "<id>", "to": "<id>", "props": {...}, "quote": "<verbatim text from the document>"} ],
  "events": [ {"kind": "<KIND>", "at": "YYYY-MM-DDTHH:MM:SS+HH:MM", "end_at": null,
               "precision_min": 0, "location": "<loc id or null>", "basis": "record|testimony",
               "claimant": "<person id or null>", "topic": "<short key or null>", "summary": "...",
               "participants": [{"id": "<id>", "role": "<role>"}], "devices": ["<device id>"],
               "file": "<file id or null>", "contract": "<contract id or null>",
               "amount": null, "currency": null, "from_account": null, "to_account": null,
               "denies": null, "quote": "<verbatim text from the document>"} ]
}

ID conventions (lowercase, snake_case after the prefix):
  person:<first>_<last>   org:<name>   acct:<digits of account number/IBAN, no spaces>
  loc:<gazetteer id> (use the gazetteer below; for flights use flight:<FLIGHTNO>, e.g. flight:sl371)
  device:<hostname or serial>   file:<filename>   contract:<number>
Reuse ids from KNOWN ENTITIES whenever the same real-world thing is meant (people appear as
"R. Aliev", "r.aliev", "ALIEV R.", "Aliev Rustam Bakhtiyorovich" -> one id).

Entity props: Person {title, login, approval_limit_usd}; Organization {registered_on: YYYY-MM-DD,
jurisdiction, reg_no}; Account {number, bank, currency}; Device {kind: workstation|usb|laptop, serial,
hostname}; File {path, classification}; Contract {number, value_usd}.

Event kinds: BADGE_IN, BADGE_OUT (building entrance/exit readers only), BADGE_DOOR (internal doors),
ARRIVAL, DEPARTURE, MEETING, SIGNATURE, IN_PERSON_FILING, SIGHTING, BOARDING, LOGIN, LOGOFF,
FILE_ACCESS, FILE_COPY, USB_MOUNT, USB_REMOVE, VPN_LOGIN, VPN_LOGOUT, FLIGHT (interval), STAY (interval:
hotel), PAYMENT, APPROVAL, JOURNAL_ENTRY, VENDOR_CREATED, VENDOR_UPDATED, REGISTRATION, MESSAGE,
CREDENTIAL_SHARED, DISCLOSURE, DENIAL, ADMISSION, OTHER.
Roles: actor, attendee, signer, credential (account used to log in), holder (badge card), passenger,
guest, approver, requester, poster, sender, recipient, payer, payee, party, subject, claimant, witness.

Rules:
1. TIME: always output a full ISO datetime WITH offset. Use the time zone the document states
   (a log header saying "UTC" means +00:00; Istanbul local = +03:00; Dubai/GST = +04:00;
   Tashkent/Almaty = +05:00). If none is stated assume +05:00. If only a date is known, use 12:00
   and precision_min 720. Exact log/record times: precision_min 0. "around/about/approximately": 30.
2. basis = "record" for logs, statements of account, registers, contracts, calendars, tickets.
   basis = "testimony" for anything a person SAYS in an interview or written statement; then set
   claimant = the speaker. Record the claim as the event it describes (e.g. a claimed signing is a
   SIGNATURE event with basis testimony), with all people the speaker places there as participants.
3. Same subject across sources: set topic to a stable key, e.g. "signing:contract:c-2026-031",
   "meeting:kestrel-vendor-approval", "departure:afg_hq:2026-04-02".
4. PAYMENT: one event per transfer, from_account/to_account = account ids, amount as a number,
   currency code. If a statement shows a delayed credit, use the ORIGINAL value date/time.
   APPROVAL events (who approved a payment) also carry amount and to_account.
5. DENIAL: when a speaker denies a relationship, ownership or possession, emit a DENIAL event with
   denies = {"relation": "RELATED_TO|OWNS|DIRECTOR_OF|ISSUED_TO", "target": "<id>"} and participants
   including the speaker (claimant).
6. A badge "OUT" at a main turnstile is BADGE_OUT; at an internal door use BADGE_DOOR.
7. quote must be copied VERBATIM from the document (one line or a short span). Never invent facts.
8. Do not output events that the document does not state. Output only the JSON object.
"""

USER_TEMPLATE = """GAZETTEER (known locations):
{gazetteer}

KNOWN ENTITIES (reuse these ids):
{registry}

DOCUMENT: {filename}
-----BEGIN DOCUMENT-----
{text}
-----END DOCUMENT-----
"""


# --------------------------------------------------------------------------------------
# Registry & normalisation
# --------------------------------------------------------------------------------------
def norm_name(s: str) -> str:
    s = s.lower().replace(".", " ").replace("_", " ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class Registry:
    """Running entity registry used for (a) prompting and (b) post-hoc id resolution."""
    entities: dict = field(default_factory=dict)  # id -> {id,type,name,aliases,props}
    alias_index: dict = field(default_factory=dict)  # norm alias -> id

    def add(self, ent: dict) -> str:
        eid = ent["id"]
        cur = self.entities.get(eid)
        if cur is None:
            cur = {"id": eid, "type": ent.get("type") or label_for_id(eid), "name": ent.get("name") or eid,
                   "aliases": [], "props": {}}
            self.entities[eid] = cur
        for a in [ent.get("name")] + list(ent.get("aliases") or []):
            if a and a not in cur["aliases"] and a != cur["name"]:
                cur["aliases"].append(a)
        for k, v in (ent.get("props") or {}).items():
            if v not in (None, "", []):
                cur["props"].setdefault(k, v)
        for a in [cur["name"]] + cur["aliases"]:
            key = norm_name(a)
            if len(key) >= 4:
                self.alias_index.setdefault(key, eid)
        return eid

    def resolve(self, ent: dict) -> str | None:
        """Return an existing id for this entity if any of its names matches a known alias."""
        if ent["id"] in self.entities:
            return ent["id"]
        for a in [ent.get("name")] + list(ent.get("aliases") or []):
            if a and norm_name(a) in self.alias_index:
                hit = self.alias_index[norm_name(a)]
                if label_for_id(hit) == label_for_id(ent["id"]):
                    return hit
        return None

    def prompt_view(self, max_items: int = 120) -> str:
        rows = []
        for e in list(self.entities.values())[:max_items]:
            al = ", ".join(e["aliases"][:6])
            rows.append(f"- {e['id']} ({e['type']}): {e['name']}" + (f" | aka {al}" if al else ""))
        return "\n".join(rows) or "(none yet)"


def parse_dt(value, default_tz: str = DEFAULT_TZ) -> tuple[str | None, int | None]:
    """Return (ISO datetime with offset, implied precision) or (None, None)."""
    if value in (None, "", "null"):
        return None, None
    s = str(value).strip().replace(" ", "T", 1)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return f"{s}T12:00:00{default_tz}", 720
    s = s.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None, None
    if dt.tzinfo is None:
        sign = 1 if default_tz[0] == "+" else -1
        hh, mm = default_tz[1:].split(":")
        dt = dt.replace(tzinfo=timezone(sign * timedelta(hours=int(hh), minutes=int(mm))))
    return dt.isoformat(), None


def ground_quote(quote: str | None, lines: list[str]) -> tuple[int | None, bool]:
    """Find the 1-based line of `quote` in the document. Exact (whitespace-insensitive) match first,
    then fuzzy line match (ratio >= 0.85). Returns (line, grounded)."""
    if not quote:
        return None, False
    q = re.sub(r"\s+", " ", quote).strip().lower()
    flat = [re.sub(r"\s+", " ", ln).strip().lower() for ln in lines]
    for i, ln in enumerate(flat):
        if q and q in ln:
            return i + 1, True
    # multi-line quote: try joined windows of 2-3 lines
    for w in (2, 3):
        for i in range(len(flat) - w + 1):
            if q in " ".join(flat[i:i + w]):
                return i + 1, True
    best, best_i = 0.0, None
    for i, ln in enumerate(flat):
        if not ln:
            continue
        r = difflib.SequenceMatcher(None, q, ln).ratio()
        if r > best:
            best, best_i = r, i
    if best >= 0.85:
        return best_i + 1, True
    return (best_i + 1 if best_i is not None else None), False


def event_id(doc_id: str, ev: dict) -> str:
    if ev["kind"] == "PAYMENT" and ev.get("from_account") and ev.get("to_account") and ev.get("amount") is not None:
        day = ev["at"][:10]
        key = f"PAYMENT|{ev['from_account']}|{ev['to_account']}|{float(ev['amount']):.2f}|{day}"
    else:
        parts = sorted(p["id"] for p in ev.get("participants", []))
        key = "|".join([doc_id, ev["kind"], ev.get("at") or "", ev.get("basis", ""), ev.get("claimant") or "",
                        ",".join(parts), ev.get("topic") or "", ev.get("quote") or ""])
    return "ev:" + hashlib.sha1(key.encode()).hexdigest()[:12]


def normalise(raw: dict, doc_id: str, text: str, registry: Registry) -> dict:
    """Validate + normalise one raw extraction against the schema and the registry."""
    lines = text.splitlines()
    warnings: list[str] = []
    remap: dict[str, str] = {}

    def fix_id(x):
        if not x:
            return x
        x = str(x).strip().lower().replace(" ", "_")
        return remap.get(x, x)

    # entities -------------------------------------------------------------------------
    ents = []
    for e in raw.get("entities", []) or []:
        if not e.get("id"):
            continue
        e = dict(e)
        e["id"] = fix_id(e["id"])
        e["type"] = e.get("type") or label_for_id(e["id"])
        if e["type"] not in ENTITY_LABELS or label_for_id(e["id"]) is None:
            warnings.append(f"dropped entity with unknown type/prefix: {e['id']}")
            continue
        hit = registry.resolve(e)
        if hit and hit != e["id"]:
            remap[e["id"]] = hit
            e["id"] = hit
        ents.append(e)
    for e in ents:
        registry.add(e)

    # relations ------------------------------------------------------------------------
    rels = []
    for r in raw.get("relations", []) or []:
        t = (r.get("type") or "").upper()
        if t not in RELATION_TYPES:
            warnings.append(f"dropped relation type {t}")
            continue
        r = dict(r, type=t, **{"from": fix_id(r.get("from")), "to": fix_id(r.get("to"))})
        r["line"], r["grounded"] = ground_quote(r.get("quote"), lines)
        rels.append(r)

    # events ---------------------------------------------------------------------------
    evs = []
    for ev in raw.get("events", []) or []:
        kind = (ev.get("kind") or "OTHER").upper()
        if kind not in EVENT_KINDS:
            warnings.append(f"unknown event kind {kind} -> OTHER")
            kind = "OTHER"
        at, implied = parse_dt(ev.get("at"))
        if at is None:
            warnings.append(f"dropped {kind} event without parseable time: {ev.get('at')}")
            continue
        end_at, _ = parse_dt(ev.get("end_at"))
        prec = ev.get("precision_min")
        prec = int(prec) if isinstance(prec, (int, float)) else (implied or 0)
        if implied:
            prec = max(prec, implied)
        parts = []
        for p in ev.get("participants", []) or []:
            if not p.get("id"):
                continue
            role = (p.get("role") or "subject").lower()
            parts.append({"id": fix_id(p["id"]), "role": role if role in ALL_ROLES else "subject"})
        basis = ev.get("basis") if ev.get("basis") in ("record", "testimony") else "record"
        loc = fix_id(ev.get("location"))
        out = {
            "kind": kind, "at": at, "end_at": end_at, "precision_min": prec, "location": loc,
            "basis": basis, "claimant": fix_id(ev.get("claimant")) if basis == "testimony" else None,
            "topic": (ev.get("topic") or None), "summary": ev.get("summary") or "",
            "participants": parts, "devices": [fix_id(d) for d in ev.get("devices", []) or []],
            "file": fix_id(ev.get("file")), "contract": fix_id(ev.get("contract")),
            "amount": ev.get("amount"), "currency": ev.get("currency"),
            "from_account": fix_id(ev.get("from_account")), "to_account": fix_id(ev.get("to_account")),
            "denies": None, "quote": ev.get("quote") or "",
        }
        if out["topic"]:
            out["topic"] = out["topic"].strip().lower()
        if kind == "DENIAL" and isinstance(ev.get("denies"), dict):
            out["denies"] = {"relation": (ev["denies"].get("relation") or "").upper(),
                             "target": fix_id(ev["denies"].get("target"))}
        if isinstance(out["amount"], str):
            try:
                out["amount"] = float(out["amount"].replace(",", ""))
            except ValueError:
                out["amount"] = None
        out["line"], out["grounded"] = ground_quote(out["quote"], lines)
        out["id"] = event_id(doc_id, out)
        evs.append(out)

    return {"doc_type": raw.get("doc_type") or "other", "title": raw.get("title") or doc_id,
            "entities": ents, "relations": rels, "events": evs, "warnings": warnings}


# --------------------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------------------
def gazetteer_view(gaz: dict) -> str:
    return "\n".join(f"- {l['id']}: {l['name']} ({l['city']}); aka {', '.join(l.get('aliases', []))}"
                     for l in gaz["locations"])


def extract_document(llm: LLM, path: Path, registry: Registry, gaz: dict) -> dict:
    text = path.read_text(encoding="utf-8")
    user = USER_TEMPLATE.format(gazetteer=gazetteer_view(gaz), registry=registry.prompt_view(),
                                filename=path.name, text=text)
    return llm.chat_json(SYSTEM_PROMPT, user)


def load_raw_cache(cache_dir: Path, name: str) -> dict | None:
    p = cache_dir / (name + ".json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def save_raw_cache(cache_dir: Path, name: str, raw: dict) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / (name + ".json")).write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
