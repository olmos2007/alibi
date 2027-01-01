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
- table or record with "approved by" / "requested by" / "posted by" columns or fields (layout.py): the
  participant with that role must be named in that cell of the quoted row or in that field of its record;
- account holders: a payer must not be the known holder of the receiving account, a payee not the
  known holder of the sending account;
- participants must be named on the quoted line, the two lines around it, the record of 'Name: value' lines
  it belongs to, or the document header;
- a statement row speaks for itself: its counterparty and, where the statement has a column for it, the
  counterparty's account must stand on that row, not on the row above or below (D38);
- in a SWIFT message the payer must not be the party of :59, nor the payee the party of :50.
"""
from __future__ import annotations

import re

from .extract import _MONEY, mentioned, money_values, norm_name
from .inflect import DocWords
from .layout import DocLayout, pairs_in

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


def statement_header(lines: list[str], li: int | None = None, layout: DocLayout | None = None) -> tuple[str, str]:
    """(own account key, holder name) from the first lines of a statement, '' if not stated. A document may hold the
    statements of several accounts one after another: the row on line `li` (from 0) belongs to the account named
    between its table and the table above it, or, if none is named there, to the same one as the table above."""
    if layout is None or li is None:
        return _own_account(lines[:HEADER_LINES])
    at = (layout.rows[li + 1][0].rows[0].line if li + 1 in layout.rows else li + 1)
    if at not in layout.own_accounts:
        block, before = layout.above(at)
        named = _own_account([lines[n - 1] for n in block][-HEADER_LINES:]) if before else ("", "")
        layout.own_accounts[at] = named if named[0] else statement_header(lines, before.rows[0].line - 1, layout) if before else _own_account(lines[:HEADER_LINES])
    return layout.own_accounts[at]


def _own_account(lines: list[str]) -> tuple[str, str]:
    acct = holder = ""
    for ln in lines[:HEADER_LINES]:
        if not acct and (m := _ACCOUNT_LINE.match(ln)):
            acct = acct_key(_first_field(m.group(1)))
        if not holder and (m := _HOLDER_LINE.match(ln)):
            holder = _first_field(m.group(1))
    if not acct or not holder:          # 'Account    KG10 0901 ...', 'Client ..... X': fields without a colon
        for n, ln in enumerate(lines[:HEADER_LINES], 1):
            for p in pairs_in(ln, n):
                if not acct and p.field == "account" and re.search(r"(?:\d[ -]?){8}", p.value):
                    acct = acct_key(_first_field(p.value))
                elif not holder and p.field == "account_holder":
                    holder = _first_field(p.value)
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


def _entry_block(lines: list[str], li: int) -> list[str]:
    """A statement line :61: of an MT940 with its information field :86:, not the whole statement."""
    end = li + 1
    while end < len(lines) and end < li + 12 and not re.match(r"^\s*(?::(?!86:)|-\}?\s*$|=)", lines[end]):
        end += 1
    return lines[li:end]


def statement_accounts(lines: list[str]) -> list[str]:
    """For every line, the account of the MT940 statement it belongs to (field :25: above it), '' if none."""
    out, own = [], ""
    for ln in lines:
        text = ln.lstrip()
        own = acct_key(text[4:]) if text.startswith(":25:") else "" if text.startswith(":20:") else own
        out.append(own)
    return out


def _swift_block(lines: list[str], li: int) -> list[str]:
    if lines[li].lstrip().startswith(":61:"):
        return _entry_block(lines, li)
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


def swift_parties(lines: list[str], li: int) -> tuple[str, str]:
    """The text of fields :50 and :59 (account, name, address) of the message holding line li."""
    out, field = {"50": [], "59": []}, None
    for ln in _swift_block(lines, li):
        if m := re.match(r"^\s*:(\d{2})[A-Z]?:(.*)$", ln):
            field, ln = m.group(1), m.group(2)
        if field in out:
            out[field].append(ln)
    return "\n".join(out["50"]), "\n".join(out["59"])


# an IBAN, or another account number of 12 digits or more, as documents print them
_ACCOUNT_NUMBER = re.compile(r"(?<![A-Za-z0-9])(?:[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{2,4}){2,8}|\d(?:[ -]?\d){11,29})(?![A-Za-z0-9])")
_ACCOUNT_WORD = re.compile(r"\baccount\b|\biban\b|\bacct\b|сч[её]т|hisob", re.I)


def _row(lines: list[str], li: int, layout: DocLayout) -> str:
    """The quoted row and the lines it is wrapped onto: the ones the table's layout gives to it, or indented
    ones with no date or amount of their own."""
    if hit := layout.rows.get(li + 1):
        return "\n".join(lines[n - 1] for n in sorted({*hit[1].lines(), li + 1}))
    out = [lines[li]]
    for ln in lines[li + 1:li + 3]:
        if not ln.strip() or not ln[:1].isspace() or money_values(ln) or re.search(r"\d{1,4}[./-]\d{1,2}[./-]\d{2,4}", ln):
            break
        out.append(ln)
    return "\n".join(out)


def _has_account_column(lines: list[str], li: int) -> bool:
    """Does the header of the Debit/Credit table name a column for the other side's account?"""
    for h in range(li - 1, max(-1, li - 60), -1):
        low = lines[h].lower()
        if any(re.search(rf"\b{w}\b", low) for w in DEBIT_WORDS) and any(re.search(rf"\b{w}\b", low) for w in CREDIT_WORDS):
            return bool(_ACCOUNT_WORD.search(low))
    return False


def cell_of(layout: DocLayout, line: int, field: str) -> tuple[str, str] | None:
    """(title, text) of the cell or field with this meaning in the table row or the record of a line (from 1)."""
    if hit := layout.rows.get(line):
        table, row = hit
        i = table.column(field)
        return (table.titles[i].strip().lower(), table.cell(row, i)) if i is not None and table.cell(row, i) else None
    rec = layout.record_at(line)
    pair = rec.get(field) if rec else None
    return (pair.key.lower(), pair.value) if pair else None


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
    return mentioned(eid, registry, norm_name(text), re.sub(r"\D", "", text), DocWords(text))


def money_fact_checks(ev: dict, lines: list[str], registry) -> list[str]:
    """Reasons to hold back a money fact the document's structure contradicts (empty: no objection)."""
    return [reason for _, reason in money_field_checks(ev, lines, registry)]


def money_field_checks(ev: dict, lines: list[str], registry, confirmed: set | None = None,
                       _accounts=None, _layout: DocLayout | None = None) -> list[tuple[str, str]]:
    """The same checks as money_fact_checks, each objection with the field it is about: (field, reason).
    `confirmed`, if given, receives "role:<participant id>" for each participant found in the column the
    quoted row names for its role."""
    if not ev.get("line"):
        return []
    li = ev["line"] - 1
    reasons: list[tuple[str, str]] = []
    src, dst = acct_key(ev.get("from_account")), acct_key(ev.get("to_account"))
    parts = ev.get("participants") or []
    layout = _layout or DocLayout(lines)

    # people: near the quoted line (in a SWIFT copy: its message; in a block of fields: that block) or in
    # the document header, not just anywhere in the document
    near = "\n".join(lines[max(0, li - 2):li + 3])
    if rec := layout.record_at(li + 1):
        near += "\n" + "\n".join(lines[rec.first - 1:rec.last])
    if lines[li].lstrip().startswith(":"):
        near += "\n" + "\n".join(_swift_block(lines, li))
    head = "\n".join(lines[:min(HEADER_LINES, max(0, li - 2))])     # the header above, not the rows below
    for p in parts:
        if not _named_in(p["id"], registry, near) and not _named_in(p["id"], registry, head):
            reasons.append(("participants", f"{p['role']} {p['id']} is not named on or near the quoted line, nor in the header"))

    if ev["kind"] == "PAYMENT":
        own, holder_name = statement_header(lines, li, layout)
        side = statement_side(lines, li, ev.get("amount")) if own else None
        if side == "debit" and src and src != own:
            reasons.append(("from_account", f"the statement books this amount as a debit of its own account ({own}), "
                                            f"but the payment is said to leave {ev['from_account']}"))
        if side == "credit" and dst and dst != own:
            reasons.append(("to_account", f"the statement books this amount as a credit to its own account ({own}), "
                                          f"but the payment is said to enter {ev['to_account']}"))
        if side:
            row = _row(lines, li, layout)
            holder = {p["id"] for p in parts if holder_name and _named_in(p["id"], registry, holder_name)}
            for p in parts:
                if p["role"] == ("payee" if side == "debit" else "payer") and p["id"] not in holder \
                        and not _named_in(p["id"], registry, row):
                    reasons.append(("participants", f"{p['role']} {p['id']} is not named on the quoted row of the statement"))
            field_, acct = ("to_account", dst) if side == "debit" else ("from_account", src)
            if acct and acct not in acct_key(row) and (_has_account_column(lines, li) or _ACCOUNT_NUMBER.search(row)):
                reasons.append((field_, f"the quoted row of the statement does not give the account {ev[field_]}"))
        if lines[li].lstrip().startswith(":"):
            sender, receiver = swift_parties(lines, li)
            for p in parts:
                here, there, tag = (sender, receiver, ":59:") if p["role"] == "payer" else (receiver, sender, ":50:")
                if p["role"] in ("payer", "payee") and _named_in(p["id"], registry, there) and not _named_in(p["id"], registry, here):
                    reasons.append(("roles", f"{p['role']} {p['id']} is the party of field {tag} of the SWIFT message"))
        entry = re.match(r"^\s*:61:\d{6}(?:\d{4})?([CD])", lines[li])
        if entry:
            own = (_accounts() if _accounts else statement_accounts(lines))[li]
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

    if ev["kind"] == "APPROVAL" and dst and dst not in acct_key(lines[li]):
        known = registry.holders.get(dst, set())
        for p in parts:
            if p["role"] == "payee" and known and p["id"] not in known:
                reasons.append(("to_account", f"{ev['to_account']} is not on the quoted row and is recorded as the account "
                                              f"of {', '.join(sorted(known))}, not of {p['id']}"))

    for p in parts:
        labels = ROLE_COLUMNS.get(p["role"])
        cell = (_cell(lines, li, labels) or cell_of(layout, li + 1, p["role"])) if labels else None
        if cell and not _named_in(p["id"], registry, cell[1]):
            reasons.append(("roles", f"{p['role']} {p['id']} is not in the '{cell[0]}' column of the quoted row"))
        elif cell and confirmed is not None:
            confirmed.add("role:" + p["id"])
    return reasons
