# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Bank references of a payment, read from the document itself (ALIBI 2.0 plan, M06; decision D33).

Two transfers can have the same accounts, amount and day. What tells them apart is the reference the
bank gave them, so it decides whether two documents record one transfer or two. A reference is read
from the quoted line, or from the SWIFT message the line belongs to; a model is never asked for it.

Schemes, from the strongest:
- uetr   unique end-to-end transaction reference (a UUID): one per transfer, the same in every bank;
- e2e    end-to-end id given by the payer (ISO 20022 EndToEndId): the same in every bank;
- swift  sender's reference, field :20: of the message;
- orig   the reference a beneficiary's statement repeats for an incoming payment. Often the sender's :20:,
         sometimes another one, so an equal value proves one transfer and a different one proves nothing;
- ref    a reference written on a statement line ("ref A-1", "TRN 8837261"): each bank may give its own.
Only references of one scheme are compared: a SWIFT :20: next to a statement's own number says nothing.
"""
from __future__ import annotations

import re

STRONG = ("uetr", "e2e", "swift")        # the same value names the same transfer, whatever the hour or day
SCHEMES = STRONG + ("orig", "ref")

_VALUE = r"([^\W_][\w/\-]{1,34})"
# Cyrillic letters that look like Latin ones: a clerk types 'ТХ-77' or 'TX-77' for the same reference
_LOOKALIKE = str.maketrans("АВЕКМНОРСТУХ", "ABEKMHOPCTYX")
_UETR = re.compile(r"(?<![0-9A-Za-z-])([0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})(?![0-9A-Za-z-])", re.I)
_E2E = re.compile(rf"(?:\b(?:end[- ]?to[- ]?end(?:[- ]?id)?|e2e(?:[- ]?id)?)\b\s*[:#=]?\s*|\bEREF[+/:]\s*){_VALUE}", re.I)
_REF = re.compile(rf"(?<![^\W\d_])(?:ref(?:erence)?|trn|txn|rrn|transaction\s+(?:id|no|number)|реф(?:еренс)?|"
                  rf"номер\s+(?:операции|транзакции))\b\.?\s*(?:no\b|id\b|number\b|№)?\.?\s*[:#=]?\s*{_VALUE}", re.I)
# "contract ref C-2026-031", "invoice ref 77": the reference of something else, not of the transfer
_OTHER = re.compile(r"(?:contract|agreement|invoice|inv|booking|statement|compliance|order|po|case|договор\w*|"
                    r"сч[её]т\w*|заказ\w*)\.?\s*$", re.I)


def _clean(value: str) -> str:
    return re.sub(r"[\W_]", "", value.upper().translate(_LOOKALIKE))


def payment_references(lines: list[str], line: int | None, span: int = 1) -> dict[str, str]:
    """{scheme: value} for the payment quoted on `line` (1-based). A scheme with two different values on
    the same lines is left out: nothing says which one belongs to this payment."""
    if not line or not 1 <= line <= len(lines):
        return {}
    from .money_checks import _swift_block
    li = line - 1
    own = "\n".join(lines[li:li + max(1, span)])
    found: dict[str, set[str]] = {}

    def add(scheme: str, value: str) -> None:
        value = value.split("/")[0] if scheme == "e2e" and value.count("/") else value   # '/EREF/X1/ORDP/...'
        if any(c.isdigit() for c in value):              # 'ref payment', 'NOTPROVIDED' name nothing
            found.setdefault(scheme, set()).add(_clean(value))
    text = own
    if m := re.match(r"^\s*:61:\d{6}(?:\d{4})?(R?[CD])[A-Z]?\d+,\d*[A-Z][A-Z0-9]{3}(.*?)(?://(.*))?$", lines[li]):
        # a statement line (MT940): on a debit the customer's reference is field :20: of the order it
        # carried out; the part after '//' is the bank's own. Field :20: here numbers the statement.
        if m.group(1) in ("D", "C") and m.group(2).strip().upper() != "NONREF":
            add("swift" if m.group(1) == "D" else "orig", m.group(2))
        if m.group(3):
            add("ref", m.group(3))
        own = ""
        for ln in lines[li + 1:]:
            if re.match(r"^\s*(?::(?!86:)|-|=|$)", ln):
                break
            own += ln.strip() + " "
        text = own
    elif lines[li].lstrip().startswith(":"):
        block = _swift_block(lines, li)
        text = "\n".join([*block, own])
        for ln in block:
            if m := re.match(r"^\s*:20:\s*(\S.*?)\s*$", ln):
                add("swift", m.group(1))
    for m in _UETR.finditer(text):
        add("uetr", m.group(1))
    for m in _E2E.finditer(text):
        add("e2e", m.group(1))
    for m in _REF.finditer(own):
        if not _OTHER.search(own[:m.start()]) and not _UETR.match(m.group(1)):
            add("ref", m.group(1))
    return {s: next(iter(v)) for s, v in found.items() if len(v) == 1}


def compare(a: dict[str, str], b: dict[str, str]) -> tuple[str, str | None]:
    """('same' | 'different' | 'unknown', the scheme that decided). The strongest scheme both give decides."""
    for scheme in SCHEMES:
        if scheme == "orig":
            if {a.get("swift"), a.get("orig")} & {b.get("swift"), b.get("orig")} - {None}:
                return "same", "swift"
        elif a.get(scheme) and b.get(scheme):
            return ("same" if a[scheme] == b[scheme] else "different"), scheme
    return "unknown", None


def index_scheme(scheme: str) -> str:
    """The scheme a reference is looked up under: a repeated sender's reference is found as one."""
    return "swift" if scheme == "orig" else scheme


def as_text(refs: dict[str, str] | None) -> str | None:
    """'swift:OT26033001 uetr:...' as stored on the source edge; None when the document gives none."""
    return " ".join(f"{s}:{refs[s]}" for s in SCHEMES if (refs or {}).get(s)) or None


def from_text(text: str | None) -> dict[str, str]:
    out = {}
    for part in (text or "").split():
        scheme, _, value = part.partition(":")
        if scheme in SCHEMES and value:
            out[scheme] = value
    return out
