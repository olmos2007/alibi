# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Exact readers for the formats banks exchange: SWIFT MT103, SWIFT MT940, ISO 20022 camt.05x (D34).

No model reads these files, so nothing is guessed. A reader takes a file only when every line of it
belongs to the format; a letter that quotes a SWIFT message is still an ordinary document. A file that
declares the format and breaks it is refused with the line. A row that is a real entry but not a
booked transfer between two known accounts (pending, reversed, no counterparty account) is not
dropped: it goes to the review zone with the reason.

What a reader returns is an extraction like any other. extract.normalise() checks every value against
the quoted line again, and bank references decide which rows of several files are one transfer
(payment_refs).

Dates: an entry with a booking time keeps it. Otherwise the value date is used, with a precision of one
day, because it is the date the banks on both sides of a transfer share.
"""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree

from .extract import account_id, norm_name
from .schema import DEFAULT_TZ
from .settings import offset_at

MT103, MT940, CAMT = "structured:swift-mt103", "structured:swift-mt940", "structured:iso20022-camt"
ORIGINS = (MT103, MT940, CAMT)
CAMT_HEADER = "ISO 20022 BANK STATEMENT (camt), one line per transaction"
MAX_ROWS = 20_000

_FIELD = re.compile(r"^:(\d{2}[A-Z]?):(.*)$")
_ENVELOPE = re.compile(r"^(?:\{[1-5]:.*|-\}?|=+.*=*)$")
_LEGAL = re.compile(r"\b(?:llc|ltd|limited|inc|corp|plc|gmbh|ag|sa|sarl|srl|spa|bv|nv|oy|ab|as|jsc|ojsc|cjsc|pjsc|llp|lp|"
                    r"fze|fzco|fz-llc|dmcc|ooo|oao|zao|pao|ao|ооо|оао|зао|пао|ао|mchj|мчж|аж|aj|holdings?)\b\.?", re.I)
_IBAN = re.compile(r"(?<![A-Z0-9])([A-Z]{2}\d{2}[A-Z0-9]{8,30})(?![A-Z0-9])")
_TAGGED = re.compile(r"(?:/IBAN/|/ACCW/|IBAN[+:]\s*|\?31)([A-Z0-9]{8,34})(?![A-Z0-9])")


class BankFormatError(ValueError):
    """The file declares a bank format and breaks it."""


def swift_amount(line: str) -> Decimal | None:
    """The amount of a :32A:, :32B:, :33B: or :61: line; None for any other line. SWIFT writes a decimal
    comma and may leave the decimals out: '5000,' is 5000."""
    m = re.match(r"^\s*:(?:32A:\d{6}[A-Z]{3}|3[23]B:[A-Z]{3}|61:\d{6}(?:\d{4})?R?[CD][A-Z]?)(\d{1,12},\d{0,3})", line)
    return Decimal(m.group(1).replace(",", ".").rstrip(".")) if m else None


# --- SWIFT messages ---
def _messages(text: str) -> list[list[dict]] | None:
    """The messages of a file as fields {tag, value, line, more}; None if a line belongs to none of them.
    A message starts at field :20: (header blocks {1:}...{4:} before it are part of it)."""
    out: list[list[dict]] = []
    envelope: list[str] = []
    current = None                      # the field a continuation line belongs to
    for n, raw in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        line = raw.rstrip()
        m = _FIELD.match(line)
        if m:
            if m.group(1) == "20":
                out.append([])
                if envelope:
                    out[-1].append({"tag": "envelope", "value": " ".join(envelope), "line": n, "more": []})
                    envelope = []
            if not out:
                return None
            current = {"tag": m.group(1), "value": m.group(2).strip(), "line": n, "more": []}
            out[-1].append(current)
        elif _ENVELOPE.match(line):
            current = None
            if line.startswith("{"):
                envelope.append(line)
        elif not line.strip():
            current = None
        elif current is None:
            return None                 # text around the messages: not a pure message file
        else:
            current["more"].append(line.strip())
    return out or None


def _tags(message: list[dict]) -> set[str]:
    return {f["tag"] for f in message}


def _is_mt103(messages) -> bool:
    return bool(messages) and all("32A" in _tags(m) and "61" not in _tags(m) and any(t.startswith("59") for t in _tags(m))
                                  for m in messages)


def _is_mt940(messages) -> bool:
    return bool(messages) and all("25" in _tags(m) and _tags(m) & {"60F", "60M"} for m in messages)


def _name(lines: list[str]) -> str | None:
    """The party name in the lines after an account: only one that says it is a company. Whether another
    name is a person's cannot be read from the message, so it is left to the investigator."""
    for ln in lines[:1]:
        name = re.sub(r"^1/", "", ln).split(",")[0].strip()
        if _LEGAL.search(name) and len(norm_name(name)) >= 4:
            return name
    return None


class _Case:
    """Collects what a reader found, as an extraction."""

    def __init__(self, doc_type: str, title: str, lines: list[str]):
        self.lines, self.entities, self.relations, self.events, self.held = lines, {}, {}, [], []
        self.doc_type, self.title = doc_type, title

    def account(self, number: str) -> str:
        eid = account_id("acct:" + number)
        self.entities.setdefault(eid, {"id": eid, "type": "Account", "name": number})
        return eid

    def company(self, name: str | None, account: str | None, line: int) -> str | None:
        if not name:
            return None
        eid = "org:" + "_".join(norm_name(name).split())
        self.entities.setdefault(eid, {"id": eid, "type": "Organization", "name": name})
        if account:
            self.relations.setdefault((eid, account), {"type": "HOLDS", "from": eid, "to": account,
                                                       "quote": self.lines[line - 1].strip()})
        return eid

    def pay(self, line: int, at: str, precision: int, amount: Decimal, currency: str, src: str, dst: str,
            payer: str | None, payee: str | None, summary: str) -> None:
        parts = [{"id": i, "role": role} for i, role in ((payer, "payer"), (payee, "payee")) if i]
        self.events.append({"kind": "PAYMENT", "at": at, "precision_min": precision, "basis": "record",
                            "amount": float(amount), "currency": currency, "from_account": src, "to_account": dst,
                            "participants": parts, "summary": summary, "line": line, "quote": self.lines[line - 1].strip()})

    def hold(self, line: int, reason: str) -> None:
        self.held.append({"kind": "PAYMENT", "line": line, "quote": self.lines[line - 1].strip(), "reason": reason})

    def raw(self) -> dict:
        return {"doc_type": self.doc_type, "title": self.title, "entities": list(self.entities.values()),
                "relations": list(self.relations.values()), "events": self.events, "held": self.held}


def _date(yymmdd: str, line: int) -> str:
    try:
        return datetime.strptime(yymmdd, "%y%m%d").strftime("%Y-%m-%d")
    except ValueError as e:
        raise BankFormatError(f"line {line}: {yymmdd} is not a date") from e


def _amount(text: str, line: int) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation as e:
        raise BankFormatError(f"line {line}: {text!r} is not an amount") from e
    if not value.is_finite() or value <= 0 or value >= 10**15 or len(value.normalize().as_tuple().digits) > 15:
        raise BankFormatError(f"line {line}: amount {text} is not positive or has more than 15 digits")
    return value


def _party(message: list[dict], prefix: str) -> tuple[str | None, str | None, int]:
    f = next((f for f in message if f["tag"].startswith(prefix)), None)
    if f is None:
        return None, None, 0
    m = re.match(r"^/?([A-Z0-9][A-Z0-9 ]{6,33})$", f["value"], re.I) if f["value"].startswith("/") or f["tag"] == "50F" else None
    return (m.group(1).replace(" ", "").upper() if m else None), _name(f["more"]), f["line"]


def _midnight(day: str, zone: str) -> str:
    """A record with only a date: the start of that day in the time zone of the case."""
    return f"{day}T00:00:00{offset_at(zone, day)}"


def extract_mt103(text: str, zone: str = DEFAULT_TZ) -> dict:
    messages = _messages(text) or []
    case = _Case("swift", "SWIFT MT103", text.splitlines())
    for msg in messages:
        f = next(x for x in msg if x["tag"] == "32A")
        m = re.fullmatch(r"(\d{6})([A-Z]{3})(\d{1,12},\d{0,3})", f["value"])
        if not m:
            raise BankFormatError(f"line {f['line']}: field :32A: must give a date, a currency and an amount")
        day, amount = _date(m.group(1), f["line"]), _amount(m.group(3).replace(",", ".").rstrip("."), f["line"])
        src, payer, src_line = _party(msg, "50")
        dst, payee, dst_line = _party(msg, "59")
        if not src or not dst:
            case.hold(f["line"], "the message gives no account for the " + ("ordering customer" if not src else "beneficiary"))
            continue
        a, b = case.account(src), case.account(dst)
        case.pay(f["line"], _midnight(day, zone), 1440, amount, m.group(2), a, b,
                 case.company(payer, a, src_line), case.company(payee, b, dst_line), "Transfer ordered by SWIFT MT103")
    return case.raw()


_LINE61 = re.compile(r"(\d{6})(\d{4})?(R?[CD])([A-Z])?(\d{1,12},\d{0,3})([A-Z][A-Z0-9]{3})(.*)")


def _own_account(value: str, currency: str) -> str:
    own = re.sub(r"[^A-Z0-9]", "", value.upper())
    return own[:-3] if own.endswith(currency) and own[:-3][-1:].isdigit() else own


def extract_mt940(text: str, zone: str = DEFAULT_TZ) -> dict:
    messages = _messages(text) or []
    case = _Case("bank_statement", "SWIFT MT940 statement", text.splitlines())
    for msg in messages:
        f25 = next(x for x in msg if x["tag"] == "25")
        f60 = next(x for x in msg if x["tag"] in ("60F", "60M"))
        m = re.fullmatch(r"[CD]\d{6}([A-Z]{3})\d{1,12},\d{0,3}", f60["value"])
        if not m:
            raise BankFormatError(f"line {f60['line']}: opening balance :{f60['tag']}: is not readable")
        currency, own = m.group(1), _own_account(f25["value"], m.group(1))
        if len(re.sub(r"\D", "", own)) < 4:
            raise BankFormatError(f"line {f25['line']}: field :25: gives no account number")
        for i, f in enumerate(msg):
            if f["tag"] != "61":
                continue
            m = _LINE61.fullmatch(f["value"])
            if not m:
                raise BankFormatError(f"line {f['line']}: statement line :61: is not readable")
            day, mark = _date(m.group(1), f["line"]), m.group(3)
            amount = _amount(m.group(5).replace(",", ".").rstrip("."), f["line"])
            if mark.startswith("R"):
                case.hold(f["line"], "a reversal: it cancels an earlier entry and is not a transfer")
                continue
            info = msg[i + 1] if i + 1 < len(msg) and msg[i + 1]["tag"] == "86" else None
            other = _counterparty([info["value"], *info["more"]] if info else [], own)
            if not other:
                case.hold(f["line"], "the statement line does not name one counterparty account")
                continue
            here, there = case.account(own), case.account(other)
            src, dst = (here, there) if mark == "D" else (there, here)
            case.pay(f["line"], _midnight(day, zone), 1440, amount, currency, src, dst, None, None,
                     f"{'Debit' if mark == 'D' else 'Credit'} on a SWIFT MT940 statement")
    return case.raw()


def _counterparty(info: list[str], own: str) -> str | None:
    """The one account the information field names besides the statement's own; None if none or several."""
    joined = " ".join(info).upper()
    tagged = {m.group(1) for m in _TAGGED.finditer("".join(info).upper())} | {m.group(1) for m in _TAGGED.finditer(joined)}
    found = {a for a in (tagged or {m.group(1) for m in _IBAN.finditer(joined)}) if a != own and len(re.sub(r"\D", "", a)) >= 4}
    return found.pop() if len(found) == 1 else None


# --- ISO 20022 ---
def _local(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _at(el, path: str):
    """First descendant by local names: 'Acct/Id/IBAN'. The namespace changes with every version."""
    for step in path.split("/"):
        el = next((c for c in el if _local(c) == step), None) if el is not None else None
    return el


def _text(el, *paths: str) -> str:
    for p in paths:
        hit = _at(el, p) if el is not None else None
        if hit is not None and (hit.text or "").strip():
            return re.sub(r"[\s|]+", " ", hit.text).strip()
    return ""


def _account_of(el) -> str:
    return re.sub(r"[^A-Z0-9]", "", _text(el, "Id/IBAN", "Id/Othr/Id").upper()) if el is not None else ""


def camt_text(data: bytes, name: str = "statement") -> str:
    """A camt.052/053/054 file as text lines, so every quote points to a line a person can read.

    One transaction is one line of values the bank's fields give. Free text a payer can write (names,
    remittance information) goes on the line below it, never next to the amount and the accounts."""
    from .documents import UnreadableDocument
    head = data[:4096].lower()
    if b"<!doctype" in data.lower() or b"<!entity" in head:
        raise UnreadableDocument(f"{name}: XML with a document type definition is not accepted")
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as e:
        raise UnreadableDocument(f"{name}: not a readable XML file ({e})") from e
    body = next((c for c in root if _local(c) in ("BkToCstmrStmt", "BkToCstmrAcctRpt", "BkToCstmrDbtCdtNtfctn")), None)
    if _local(root) != "Document" or body is None:
        raise UnreadableDocument(f"{name}: XML is read only as an ISO 20022 bank statement (camt.052, camt.053, camt.054)")
    out = [CAMT_HEADER]
    for stmt in (c for c in body if _local(c) in ("Stmt", "Rpt", "Ntfctn")):
        acct = _at(stmt, "Acct")
        own, ccy = _account_of(acct), _text(acct, "Ccy")
        out += ["", f"Statement: {_text(stmt, 'Id') or '-'} | Account: {own or '-'} | Currency: {ccy or '-'}"
                    + (f" | Owner: {_text(acct, 'Ownr/Nm')}" if _text(acct, "Ownr/Nm") else "")]
        for ntry in (c for c in stmt if _local(c) == "Ntry"):
            out += _entry_lines(ntry, own)
            if len(out) > 3 * MAX_ROWS:
                raise UnreadableDocument(f"{name}: more than {MAX_ROWS} transactions; split the statement")
    return "\n".join(out)


def _entry_lines(ntry, own: str) -> list[str]:
    side = _text(ntry, "CdtDbtInd")
    status = _text(ntry, "Sts/Cd", "Sts") or "-"
    booked = _text(ntry, "BookgDt/DtTm")
    when = booked or _text(ntry, "ValDt/Dt") or _text(ntry, "BookgDt/Dt") or _text(ntry, "ValDt/DtTm") or "-"
    details = [t for d in ntry if _local(d) == "NtryDtls" for t in d if _local(t) == "TxDtls"]
    lines = []
    for tx in details or [None]:
        amt = _at(tx, "Amt") if tx is not None else None
        if amt is None and tx is not None:
            amt = _at(tx, "AmtDtls/TxAmt/Amt")
        if amt is None and len(details) <= 1:
            amt = _at(ntry, "Amt")
        value = f"{(amt.text or '').strip()} {amt.get('Ccy', '-')}" if amt is not None else "- -"
        parties = _at(tx, "RltdPties") if tx is not None else None
        other = _account_of(_at(parties, "CdtrAcct" if side == "DBIT" else "DbtrAcct")) if parties is not None else ""
        src, dst = (own, other) if side == "DBIT" else (other, own)
        refs = [("EndToEndId", _text(tx, "Refs/EndToEndId")), ("UETR", _text(tx, "Refs/UETR")),
                ("ref", _text(tx, "Refs/AcctSvcrRef") or _text(ntry, "AcctSvcrRef"))]
        kind = "REVERSAL" if _text(ntry, "RvslInd").lower() in ("true", "1") else side or "-"
        lines += ["", " | ".join([when, kind, value, f"from {src or '-'}", f"to {dst or '-'}", status,
                                  *(f"{k}: {v}" for k, v in refs if v)])]
        names = [("payer", _text(parties, "Dbtr/Nm", "Dbtr/Pty/Nm")), ("payee", _text(parties, "Cdtr/Nm", "Cdtr/Pty/Nm")),
                 ("information", _text(tx, "RmtInf/Ustrd"))]
        note = " | ".join(f"{k}: {v[:140]}" for k, v in names if v)
        if note:
            lines.append("    " + note)
    return lines


_CAMT_ROW = re.compile(r"(\S+) \| (DBIT|CRDT|REVERSAL|-) \| (\S+) ([A-Z]{3}|-) \| from ([A-Z0-9]+|-) \| to ([A-Z0-9]+|-) \| (\S+)(?: \| .*)?")


def extract_camt(text: str, zone: str = DEFAULT_TZ) -> dict:
    lines = text.splitlines()
    case = _Case("bank_statement", "ISO 20022 camt statement", lines)
    own_account = owner = None
    for n, line in enumerate(lines, 1):
        if m := re.match(r"Statement: .*?\| Account: ([A-Z0-9]+|-) \| Currency: \S+(?: \| Owner: (.*))?$", line):
            own_account = case.account(m.group(1)) if m.group(1) != "-" else None
            owner = case.company(_name([m.group(2) or ""]), own_account, n) if own_account else None
            continue
        if n == 1 or not line.strip() or line.startswith("    "):
            continue
        m = _CAMT_ROW.fullmatch(line)
        if not m:
            raise BankFormatError(f"line {n}: transaction is not readable")
        when, side, value, ccy, src, dst, status = m.groups()
        problem = ("a reversal: it cancels an earlier entry and is not a transfer" if side == "REVERSAL" else
                   f"not booked (status {status})" if status != "BOOK" else
                   "the entry has no date" if when == "-" else
                   "the entry gives no amount of its own" if value == "-" or ccy == "-" else
                   "the entry does not say whether money came in or went out" if side == "-" else
                   "the entry does not name both accounts" if "-" in (src, dst) else None)
        if problem:
            case.hold(n, problem)
            continue
        exact = "T" in when
        try:
            at = datetime.fromisoformat(when)
        except ValueError as e:
            raise BankFormatError(f"line {n}: {when} is not a date") from e
        stamp = (when if at.tzinfo else when + offset_at(zone, at)) if exact else _midnight(when[:10], zone)
        a, b = case.account(src), case.account(dst)
        note = lines[n].strip() if n < len(lines) and lines[n].startswith("    ") else ""
        named = dict(p.split(": ", 1) for p in note.split(" | ") if ": " in p)
        payer = owner if side == "DBIT" and owner else case.company(_name([named.get("payer", "")]), None, n)
        payee = owner if side == "CRDT" and owner else case.company(_name([named.get("payee", "")]), None, n)
        case.pay(n, stamp, 0 if exact else 1440, _amount(value, n), ccy, a, b, payer, payee,
                 f"{'Debit' if side == 'DBIT' else 'Credit'} on an ISO 20022 statement")
    return case.raw()


def reader_for(text: str):
    """(origin, reader) if the whole text is one of the formats, else None. Cheap for other documents."""
    if text.startswith(CAMT_HEADER):
        return CAMT, extract_camt
    if ":20:" not in text:
        return None
    messages = _messages(text)
    if _is_mt940(messages):
        return MT940, extract_mt940
    if _is_mt103(messages):
        return MT103, extract_mt103
    return None
