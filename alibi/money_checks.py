# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Checks of a money fact against the structure of its document (audit A5).

A quote that exists does not prove who paid whom. Bank documents say it in their layout, so these
checks read it there; each check that cannot find the structure it needs says nothing (no reason),
so a document of another layout is not penalised, only not checked this way:

- statement: the amount stands in the Debit or the Credit column; the statement's own account
  (its header "Account : ...") must then be the account the money leaves or enters;
- SWIFT MT103: the accounts of :50 (ordering customer) and :59 (beneficiary) in the same message
  must be the accounts the money leaves and enters;
- table with "approved by" / "requested by" / "posted by" columns: the participant with that role
  must be named in that cell of the quoted row;
- account holders: a payer must not be the known holder of the receiving account, a payee not the
  known holder of the sending account;
- participants must be named on the quoted line, the two lines around it, or the document header.
"""
from __future__ import annotations

import re

from .extract import _MONEY, mentioned, money_values, norm_name

HEADER_LINES = 12
DEBIT_WORDS = ("debit", "дебет", "расход", "chiqim", "withdrawals")
CREDIT_WORDS = ("credit", "кредит", "приход", "kirim", "deposits")
ROLE_COLUMNS = {"approver": ("approved by", "approver"), "requester": ("requested by", "requester"),
                "poster": ("posted by", "poster")}
_ACCOUNT_LINE = re.compile(r"^\s*(?:account|сч[её]т|hisob raqami)(?:\s*(?:no\.?|number|№))?\s*:\s*(.+)$", re.I)
_HOLDER_LINE = re.compile(r"^\s*(?:account holder|владелец сч[её]та|hisob egasi)\s*:\s*(.+)$", re.I)


def acct_key(s: str | None) -> str:
    """'acct:uz44ttrb0000100000452201', 'UZ44 TTRB 0000 1000 0045 2201', '/UZ44...' -> one key."""
    return re.sub(r"[^0-9a-z]", "", (s or "").lower().split("acct:")[-1])


def _first_field(rest: str) -> str:
    return re.split(r"\s{2,}", rest.strip())[0]


def statement_header(lines: list[str]) -> tuple[str, str]:
    """(own account key, holder name) from the first lines of a statement, '' if not stated."""
    acct = holder = ""
    for ln in lines[:HEADER_LINES]:
        if not acct and (m := _ACCOUNT_LINE.match(ln)):
            acct = acct_key(_first_field(m.group(1)))
        if not holder and (m := _HOLDER_LINE.match(ln)):
            holder = _first_field(m.group(1))
    return acct, holder


def _span_gap(a: tuple[int, int], b: tuple[int, int]) -> int:
    return max(0, max(a[0], b[0]) - min(a[1], b[1]))


def statement_side(lines: list[str], li: int, amount) -> str | None:
    """'debit' or 'credit' if the quoted row puts `amount` under one of those column headers."""
    if amount is None:
        return None
    header = None
    for h in range(li - 1, max(-1, li - 60), -1):
        low = lines[h].lower()
        d = next((m.span() for w in DEBIT_WORDS for m in re.finditer(rf"\b{w}\b", low)), None)
        c = next((m.span() for w in CREDIT_WORDS for m in re.finditer(rf"\b{w}\b", low)), None)
        if d and c:
            header = (d, c)
            break
    if header is None:
        return None
    row = lines[li]
    for m in _MONEY.finditer(row):
        vals = money_values(m.group(0))
        if vals and abs(vals[0] - abs(float(amount))) < 0.01:
            gd, gc = _span_gap(m.span(1), header[0]), _span_gap(m.span(1), header[1])
            if gd != gc:
                return "debit" if gd < gc else "credit"
    return None


def _swift_block(lines: list[str], li: int) -> list[str]:
    start = next((i for i in range(li, -1, -1) if lines[i].startswith("===")), -1) + 1
    end = next((i for i in range(li + 1, len(lines)) if lines[i].startswith("===")), len(lines))
    # messages copied one after another without a separator: each starts at its sender's reference, :20:
    firsts = [i for i in range(start, end) if lines[i].lstrip().startswith(":20:")]
    if len(firsts) > 1:
        start = max((i for i in firsts if i <= li), default=start)
        end = min((i for i in firsts if i > li), default=end)
    return lines[start:end]


def swift_accounts(lines: list[str], li: int) -> tuple[str, str]:
    """(ordering account, beneficiary account) of the MT103 message holding line li, '' if absent."""
    if not lines[li].lstrip().startswith(":"):
        return "", ""
    block = _swift_block(lines, li)
    found = {}
    for ln in block:
        if m := re.match(r"^:(50[AFK]?|59[AF]?):/?(\S+)", ln.strip()):
            found.setdefault(m.group(1)[:2], acct_key(m.group(2)))
    return found.get("50", ""), found.get("59", "")


def _cell(lines: list[str], li: int, labels) -> tuple[str, str] | None:
    """(column label, cell text) of the quoted '|' row under a header naming one of `labels`."""
    row = lines[li]
    if "|" not in row:
        return None
    cells = row.split("|")
    for h in range(li - 1, max(-1, li - 40), -1):
        if re.fullmatch(r"[\s\-+=|:]*", lines[h]):      # '----+----' rule under the header
            continue
        if "|" not in lines[h]:
            return None
        head = [c.strip().lower() for c in lines[h].split("|")]
        hit = next((i for i, c in enumerate(head) for lab in labels if c == lab or c.startswith(lab)), None)
        if hit is not None:
            return (head[hit], cells[hit]) if len(head) == len(cells) else None
    return None


def _named_in(eid: str, registry, text: str) -> bool:
    return mentioned(eid, registry, norm_name(text), re.sub(r"\D", "", text))


def money_fact_checks(ev: dict, lines: list[str], registry) -> list[str]:
    """Reasons to hold back a money fact the document's structure contradicts (empty: no objection)."""
    return [reason for _, reason in money_field_checks(ev, lines, registry)]


def money_field_checks(ev: dict, lines: list[str], registry, confirmed: set | None = None) -> list[tuple[str, str]]:
    """The same checks as money_fact_checks, each objection with the field it is about: (field, reason).
    `confirmed`, if given, receives "role:<participant id>" for each participant found in the column the
    quoted row names for its role."""
    if not ev.get("line"):
        return []
    li = ev["line"] - 1
    reasons: list[tuple[str, str]] = []
    src, dst = acct_key(ev.get("from_account")), acct_key(ev.get("to_account"))
    parts = ev.get("participants") or []

    # people: near the quoted line (in a SWIFT copy: its message) or in the document header,
    # not just anywhere in the document
    near = "\n".join(lines[max(0, li - 2):li + 3])
    if lines[li].lstrip().startswith(":"):
        near += "\n" + "\n".join(_swift_block(lines, li))
    head = "\n".join(lines[:min(HEADER_LINES, max(0, li - 2))])     # the header above, not the rows below
    for p in parts:
        if not _named_in(p["id"], registry, near) and not _named_in(p["id"], registry, head):
            reasons.append(("participants", f"{p['role']} {p['id']} is not named on or near the quoted line, nor in the header"))

    if ev["kind"] == "PAYMENT":
        own, holder_name = statement_header(lines)
        side = statement_side(lines, li, ev.get("amount")) if own else None
        if side == "debit" and src and src != own:
            reasons.append(("from_account", f"the statement books this amount as a debit of its own account ({own}), "
                                            f"but the payment is said to leave {ev['from_account']}"))
        if side == "credit" and dst and dst != own:
            reasons.append(("to_account", f"the statement books this amount as a credit to its own account ({own}), "
                                          f"but the payment is said to enter {ev['to_account']}"))
        entry = re.match(r"^\s*:61:\d{6}(?:\d{4})?([CD])", lines[li])
        if entry:
            own = next((acct_key(ln.strip()[4:]) for ln in reversed(lines[:li]) if ln.lstrip().startswith(":25:")), "")
            field_, acct, word = ("from_account", src, "debit") if entry.group(1) == "D" else ("to_account", dst, "credit")
            if own and acct and not own.startswith(acct):          # ':25:' may end in the currency
                reasons.append((field_, f"the MT940 line is a {word} of the statement's account ({own}), not of {ev[field_]}"))
        ordering, beneficiary = swift_accounts(lines, li) if not entry else ("", "")
        if ordering and src and src != ordering:
            reasons.append(("from_account", f"the SWIFT message's ordering account (:50) is {ordering}, not {ev['from_account']}"))
        if beneficiary and dst and dst != beneficiary:
            reasons.append(("to_account", f"the SWIFT message's beneficiary account (:59) is {beneficiary}, not {ev['to_account']}"))

        holders = {k: set(v) for k, v in registry.holders.items()}
        if own and holder_name:
            hit = registry.alias_index.get(norm_name(holder_name), set())
            if len(hit) == 1:
                holders.setdefault(own, set()).update(hit)
        for p in parts:
            if p["role"] == "payer" and p["id"] in holders.get(dst, ()) and p["id"] not in holders.get(src, ()):
                reasons.append(("roles", f"payer {p['id']} holds the receiving account"))
            if p["role"] == "payee" and p["id"] in holders.get(src, ()) and p["id"] not in holders.get(dst, ()):
                reasons.append(("roles", f"payee {p['id']} holds the sending account"))

    for p in parts:
        labels = ROLE_COLUMNS.get(p["role"])
        cell = _cell(lines, li, labels) if labels else None
        if cell and not _named_in(p["id"], registry, cell[1]):
            reasons.append(("roles", f"{p['role']} {p['id']} is not in the '{cell[0]}' column of the quoted row"))
        elif cell and confirmed is not None:
            confirmed.add("role:" + p["id"])
    return reasons
