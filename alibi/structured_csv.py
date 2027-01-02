"""Strict booked-payment CSV/TSV adapter, with verbatim original row citations.

Only explicit, known column names and completed status values are accepted.
This is a schema-specific import, not a general bank statement or fraud detector.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from .schema import DEFAULT_TZ
from .structured_ledger import COLUMNS, HEADER, extract_ledger

ORIGIN = "structured:booked-payment-csv-v1"
FIELDS = {
    "timestamp": ("timestamp", "datetime", "дата и время", "sana va vaqt"),
    "from_account": ("from_account", "sender_account", "счёт отправителя", "счет отправителя", "jo'natuvchi hisobi"),
    "to_account": ("to_account", "recipient_account", "счёт получателя", "счет получателя", "oluvchi hisobi"),
    "amount": ("amount", "сумма", "summa"),
    "currency": ("currency", "валюта", "valyuta"),
    "status": ("status", "статус", "holat"),
}
ALIASES = {label: field for field, labels in FIELDS.items() for label in labels}
BOOKED = {"BOOKED", "ПРОВЕДЕНО", "O'TKAZILGAN"}
DELIMITERS = (",", ";", "\t")


def _header_key(value: str) -> str:
    return " ".join(value.strip().casefold().replace("’", "'").replace("‘", "'").split())


def _cells(line: str, delimiter: str) -> list[str]:
    # No multiline cells: they cannot be attributed to one exact source line.
    try:
        return next(csv.reader([line], delimiter=delimiter, strict=True))
    except (csv.Error, StopIteration) as exc:
        raise ValueError("Invalid CSV quoting") from exc


def _candidates(text: str) -> list[tuple[int, str, list[str | None]]]:
    first = text.split("\n", 1)[0].rstrip("\r").lstrip("\ufeff")
    result = []
    for delim in DELIMITERS:
        try:
            fields = [ALIASES.get(_header_key(cell)) for cell in _cells(first, delim)]
        except ValueError:
            continue
        known = set(fields) - {None}
        # Recognize payment-like declarations, even incomplete/malformed ones,
        # so an auto-routed clear payment schema cannot fall through to an LLM.
        if {"from_account", "to_account"} <= known and len(known) >= 3:
            result.append((len(known), delim, fields))
    return result


def has_payment_header(text: str) -> bool:
    return bool(_candidates(text))


def looks_like_payment_csv(path: Path, text: str) -> bool:
    return path.suffix.lower() in {".csv", ".tsv"} and has_payment_header(text)


def extract_payment_csv(text: str, zone: str = DEFAULT_TZ) -> dict:
    """Parse a known payment table or refuse it as a whole; never guess missing fields."""
    if len(text) > 2_000_000 or "\x00" in text or "\ufffd" in text:
        raise ValueError("Payment CSV exceeds limits or contains invalid text")
    lines = text.splitlines()
    if not 2 <= len(lines) <= 10_001:
        raise ValueError("Payment CSV requires 1-10000 data rows")
    candidates = _candidates(text)
    if len(candidates) != 1:
        raise ValueError("Payment CSV header does not identify one supported delimiter/schema")
    _, delimiter, fields = candidates[0]
    if len(fields) != len(FIELDS) or set(fields) != set(FIELDS):
        raise ValueError("Payment CSV requires each of the six supported columns exactly once")
    canonical = [HEADER, COLUMNS]
    for n, line in enumerate(lines[1:], 2):
        cells = _cells(line, delimiter)
        if len(cells) != len(fields):
            raise ValueError(f"Payment CSV line {n}: incorrect column count")
        row = dict(zip(fields, (v.strip() for v in cells)))
        # Keep currency and time exact; no guessing a missing offset, status or exchange rate.
        status = row["status"].upper().replace("’", "'").replace("‘", "'")
        if status not in BOOKED:
            raise ValueError(f"Payment CSV line {n}: status is not explicitly booked")
        row["status"] = "BOOKED"
        if not re.fullmatch(r"[0-9]+[.,][0-9]{2}", row["amount"], re.ASCII):
            raise ValueError(f"Payment CSV line {n}: amount requires two decimal places")
        row["amount"] = row["amount"].replace(",", ".")
        # Normalize literal separators only, not account identifiers or missing characters.
        for field in ("from_account", "to_account"):
            value = row[field]
            if not re.fullmatch(r"[A-Z0-9]+(?: [A-Z0-9]+)*", value, re.ASCII):
                raise ValueError(f"Payment CSV line {n}: unsupported account identifier")
            row[field] = value.replace(" ", "")
        if any("|" in val or "\n" in val or "\r" in val for val in row.values()):
            raise ValueError(f"Payment CSV line {n}: invalid field delimiter")
        canonical.append("|".join(row[key] for key in FIELDS))
    # Reuse exact-money, UTC, duplicate and currency guards instead of a second financial engine.
    try:
        raw = extract_ledger("\n".join(canonical), zone)
    except ValueError as exc:
        raise ValueError(f"Payment CSV invalid: {exc}") from exc
    for event, original in zip(raw["events"], lines[1:], strict=True):
        event["quote"] = original
        event["summary"] = "Booked transfer in structured payment CSV"
    return raw


def source_rows(text: str, zone: str = DEFAULT_TZ) -> dict[int, dict] | None:
    """A valid payment table binds fields to the literal row. An invalid declaration
    returns an empty map (not a permissive fallback to nearby digits)."""
    if not has_payment_header(text):
        return None
    try:
        return {line: event for line, event in enumerate(extract_payment_csv(text, zone)["events"], 2)}
    except ValueError:
        return {}


def row_field_errors(event: dict, source: dict | None) -> list[str]:
    checks = ("amount", "from_account", "to_account", "currency", "at")
    if source is None or event.get("quote") != source["quote"]:
        return list(checks)
    return [key for key in checks if event.get(key) != source[key]]
