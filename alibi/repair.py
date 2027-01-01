# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""What code can settle from the document itself, so that a small model's slips of form do not cost a fact (D37).

The stored runs of 7-8B models lose correct facts to form, not content (reports/error_analysis.csv): the
quote is missing or laid out differently, a party named in the row is left out, a badge holder is called
'actor'. Each repair here reads the source and does nothing unless the source gives one answer:

- layout_match: the quote's words and numbers, all of them, in the same order, next to each other;
- header_match: the quote puts a column's title before the cell it copies ('approved by r.aliev | ...');
- only_supporting_line: no quote at all, and exactly one line of the document passes every check for the
  amount, date, time, currency and accounts the model gave;
- complete_money: a missing payer, payee, approver, ... or account is read from the statement's header and
  side, the SWIFT fields or the column that names it;
- role_for: the schema fixes the role for a kind (a login record shows an account in use, not its owner).

A value the model did give is never replaced, a quote that is in no form in the document is never repaired,
and everything goes through the same checks afterwards. What was repaired is written in the event's review
note, so an investigator sees which part came from code.
"""
from __future__ import annotations

import re
from bisect import bisect_right

MAX_SPAN = 6            # lines one quote may cover
MIN_TOKENS, MIN_CHARS = 3, 12

_TOKEN = re.compile(r"[^\W_]+")
_RULER = re.compile(r"[\s\-+=|:]*")

_CREDENTIAL = ("LOGIN", "LOGOFF", "FILE_ACCESS", "FILE_COPY", "USB_MOUNT", "USB_REMOVE", "VPN_LOGIN", "VPN_LOGOUT")
ROLE_OF_KIND = {**dict.fromkeys(("BADGE_IN", "BADGE_OUT", "BADGE_DOOR"), "holder"),
                **dict.fromkeys(_CREDENTIAL, "credential"),
                **dict.fromkeys(("FLIGHT", "BOARDING"), "passenger"), "STAY": "guest", "MEETING": "attendee"}
GENERIC_ROLES = {"actor", "subject"}
PAYEE_COLUMNS = ("payee", "vendor", "supplier", "beneficiary", "получатель", "поставщик")


def tokens(s: str) -> list[str]:
    return _TOKEN.findall(s.lower())


class TokenText:
    """The words and numbers of a document in order, with the line of each. Built on first use."""

    def __init__(self, lines: list[str]):
        self.lines, self._text, self._starts, self._headers = lines, None, [], None

    def _build(self) -> None:
        parts, at = [], 1
        for ln in self.lines:
            self._starts.append(at)
            words = tokens(ln)
            parts += words
            at += sum(len(w) + 1 for w in words)
        self._text = " " + " ".join(parts) + " "

    def spans(self, quote: str) -> list[tuple[int, int]]:
        """(first line, last line) of every place where all words of the quote follow each other."""
        words = tokens(quote)
        if len(words) < MIN_TOKENS or sum(map(len, words)) < MIN_CHARS:
            return []
        if self._text is None:
            self._build()
        needle, out, pos = " " + " ".join(words) + " ", [], 0
        while (hit := self._text.find(needle, pos)) >= 0:
            first = bisect_right(self._starts, hit + 1)
            last = bisect_right(self._starts, hit + len(needle) - 2)
            if last - first < MAX_SPAN:
                out.append((first, last))
            pos = hit + 1
        return out

    def tables(self) -> list[tuple[int, list[str], list[str]]]:
        """(line, header cells, cells) of every row of a '|' table that has a ruler under its header."""
        if self._headers is None:
            self._headers, head = [], None
            for i, ln in enumerate(self.lines):
                if "|" not in ln:
                    if not (_RULER.fullmatch(ln) and ln.strip()):
                        head = None
                    continue
                cells = ln.split("|")
                if i + 1 < len(self.lines) and self.lines[i + 1].strip() and _RULER.fullmatch(self.lines[i + 1]):
                    head = cells
                elif head and len(cells) == len(head) and not _RULER.fullmatch(ln):
                    self._headers.append((i + 1, head, cells))
        return self._headers


def _pick(found: list[int], prefer) -> int | None:
    """The one line, or the one of several that also has the event's time."""
    found = sorted(set(found))
    if len(found) > 1 and prefer:
        found = [n for n in found if prefer(n)]
    return found[0] if len(found) == 1 else None


def layout_match(quote: str, text: TokenText, prefer=None) -> int | None:
    return _pick([first for first, _ in text.spans(quote)], prefer)


def header_match(quote: str, text: TokenText, prefer=None) -> int | None:
    words, found = tokens(quote), []
    if len(words) < MIN_TOKENS + 1:
        return None
    for line, head, cells in text.tables():
        for i, title in enumerate(head):
            name = tokens(title)
            rest = words[len(name):]
            if name and rest and words[:len(name)] == name and tokens(cells[i]) \
                    and len(rest) >= MIN_TOKENS and tokens(" ".join(cells[i:]))[:len(rest)] == rest:
                found.append(line)
    return _pick(found, prefer)


def within_line(quote: str, line: str, text: TokenText, number: int) -> bool:
    """Does the quote stay on this one line, whatever its layout?"""
    words = tokens(quote)
    if len(words) >= MIN_TOKENS and f" {' '.join(words)} " in f" {' '.join(tokens(line))} ":
        return True
    return header_match(quote, text, prefer=lambda n: n == number) == number


def only_supporting_line(ev: dict, lines: list[str], check) -> int | None:
    """The only line that states the event's amount and passes `check` (line -> fields not supported)."""
    from .bank_formats import swift_amount
    from .extract import money_values
    try:
        amount = abs(float(ev["amount"]))
    except (KeyError, TypeError, ValueError):
        return None
    if not amount:
        return None
    hits = []
    for n, ln in enumerate(lines, 1):
        exact = swift_amount(ln)
        values = [float(exact)] if exact is not None else money_values(ln)
        if any(abs(v - amount) < 0.005 for v in values) and not check(n):
            hits.append(n)
            if len(hits) > 1:
                return None
    return hits[0] if hits else None


def named_entities(text: str, registry, labels: tuple[str, ...]) -> set[str]:
    """Ids of the known entities whose full name or alias stands in the text."""
    from .extract import norm_name
    from .schema import label_for_id
    words = norm_name(text).split()
    found: set[str] = set()
    for i in range(len(words)):
        for j in range(i + 1, min(len(words), i + 8) + 1):
            found |= registry.alias_index.get(" ".join(words[i:j]), set())
    return {e for e in found if label_for_id(e) in labels}


def _one(ids: set[str]) -> str | None:
    return next(iter(ids)) if len(ids) == 1 else None


def complete_money(ev: dict, lines: list[str], registry, layout=None) -> list[str]:
    """Fill what the model left out of a money record and the record itself states. Returns what was read."""
    from .extract import account_id
    from .layout import DocLayout
    from .money_checks import ROLE_COLUMNS, _cell, acct_key, cell_of, statement_header, statement_side, swift_accounts
    layout = layout or DocLayout(lines)
    li, done = ev["line"] - 1, []
    parts = ev["participants"]

    def give(role: str, eid: str | None, where: str) -> None:
        if not eid or any(p["role"] == role for p in parts):
            return
        vague = next((p for p in parts if p["id"] == eid and p["role"] in GENERIC_ROLES | {"party", "mentioned"}), None)
        if vague:
            vague["role"] = role
        elif any(p["id"] == eid for p in parts):
            return                      # the model gave this party another definite role: not ours to change
        else:
            parts.append({"id": eid, "role": role})
        done.append(f"{role} from {where}")

    def account(field: str, key: str, where: str) -> None:
        if key and not ev.get(field):
            ev[field] = account_id("acct:" + key)
            done.append(f"{field} from {where}")

    if ev["kind"] == "PAYMENT":
        own, holder_name = statement_header(lines, li, layout)
        side = statement_side(lines, li, ev.get("amount")) if own else None
        if side:
            mine, theirs = ("payer", "payee") if side == "debit" else ("payee", "payer")
            account("from_account" if side == "debit" else "to_account", own, "the statement's header")
            holder = _one(named_entities(holder_name, registry, ("Organization", "Person"))) if holder_name else None
            other = _one(named_entities(lines[li], registry, ("Organization",)) - {holder})
            give(mine, holder, "the statement's header")
            give(theirs, other, "the quoted row")
        ordering, beneficiary = swift_accounts(lines, li)
        account("from_account", ordering, "field :50:")
        account("to_account", beneficiary, "field :59:")
        for role, field in (("payer", "from_account"), ("payee", "to_account")):
            if ev.get(field):
                give(role, _one(registry.holders.get(acct_key(ev[field]), set())), "the account's recorded holder")
    for role, labels in {**ROLE_COLUMNS, "payee": PAYEE_COLUMNS}.items():
        cell = _cell(lines, li, labels) or cell_of(layout, li + 1, role)
        if cell and (role != "payee" or ev["kind"] == "APPROVAL"):
            wanted = ("Organization",) if role == "payee" else ("Person",)
            give(role, _one(named_entities(cell[1], registry, wanted)), f"the '{cell[0]}' column")
    return done


def role_for(kind: str, role: str, basis: str) -> str:
    """The schema's role for this kind where the model used a general one."""
    fixed = ROLE_OF_KIND.get(kind)
    if role not in GENERIC_ROLES or fixed is None or (fixed == "credential" and basis != "record"):
        return role
    return fixed
