# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Public, explicit ALIBI-LEDGER/1 adapter for fresh synthetic or trusted-format records.

No model, reference, cache, identity guessing or claim of source authenticity.
Strict row grammar; reject unsupported input rather than silently extract it.
The core normalizer, graph writer, audit and rules remain authoritative.
"""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from .extract import account_id, case_day, parse_dt
from .schema import DEFAULT_TZ

HEADER = "ALIBI-LEDGER/1"
COLUMNS = "timestamp|from_account|to_account|amount|currency|status"
ACCOUNT = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{6,30}", re.ASCII)  # literal IBAN-like identifier, not an authenticity check
STAMP = re.compile(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}", re.ASCII)
# Below 10**15, as extract._of_type requires. The graph stores an amount as a binary float: a decimal
# of up to 15 significant digits comes back from it unchanged (DBL_DIG), a longer one
# ('123456789012345.67') may not, so it is refused, never rounded.
AMOUNT = re.compile(r"(?:0|[1-9][0-9]{0,14})\.[0-9]{2}", re.ASCII)
EXACT_DIGITS = 15
# STROOP is the smallest unit of Stellar's native asset (1 XLM = 10,000,000 stroops): an XLM amount with
# up to 7 decimals is a whole number of stroops, so a ledger can carry it exactly, without rounding.
CURRENCIES = {"USD", "EUR", "GBP", "UZS", "KZT", "AED", "TRY", "RUB", "CHF", "CNY", "JPY", "INR", "XLM", "STROOP"}
ORIGIN = "structured:alibi-ledger-v1"


def extract_ledger(text: str, zone: str = DEFAULT_TZ) -> dict:
    if len(text) > 2_000_000:
        raise ValueError("Ledger exceeds 2 million characters")
    if text.startswith("\ufeff"):
        raise ValueError("The file starts with a byte order mark; save it as UTF-8 without BOM")
    lines = text.splitlines()
    if len(lines) < 3 or lines[:2] != [HEADER, COLUMNS] or len(lines) > 10_002:
        raise ValueError("Expected ALIBI-LEDGER/1 header, exact columns, and 1-10000 rows")
    entities, events = {}, []
    seen = set()
    for number, line in enumerate(lines[2:], 3):
        if not line.strip():
            raise ValueError(f"Ledger line {number} is empty; remove empty lines")
        fields = line.split("|")
        if len(fields) != 6:
            raise ValueError(f"Ledger line {number}: expected exactly six fields")
        at, src, dst, amount, currency, status = fields
        if (not STAMP.fullmatch(at) or not ACCOUNT.fullmatch(src) or not ACCOUNT.fullmatch(dst)
                or src == dst or not AMOUNT.fullmatch(amount) or currency not in CURRENCIES
                or status != "BOOKED" or Decimal(amount) <= 0
                or len(Decimal(amount).normalize().as_tuple().digits) > EXACT_DIGITS):
            raise ValueError(f"Ledger line {number}: invalid or unsupported booked-transfer row")
        try:
            parsed = datetime.fromisoformat(at)
            valid = parsed.isoformat(timespec="seconds") == at and parse_dt(at)[0] is not None
        except ValueError:
            valid = False
        if not valid:
            raise ValueError(f"Ledger line {number}: invalid timestamp or offset")
        a, b = account_id(src), account_id(dst)
        key = (a, b, amount, currency, case_day(at, zone))
        if key in seen:
            raise ValueError(f"Ledger line {number}: repeated transfer signature; reconciliation required")
        seen.add(key)
        for eid, name in ((a, src), (b, dst)):
            entities[eid] = {"id": eid, "type": "Account", "name": name}
        events.append({"kind": "PAYMENT", "at": at, "basis": "record", "quote": line,
                       "amount": float(Decimal(amount)), "currency": currency,
                       "from_account": a, "to_account": b,
                       "summary": "Booked transfer in ALIBI-LEDGER/1 record"})
    return {"entities": list(entities.values()), "relations": [], "events": events}


def check_ledger_normalisation(raw: dict, norm: dict) -> None:
    """No permissive fallback if the shared core cannot preserve exact parsed fields."""
    actual, expected = norm["events"], raw["events"]
    if len(actual) != len(expected) or norm["warnings"] or norm["relations"]:
        raise ValueError("Ledger normalisation did not preserve every row")
    keys = ("kind", "basis", "at", "quote", "amount", "currency", "from_account", "to_account")
    for a, e in zip(actual, expected):
        if not a["admissible"] or not a["grounded"] or any(a[k] != e[k] for k in keys):
            raise ValueError("Ledger row rejected or changed by core normalisation")
        if a["participants"] or a.get("claimant"):
            raise ValueError("Ledger adapter must not infer people or roles")
