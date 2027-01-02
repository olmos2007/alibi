# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Which lines of a paper a person should read, because code took nothing from them, or not everything (D50).

The reader leaves what it does not understand to a person. That is honest only if the person is told: a line that may
hold a fact and is neither read nor listed is a fact lost in silence. So a line is judged by what stands on it, whatever
the paper is: a day, an hour, a sum, a share, an account, the number of a thing, a login beside a name, or somebody's name with
a word such as owner, director, sister, employee, approved or signed.

A list that names every line helps nobody. Totals, page heads and lines that only mention somebody are left out, and
the price is stated in D50: what such a line says is not listed."""
from __future__ import annotations

import re

from .kind_checks import speaks_of_a_fact
from .layout import RULER, pairs_in
from .names import norm_name
from .reading import Reading, amount_in, companies_in, split_person, surely_person
from .source_values import currencies_in, dated
from .spoken import clocks
from .who import _IBAN, _LOCAL_ACCOUNT, EMPTY, legal_form

# the head and the foot of a printout: when it was made, its period, its clock, its totals
_FRAME = re.compile(r"(?<!\w)(?:UTC|time zone|timezone|tz|printed|exported?|generated|extract(?:ed)?|as of|effective|period|range|filter|page \d|rev\.|valid|"
                    r"часовой пояс|(?:с)?формирован\w*|печат\w*|распечатан\w*|выгру\w+|период|по состоянию|состояние на|стр\.|действ\w+|"
                    r"vaqt mintaqa\w*|chop etil\w*|davr(?:i|da|ida|idagi)?|holatiga)(?!\w)|^\W*(?:issued|выдан[аоы]?)(?!\w)", re.I)
_SUMS = re.compile(r"(?<!\w)(?:(?:opening|closing|running) balance|balance|total|subtotal|остат\w*|итого|всего|оборот\w*|сальдо|qoldiq\w*|jami)(?!\w)", re.I)
_CENTS = re.compile(r"(?<![\w.,])(?:\d{1,3}(?:[ ,.']\d{3})+|\d{4,})[.,]\d{2}(?![\w.,]\d|\w)")
_AMOUNT = re.compile(r"(?<![\w.,])\d{1,3}(?:[ ,.']\d{3})+(?:[.,]\d{2})?(?!\w)|(?<![\w.,])\d{4,}[.,]\d{2}(?!\w)")
_MAIL = re.compile(r"(?<![\w.@-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_SHARE = re.compile(r"(?<![\d.,])\d{1,3}(?:[.,]\d+)?\s*(?:%|percent|проц\w*|foiz)", re.I)
_THING = re.compile(r"(?<!\w)(?:s/n|serial|серийн\w+|зав(?:одской)?\.? ?№|инв(?:ентарн\w+)?\.? ?(?:№|номер)|inventory (?:no|number)|asset tag|seriya raqam\w*|inventar raqam\w*)(?!\w)", re.I)
_ACCOUNT_WORD = re.compile(r"(?<!\w)(?:acc(?:oun)?ts?|a/c|iban|card|сч[её]т\w*|р/с|карт\w*|hisob\w*|h/r|karta\w*)(?!\w)", re.I)
_FULL_NAME = re.compile(r"(?<![\w.])(?:[^\W\d_a-zа-яё][\w'’ʻʼ-]+|[^\W\d_a-zа-яё]\.)(?:\s?(?:[^\W\d_a-zа-яё][\w'’ʻʼ-]+|[^\W\d_a-zа-яё]\.)){1,2}")
_HOUR = re.compile(r"(?<![\d:.])([01]?\d|2[0-3]):([0-5]\d)(?!\d)")


def accounts_on(line: str) -> list[str]:
    """The account numbers a line prints, letters and digits only. A number shorter than 16 digits is one only beside a word
    for an account: it may as well be a ticket, a telephone or a tax number."""
    out = [k for m in _IBAN.finditer(line) for k in [re.sub(r"\W", "", m.group(1)).lower()] if sum(map(str.isdigit, k)) >= 10]
    for m in _LOCAL_ACCOUNT.finditer(_IBAN.sub(lambda m: "|" * len(m.group(0)), line) if out else line):
        k = re.sub(r"\D", "", m.group(1))
        if not dated(m.group(1)) and not line[:m.start()].rstrip().endswith("+") and (16 <= len(k) <= 28 or len(k) >= 12 and _ACCOUNT_WORD.search(line)):
            out.append(k)
    return out


def _person_in(cell: str) -> str | None:
    """The one person a cell names and nothing else, or None."""
    name = split_person(cell.strip(" .«»\"'"))[0] if cell.strip() and not EMPTY.match(cell) else ""
    return name if name and surely_person(name) else None


def _somebody(line: str) -> bool:
    """Does a line name a person in full, or a company with its legal form?"""
    return bool(companies_in(line)) or any(_person_in(p) for p in re.split(r"[:;|,()\t/]|\s{2,}|\s[-–—]\s|\s(?:and|и|va)\s", line)) or any(surely_person(m.group(0)) for m in _FULL_NAME.finditer(line))


def _may_say(line: str, n: int, priced: bool) -> bool:
    """May a line that no template took hold a fact?"""
    money = _CENTS.search(line) or _AMOUNT.search(line) and (priced or currencies_in(line) or any(p.field in ("amount", "limit") for p in pairs_in(line, n)))
    return bool(dated(line) or clocks(line) or money or _SHARE.search(line) or accounts_on(line) or _THING.search(line)
                or (speaks_of_a_fact(line) or _MAIL.search(line)) and _somebody(line))


def _taken_in_part(f: Reading) -> set[int]:
    """Lines a template took on which stands an account, a person in a cell of their own, an hour, or, in a form, a sum of
    money that it did not use."""
    accounts = {re.sub(r"\W", "", x).lower() for e in f.entities.values() if e["type"] == "Account" for x in (e["name"], e["id"].split(":", 1)[1], *e["aliases"])}
    people = [set(norm_name(x).split()) for e in f.entities.values() if e["type"] == "Person" for x in (e["name"], *e["aliases"])]
    sums = {float(v) for x in [*f.events, *(e.get("props") or {} for e in f.entities.values()), *(r.get("props") or {} for r in f.relations.values())] for v in x.values() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    hours = {x[11:16] for ev in f.events for x in (ev["at"], ev.get("end_at") or "") if len(x) > 11}
    rows = {n: r for t in f.layout.tables for r in t.rows for n in r.lines()}
    heads, held, out = {t.head for t in f.layout.tables}, {h["line"] for h in f.held}, set()
    held |= {n for rec in f.layout.records if held & set(range(rec.first, rec.last + 1)) for n in range(rec.first, rec.last + 1)}       # the whole form is held
    for n in f.read - held - heads:
        line = f.lines[n - 1]
        if _FRAME.search(line) or _SUMS.search(line):
            continue
        fields = [] if n in rows else pairs_in(line, n)
        cells = [*rows[n].cells] if n in rows else [p.value for p in fields] + [x for p in fields if p.field == "kin" for x in re.split(r"[;,()]|\s[-–—]\s", p.value)]
        named = [set(norm_name(who).split()) for c in cells if not legal_form(c) and (who := _person_in(c))]
        if (any((p.field in ("amount", "limit") or currencies_in(p.value)) and (v := amount_in(p.value)) and v not in sums for p in fields)
                or any(not any(k in a or a in k for a in accounts) for k in accounts_on(line))
                or any(not any(w <= k or k <= w for k in people if k) for w in named)
                or (own := _HOUR.findall(line)) and not any(f"{int(h):02d}:{m}" in hours for h, m in own)):
            out.add(n)
    return out


def unread_lines(f: Reading) -> list[int]:
    """The lines of a paper a person should read: those that may hold a fact and gave none, without the head and the foot
    of a printout, and those of which something was left. Of a paper that gave no fact and has no such line, the first
    line: it stands for the whole paper."""
    with_words = [n for n, ln in enumerate(f.lines, 1) if re.search(r"[^\W\d_]{2}", ln)]
    frame = {*with_words[:8], *with_words[-4:]}
    priced = {n for t in f.layout.tables if currencies_in(" ".join(t.titles)) for r in t.rows for n in r.lines()}
    left = [(n, ln) for n, ln in enumerate(f.lines, 1) if n not in f.read and not RULER.fullmatch(ln) and re.search(r"[^\W_]", ln)]
    tied = {norm_name(x) for kind, _, org in f.relations if kind == "EMPLOYED_BY" for x in (f.entities[org]["name"], *f.entities[org]["aliases"])}
    title = {n for n in with_words[:3] if len(f.lines[n - 1].split()) <= 9 and (firms := companies_in(f.lines[n - 1])) and {norm_name(x) for x in firms} <= tied
             and not any(_person_in(x) for x in re.split(r"\s[-–—]\s|[,:;()]", f.lines[n - 1]) if not legal_form(x))}        # 'White Cotton LLC - employee record': the form below gave its tie
    out = {n for n, ln in left if n not in title and not (_SUMS.search(ln) or n in frame and _FRAME.search(ln)) and _may_say(ln, n, n in priced)} | _taken_in_part(f)
    gave = f.events or f.relations or f.held or any(e.get("props") for e in f.entities.values())
    return sorted(out) or ([] if gave else with_words[:1])


def without_holder(documents: list[dict], texts: list[str], relations: list[dict] = ()) -> list[tuple[int, dict]]:
    """(index of the document, held item) for each account of the case of which no document says whose it is: money that
    came back to its owner is found only through the holder. `relations`: what the case already holds."""
    owned = {r["to"] for r in relations if r["type"] == "HOLDS"} | {r["to"] for raw in documents for r in raw["relations"] if r["type"] == "HOLDS"}
    out = []
    for i, (raw, text) in enumerate(zip(documents, texts)):
        for e in raw["entities"]:
            if e["type"] != "Account" or e["id"] in owned:
                continue
            owned.add(e["id"])                          # once in the case, where it is printed first
            key = re.sub(r"\W", "", e["name"]).lower()
            line = next((n for n, ln in enumerate(text.splitlines(), 1) if key and key in re.sub(r"\W", "", ln).lower()), None)
            if line:
                out.append((i, {"kind": "HOLDS", "line": line, "quote": text.splitlines()[line - 1].strip(), "account": e["id"], "reason": f"no document of the case says whose account {e['name']} is"}))
    return out


__all__ = ["accounts_on", "unread_lines", "without_holder"]
