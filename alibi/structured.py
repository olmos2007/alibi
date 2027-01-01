# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Which files are read exactly, without a model: one routing table for `build`, `add` and `investigate`."""
from __future__ import annotations

from pathlib import Path

from . import bank_formats, structured_csv, structured_ledger
from .schema import DEFAULT_TZ

ROW_ORIGINS = (structured_ledger.ORIGIN, structured_csv.ORIGIN)      # formats without a bank reference
# how `build` looks for an exact format: the named one only, or any of them
EXACT_SOURCES = {"structured_ledger": "structured_ledger", "structured_csv": "structured_csv", "auto": "auto", "llm": "auto", "records": "auto",
                 "cache": "auto"}
LABELS = {structured_ledger.ORIGIN: "structured ledger, parsed without a model",
          structured_csv.ORIGIN: "payment CSV, parsed without a model",
          bank_formats.MT103: "SWIFT MT103 messages, parsed without a model",
          bank_formats.MT940: "SWIFT MT940 statement, parsed without a model",
          bank_formats.CAMT: "ISO 20022 statement, parsed without a model"}


def is_ledger(text: str) -> bool:
    return text.partition("\n")[0].lstrip("\ufeff").strip() == structured_ledger.HEADER


def read_exact(path: Path, text: str, source: str = "auto", *, parse_ledger=None, zone: str = DEFAULT_TZ) -> tuple[str, dict] | None:
    """(origin, extraction) if a file is in a format with an exact reader; None if a model must read it.
    A file that declares such a format and breaks it raises ValueError: it never falls back to a model.
    `zone`: the time zone of the case, for a record that gives only a date and for the day of a transfer."""
    if source == "structured_ledger" or (source == "auto" and is_ledger(text)):
        return structured_ledger.ORIGIN, (parse_ledger or structured_ledger.extract_ledger)(text, zone)
    if source == "structured_csv" or (source == "auto" and structured_csv.looks_like_payment_csv(path, text)):
        return structured_csv.ORIGIN, structured_csv.extract_payment_csv(text, zone)
    if source == "auto" and (found := bank_formats.reader_for(text)):
        origin, reader = found
        try:
            return origin, reader(text, zone)
        except bank_formats.BankFormatError as e:
            raise bank_formats.BankFormatError(f"{path.name}: {e}") from e
    return None


def signatures(raw: dict, zone: str = DEFAULT_TZ) -> list[tuple]:
    """Transfers of a format without references: the same one twice cannot be told from a copy."""
    from .extract import case_day
    return [(e["from_account"], e["to_account"], e["amount"], e["currency"], case_day(e["at"], zone)) for e in raw["events"]]


def check_exact(origin: str, raw: dict, norm: dict) -> None:
    """Rows of a ledger or a payment CSV must reach the graph unchanged. A bank message keeps the ordinary
    path: a row the shared checks object to goes to the review zone."""
    if origin in ROW_ORIGINS:
        structured_ledger.check_ledger_normalisation(raw, norm)
