# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""One line a person has shown is enough to read the lines that look the same (D53).

An organisation writes its papers in a few forms, hundreds of lines in each. Where the reader does not know a form, a
person enters the fact of one line (by_hand.py). Here that entry becomes a form: where on the line the time stands, where
the name, which words are always the same. Lines of the same form, in this paper and in others, get the same entry with
their own values.

Nothing is admitted here. The entries are proposals: each has passed the checks of an entry by hand, a person reads the
list and enters it under their name, and the fact says for good after which line it was made.

One line cannot tell which of its words matter. 'in' and 'out', 'granted' and 'denied', reader 1 and reader 2 look the
same. So every word the entry does not explain has to be the same, and a value has to stand in the same column: in a bank
statement the column says who paid whom. Another time, day or sum on the line may differ; another number may, if it only
tells the rows apart, as a card number does. What kept a line out is said (`differ`): then the person shows a line of that
sort too, or says that the column does not matter."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from . import graph
from .by_hand import WORDS, EntryError, _plain, _prepare, entered
from .layout import _WEEKDAY, RULER
from .names import names_compatible, norm_name
from .reading import Reading, amount_in
from .schema import RELATION_TYPES
from .settings import from_db
from .source_values import dated

CLOCK = re.compile(r"(?:(?<![\d.:/+-])|(?<=\d-))(?:[01]?\d|2[0-3])[:.][0-5]\d(?:[:.][0-5]\d)?(?![\d:]|\.\d)(?:\s?[AaPp]\.?\s?[Mm]\b\.?)?")
NUMBER = re.compile(r"(?<![\w.,])\d{1,3}(?:[  .,']\d{3})+(?:[.,]\d{1,2})?(?!\w)|(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")
SUM = re.compile(r"(?<![\w.,])[-+−]?(?:\d{1,3}(?:[  .,']\d{3})+(?:[.,]\d{1,2})?|\d+[.,]\d{2})(?!\w)")
NAME = re.compile(r"[^\W\d_][\w'’ʻʼ-]*\.?(?:\s?[^\W\d_](?:[\w'’ʻʼ-]+|\.)){1,2}")
CAPITAL = r"(?-i:[^\W\d_a-zа-яёўқғҳ])"
DIVIDERS = (("|", r"\s*\|\s*"), ("\t", r" *\t *"), (";", r"\s*;\s*"), (" / ", r"\s+/\s+"), ("  ", r"\s{2,}"))
NAMED = ("file", "device", "contract", "from_account", "to_account", "from", "to", "limit_of", "title")     # fields whose value may stand on the line
SHAPED = {"date", "clock", "until", "until_date", "amount", "from_account", "to_account"}                     # values that look like nothing else
ROW_NUMBER = re.compile(r"(?:№|#|n|no|nr|row|line|№ ?п/?п|п/?п|t/?r)\.?", re.I)
MOST = 500                          # entries checked at one time: more than that nobody reads through
# words that turn a fact round: a column that holds them is never without meaning, whatever a person says of it
_TURNS = {k: re.compile(rf"(?<![^\W_])(?:{v})(?![^\W_])", re.I) for k, v in {
    "in": r"in|entry|entrance|enter(?:ed|s)?|arriv\w+|came|incoming|credit(?:ed)?|cr|received|from|вход\w*|въезд\w*|вош[её]?л\w*|приш[её]?л\w*|прибы\w+|приход\w*|явил\w+|поступ\w+|кредит\w*|зачислен\w*|"
          r"kir(?:ish|di|im)\w*|kel(?:di|gan|ish)\w*",
    "out": r"out|exit(?:ed|s)?|left|leaves?|leaving|depart\w+|went|outgoing|debit(?:ed)?|dr|sent|paid|to|выход\w*|выезд\w*|вы(?:шел|шла|шёл)|уш[её]?л\w*|убы\w+|расход\w*|сменил\w+|списан\w*|дебет\w*|"
           r"chiq(?:ish|di|im)\w*|ket(?:di|gan|ish)\w*",
    "refused": r"denied|refused|rejected|declined|invalid|fail(?:ed|ure)|cancel\w*|revers\w+|void|отказ\w*|отклон[её]н\w*|отмен\w*|сторно\w*|аннулир\w*|неудач\w*|rad|bekor",
    "no": r"no|not|none|never|нет|не|без|yo['ʻʼ‘’]?q|emas", "yes": r"yes|да|ha", "plus": r"\+", "minus": r"-|−"}.items()}
LONGEST = 400                       # characters: a longer line is running text, not a row


@dataclass(frozen=True)
class Slot:
    """A value of the entry and where it stands: `field` is 'date', 'clock', 'until', 'amount', 'person:0', 'place' or one of NAMED."""
    field: str
    start: int
    end: int


@dataclass
class Line:
    """The pattern of a line. Its groups are values, numbers that have to be compared, and words that may be anything."""
    pattern: re.Pattern
    slots: dict[str, str]                                                       # group -> field
    codes: dict[str, tuple[str, str]]                                           # group -> (the words it stands in, the number in the line shown)
    words: dict[str, str]                                                       # the words between the values: their key -> as shown
    loose: dict[str, str]                                                       # group -> the key of words that may be anything
    parts: dict[str, str]                                                       # key -> the pattern of those words


@dataclass
class Other:
    """A line above or below that gives some of the values: the heading of a day, the next line of a record."""
    like: Line
    away: int
    nearest: bool                                                               # the first such line up or down, else the one exactly so far away
    passed: set[str]                                                            # the lines between, as shown


@dataclass
class Form:
    source: tuple[str, int]                                                     # the line shown
    entry: dict
    text: str
    slots: list[Slot]
    others: list[Other]
    zone: str                                                                   # what the entry says of the time besides day and hour: '+05:00'
    day_of_paper: bool                                                          # the day stands only in the name of the paper
    place_line: int | None                                                      # the line above that names the place; None: on the line itself, or no place
    place_names: bool = False                                                   # False: no line above names it, place_line names another one or is 0
    remarks: frozenset = frozenset()                                            # lines between that name another place, and do not change it


class Papers:
    """The texts of a case. A paper is laid out only when something in it is looked at."""

    def __init__(self, texts: dict[str, str], read: Callable[[str, str], Reading]):
        self.lines = {d: t.splitlines() for d, t in texts.items()}
        self._texts, self._read, self._done = texts, read, {}

    def __getitem__(self, doc_id: str) -> Reading:
        if doc_id not in self._done:
            self._done[doc_id] = self._read(doc_id, self._texts[doc_id])
        return self._done[doc_id]


def _turns(text: str, money: bool = False) -> set[str]:
    """What the words of a cell say of the direction of a fact, and whether it took place. `money`: a 'C' or 'D' alone is credit or debit."""
    if money and (m := re.fullmatch(r"([cdкд])\.?", text.strip(), re.I)):
        return {"in" if m.group(1).lower() in "cк" else "out"}
    return {k for k, pat in _TURNS.items() if (pat.fullmatch(text.strip()) if k in ("plus", "minus") else pat.search(text))}


# --- where the values stand ---
def _one(spans: list) -> list:
    """Of several equal values nobody knows which one is meant."""
    return spans if len(spans) == 1 else []


def _words_at(line: str, value: str) -> list[tuple[int, int]]:
    return _one([m.span() for m in re.finditer(r"(?<!\w)" + r"\s+".join(map(re.escape, value.split())) + r"(?!\w)", line, re.I)]) if value else []


def _name_at(line: str, value: str) -> list[tuple[int, int]]:
    """Where a person or a company stands, also if the entry writes in full what the line shortens: 'Каримова Дилноза' for 'КАРИМОВА Д.'."""
    return _words_at(line, value) or _one([m.span() for m in NAME.finditer(line) if len(m.group(0)) > 4 and names_compatible(norm_name(m.group(0)), norm_name(value))])


def _account_at(line: str, value: str) -> list[tuple[int, int]]:
    k = re.sub(r"\W", "", value)
    return _one([m.span() for m in re.finditer(r"(?<!\w)" + r"[ -]?".join(map(re.escape, k)) + r"(?!\w)", line, re.I)]) if k else []


def _day_at(line: str, day: str) -> list[tuple[int, int]]:
    return [(a, b) for a, b, y, mo, d in dated(line) if mo and f"{mo:02d}-{d:02d}" == day[5:] and (y is None or f"{y:04d}" == day[:4])]


def _clock_at(f: Reading, line: str, iso: str) -> list[tuple[int, int]]:
    days, out = [(a, b) for a, b, *_ in dated(line)], []
    for m in CLOCK.finditer(line):
        text = m.group(0) if ":" in m.group(0) else m.group(0).replace(".", ":")
        if not any(a < m.end() and m.start() < b for a, b in days) and (t := f.stamp(text, day=iso[:10], zone=f.zone)) and t[0][11:19] == iso[11:19]:
            out.append(m.span())
    return _one(out)


def _place_at(f: Reading, line: str, value: str) -> list[tuple[int, int]]:
    """Where the place stands: its own words, or the smallest cell or group of words that names it and no other."""
    if at := _words_at(line, value):
        return at
    lid = value if any(value == x for x, _, _ in f.locations) else f.place(value)
    if not lid or f.place(line) != lid:
        return []
    spans = [m.span() for m in re.finditer(r"[^|;\t]+?(?=\s{2,}|\s*[|;\t]|\s*$)", line)] + [m.span() for m in re.finditer(r"[^\W\d_][\w'’ʻʼ.№-]*(?:\s[\w№][\w'’ʻʼ.-]*){0,3}", line)]
    spans = [(a + len(s) - len(s.lstrip()), b - len(s) + len(s.rstrip())) for a, b in spans if (s := line[a:b]).strip()]
    fits = sorted((s for s in set(spans) if f.place(line[slice(*s)]) == lid), key=lambda s: s[0] - s[1])
    return fits[:1] if fits and all(fits[0][0] <= a and b <= fits[0][1] for a, b in fits) else []


def _people(entry: dict) -> list[tuple[str, str]]:
    given = entry.get("people") or {}
    return [(x, "") if isinstance(x, str) else (str(x[0]), x[1] or "") for x in (given.items() if isinstance(given, dict) else given)]


def _sought(f: Reading, entry: dict, at: tuple[str, int] | None, until: tuple[str, int] | None) -> dict[str, Callable[[str], list]]:
    """The values that have to stand on the paper: field -> where a line has them."""
    out: dict[str, Callable[[str], list]] = {}
    if at:
        out["date"] = lambda ln: _day_at(ln, at[0][:10])
        if at[1] < 720:
            out["clock"] = lambda ln: _clock_at(f, ln, at[0])
    if until and until[1] < 720:
        out["until"] = lambda ln: _clock_at(f, ln, until[0])
    if until and (until[1] == 720 or until[0][:10] != at[0][:10]):
        out["until_date"] = lambda ln: _day_at(ln, until[0][:10])[::-1]
    for i, (name, _) in enumerate(_people(entry)):
        out[f"person:{i}"] = lambda ln, v=name: _name_at(ln, v)
    for k in ("amount", "share_pct"):
        if isinstance(entry.get(k), (int, float)):
            out[k] = lambda ln, v=float(entry[k]): _one([m.span() for m in NUMBER.finditer(ln) if amount_in(m.group(0)) == v])
    for k in NAMED:
        if v := " ".join(str(entry.get(k) or "").split()):
            out[k] = (lambda ln, v=v: _account_at(ln, v) or _name_at(ln, v)) if k in ("from", "to", "from_account", "to_account") else \
                     (lambda ln, v=v: _name_at(ln, v)) if k == "limit_of" else (lambda ln, v=v: _words_at(ln, v))
    return out


def _free(spans: list[tuple[int, int]], slots) -> tuple[int, int] | None:
    return next(((a, b) for a, b in spans if not any(s.start < b and a < s.end for s in slots)), None)


def _shape(line: str) -> str:
    return re.sub(r"\d+", "0", " ".join(line.casefold().split()))


def learn(f: Reading, doc_id: str, entry: dict) -> Form | str:
    """The form of the line a person has shown, or why there is none."""
    n, line = entry["line"], f.lines[entry["line"] - 1]
    if str(entry.get("kind") or "").upper() in WORDS or entry.get("said_by"):
        return "what somebody said has no form"
    if entry.get("not_stated") or entry.get("confirm"):
        return "the paper does not say all of it"
    if len(line) > LONGEST:
        return "the line is running text"
    at, until = (f.stamp(str(entry[k]), line, day=f.day_of_document(), zone=f.local_zone) if entry.get(k) else None for k in ("at", "until"))
    slots, rest = [], {}
    sought = _sought(f, entry, at, until)
    for name, find in sought.items():
        if span := _free(find(line), slots):
            slots.append(Slot(name, *span))
        else:
            rest[name] = find
    place = " ".join(str(entry.get("place") or "").split())
    place_line, place_names, remarks = None, False, frozenset()
    if place and (span := _free(_place_at(f, line, place), slots)):
        slots.append(Slot("place", *span))
    elif place:
        lid = place if any(place == x for x, _, _ in f.locations) else f.place(place)
        above = [(k, x) for k in range(n - 1, 0, -1) if (x := f.place(f.lines[k - 1]))]
        place_line = above[0][0] if above else 0
        if (at_ := next((i for i, (_, x) in enumerate(above) if x == lid), None)) is not None:
            place_line, place_names, remarks = above[at_][0], True, frozenset(_but_for_place(f, f.lines[k - 1]) for k, _ in above[:at_])
    if not slots:
        return "none of the values stands on the line"
    further: dict[int, list[Slot]] = {}
    day_of_paper = False
    for name, find in rest.items():
        for m in (*range(n - 1, 0, -1), *range(n + 1, len(f.lines) + 1)):      # above first: the heading of a day or of a person
            if span := _free(find(f.lines[m - 1]), further.get(m, ())):
                further.setdefault(m, []).append(Slot(name, *span))
                break
        else:
            if name == "date":
                day_of_paper = True
            elif name in SHAPED or name == "share_pct" or name.startswith("person"):
                return f"the paper does not show where the {name.partition(':')[0].replace('_', ' ')} stands"
    others = []
    for m, found in sorted(further.items()):
        like = line_form(f.lines[m - 1], found)
        if like is None:
            return f"the values on line {m} cannot be told from each other"
        between = [f.lines[k - 1] for k in range(min(m, n) + 1, max(m, n))]
        others.append(Other(like, m - n, not any(like.pattern.fullmatch(x) for x in between), {_shape(x) for x in between}))
    words = line_form(line, slots)
    if words is None:
        return "the values of the line cannot be told from each other"
    if len(slots) < 2 and not any(re.search(r"[^\W\d_]{3}", w) for w in words.words.values()):
        return "the line has nothing of its own by which others could be told"
    zone = re.search(r"(?:UTC|GMT)?\s*[+-]\d{1,2}(?::?\d{2})?\s*$|\bUTC\s*$|(?<=\d)Z\s*$", str(entry.get("at") or "")[10:])
    return Form((doc_id, n), entry, line, sorted(slots, key=lambda s: s.start), others, zone.group(0).strip() if zone else "", day_of_paper, place_line, place_names, remarks)


def _place_above(f: Reading, n: int, rows, remarks) -> tuple[int, str | None]:
    """The nearest line above that names a place and is no row of the table and no remark, and that place."""
    return next(((k, lid) for k in range(n - 1, 0, -1) if k not in rows and (lid := f.place(f.lines[k - 1])) and _but_for_place(f, f.lines[k - 1]) not in remarks), (0, None))


def _but_for_place(f: Reading, line: str) -> str:
    """A line without the name of its place: two headings of one sort are equal then, a remark that mentions a place is not."""
    lid, text = f.place(line), norm_name(line)
    for name in sorted((norm_name(x) for i, names, _ in f.locations if i == lid for x in names), key=len, reverse=True):
        if f" {name} " in f" {text} ":
            return re.sub(r"\d+", "0", f" {text} ".replace(f" {name} ", " * ", 1))
    return line


# --- the pattern of a line ---
def _divider(line: str) -> tuple[str, str] | None:
    return next(((d, p) for d, p in DIVIDERS if d in line.strip() and (d != ";" or line.count(";") > 1)), None)


def _cells(line: str, pattern: str) -> list[tuple[int, int]]:
    a, b = len(line) - len(line.lstrip(" ")), len(line.rstrip(" "))
    cuts = [m.span() for m in re.finditer(pattern, line) if m.end() > a and m.start() < b]
    return list(zip([a, *(e for _, e in cuts)], [*(s for s, _ in cuts), b]))


def _like_date(text: str) -> str:
    """Any date written the way this one is."""
    return "".join(r"\d{4}" if len(p) > 2 and p.isdigit() else r"\d{1,2}" if p.isdigit() else r"[^\W\d_]+" if p.isalpha() else re.escape(p)
                   for p in re.findall(r"\d+|[^\W\d_]+|[\W_]", text))


class _Writer:
    """Writes the pattern of a line from the values that stand on it and the words between them."""

    def __init__(self, inner: str, loose):
        self.inner, self.loose = inner, loose                                   # loose: the keys of the words that may be anything, or None for all
        self.slots, self.codes, self.words, self.freed, self.parts = {}, {}, {}, {}, {}

    def value(self, s: Slot, text: str) -> str:
        g = f"v{len(self.slots)}"
        self.slots[g] = s.field
        if s.field in ("clock", "until"):
            what = r"\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s?[AaPp]\.?\s?[Mm]\.?)?"
        elif s.field in ("date", "until_date"):
            what = _like_date(text)
        elif s.field in ("amount", "share_pct"):
            what = r"\d(?:[\d  .,']*\d)?"
        elif s.field in ("from_account", "to_account"):
            what = r"[A-Za-z]{0,2}\d[\w -]*\d"
        elif self.loose is None and NAME.fullmatch(text):                       # all words may be anything: then a name has to look like one
            what = rf"{CAPITAL}[\w'’ʻʼ-]*\.?(?:\s?{CAPITAL}(?:[\w'’ʻʼ-]+|\.)){{1,2}}"
        else:
            what = self.inner + "+?"
        return f"(?P<{g}>{what})"

    def between(self, key: str, line: str, start: int, end: int, whole: bool) -> str:
        """The words of one cell, or those before, between or behind the values of a cell."""
        text = line[start:end]
        if not re.search(r"\w", text) and not whole:
            return re.sub(r"(?:\\?\s)+", r"\\s+", re.escape(text))
        self.words[key] = " ".join(text.split())
        if self.loose is None or key in self.loose:
            g = f"w{len(self.freed)}"
            self.freed[g] = key
            return f"(?P<{g}>{self.inner}*?)"
        out, at = [], 0
        free = [(a, b, _like_date(text[a:b])) for a, b, _, mo, _ in dated(text) if mo] + [(m.start() - start, m.end() - start, r"\d{1,2}[:.]\d{2}(?:[:.]\d{2})?") for m in CLOCK.finditer(line, start, end)] + \
               [(*m.span(), r"[-+−]?\d(?:[\d  .,']*\d)?") for m in SUM.finditer(text)] + [(*m.span(), rf"(?:{_WEEKDAY})") for m in re.finditer(rf"(?<!\w)(?:{_WEEKDAY})(?!\w)", text, re.I)]
        for a, b, like in sorted(free):                                         # a time, a day or a sum the entry does not speak of
            if a >= at:
                out += [self._plain(key, text[at:a]), like]
                at = b
        self.parts[key] = "".join(out) + self._plain(key, text[at:])
        return self.parts[key]

    def _plain(self, key: str, text: str) -> str:
        out = []
        for part in re.findall(r"\s+|\d+|[^\s\d]+", text):
            if part.isdigit():
                g = f"c{len(self.codes)}"
                self.codes[g] = (key, part)
                out.append(f"(?P<{g}>\\d+)")
            else:
                out.append(r"\s+" if part.isspace() else re.escape(part))
        return "".join(out)


def line_form(line: str, slots: list[Slot], loose=frozenset()) -> Line | None:
    """The pattern of a line. Words are named by the number of their cell, '3', or beside a value '3.1'. `loose`: those in
    which anything may stand; None: in all."""
    d, cut = _divider(line) or ("", r"(?!)")
    w = _Writer({"  ": r"(?:(?!\s{2}).)", " / ": r"(?:(?!\s/\s).)", "": "."}.get(d) or f"[^{re.escape(d)}]", loose)
    out: list[tuple[str, bool]] = []
    for i, (a, b) in enumerate(_cells(line, cut), 1):
        mine = sorted((s for s in slots if s.start < b and a < s.end), key=lambda s: s.start)
        if any(s.start < a or b < s.end for s in mine):
            return None                                                         # a value that runs over the edge of a cell
        if not mine:
            out.append((w.between(str(i), line, a, b, True), str(i) in w.freed.values()))
            continue
        part, at = [], a
        for k, s in enumerate(mine):
            part += [w.between(f"{i}.{k}", line, at, s.start, False), w.value(s, line[s.start:s.end])]
            at = s.end
        out.append(("".join(part) + w.between(f"{i}.{len(mine)}", line, at, b, False), False))
    body = out[0][0]
    last = max((i for i, (_, freed) in enumerate(out) if not freed), default=0)
    for i, (piece, _) in enumerate(out[1:], 1):
        body += f"(?:{cut}{piece})?" if i > last else cut + piece               # cells at the end in which anything may stand may be missing
    return Line(re.compile(r"[ ]*" + body + r"\s*", re.I), w.slots, w.codes, w.words, w.freed, w.parts)


# --- columns ---
def _heading(lines: list[str], n: int, span: tuple[int, int]) -> str:
    """What the head of the table calls the column in which `span` of line n stands, or ''."""
    divider = _divider(lines[n - 1])
    if divider is None:
        return ""
    cells = _cells(lines[n - 1], divider[1])
    for k in range(n - 1, 0, -1):
        ln = lines[k - 1]
        if divider[0] not in ln.strip() or re.search(r"\d", ln) or not re.search(r"[^\W\d_]", ln):
            continue
        heads = _cells(ln, divider[1])
        if divider[0] != "  ":
            i = next((i for i, (a, b) in enumerate(cells) if a <= span[0] and span[1] <= b), None)
            return " ".join(ln[slice(*heads[i])].split()).casefold() if i is not None and len(heads) == len(cells) else ""
        if len(heads) > 1:
            fits = sorted((min(b, span[1]) - max(a, span[0]), a, b) for a, b in heads)[::-1]
            return " ".join(ln[fits[0][1]:fits[0][2]].split()).casefold() if fits[0][0] > 0 and fits[0][0] != fits[1][0] else ""
    return ""


def _moved(form: Form, shown: re.Match, like: Line, lines: list[str], doc_id: str, n: int, m: re.Match, source: list[str]) -> dict | None:
    """A value that stands in another column than in the line shown: {column, shown, here}."""
    divider = _divider(form.text)
    for g, name in like.slots.items() if divider else ():
        was, now = _heading(source, form.source[1], shown.span(g)), _heading(lines, n, m.span(g))
        if was and now and was == now:
            continue
        (a, b), (c, d) = shown.span(g), m.span(g)
        if doc_id == form.source[0] and not (was and now) and (divider[0] != "  " or abs(a - c) < 2 or abs(b - d) < 2):
            continue
        if not was and not now and divider[0] != "  ":
            continue
        return {"column": f"the column of the {name.partition(':')[0].replace('_', ' ')}", "shown": was or f"characters {a + 1} to {b}", "here": now or f"characters {c + 1} to {d}"}
    return None


def _told_apart(form: Form, like: Line, rows: list[re.Match], lines: list[str]) -> set[str]:
    """The numbers that may differ from row to row: the number of the row, a card, a document. One that several people share,
    and that changes for one of them (reader 1 and reader 2), may say what happened, and stays as it is."""
    out = set()
    who = next((g for g, name in like.slots.items() if name.startswith("person") or name in ("from", "limit_of")), None)
    for g, (key, own) in like.codes.items():
        seen = [m.group(g) for m in rows]
        different = len(set(seen)) == len(seen)
        rising = [int(x) for x in seen] == sorted({int(x) for x in seen})
        first = like.pattern.pattern.startswith(rf"[ ]*(?P<{g}>")
        if first and rising and (len(seen) > 2 or key == "1" and ROW_NUMBER.fullmatch(_heading(lines, form.source[1], (shown.span(g) if (shown := like.pattern.fullmatch(form.text)) else (0, 0))))):
            out.add(g)
        elif different and len(seen) > (2 if len(own) > 2 else 5):
            out.add(g)
        elif who and len(own) > 2 and len(set(seen)) > 1:
            pairs = {(m.group(g), norm_name(m.group(who))) for m in rows}
            if len({a for a, _ in pairs}) == len(pairs) == len({b for _, b in pairs}):
                out.add(g)                                                      # one for each person
    return out


# --- the lines of a form ---
def _undone(lines: list[str], n: int, rows) -> int:
    """The line of the same paragraph that says this did not take place ('Status: cancelled'), or 0. Another row of a list
    speaks only for itself."""
    divider, number, label = _divider(lines[n - 1]), re.compile(r"\W*\d"), re.compile(r"\s*[^\W\d_][^:|;\t]{1,40}:\s")
    for step in (1, -1):
        k = n + step
        while 1 <= k <= len(lines) and (ln := lines[k - 1]).strip() and k not in rows and abs(k - n) < 6:
            if "refused" in _turns(ln) and not (divider and divider[0] in ln.strip() and not label.match(ln)) and not (number.match(ln) and number.match(lines[n - 1])):
                return k
            k += step
    return 0


def _walk(form: Form, lines: list[str], n: int, other: Other, rows: set[int]) -> re.Match | str:
    """The line that gives line n the values of `other`, or why it is not sure which one does."""
    what = " and ".join(x.partition(":")[0].replace("_", " ") for x in other.like.slots.values())
    step = -1 if other.away < 0 else 1
    order = range(n + step, 0 if step < 0 else len(lines) + 1, step)
    only_days = set(other.like.slots.values()) <= {"date", "until_date"}
    divider = _divider(form.text)
    for k in order:
        ln = lines[k - 1]
        m = other.like.pattern.fullmatch(ln)
        if m and (other.nearest or k == n + other.away):
            return m
        if not other.nearest:
            if k == n + other.away or k in rows and _shape(ln) not in other.passed:
                break
            continue
        if not ln.strip() or RULER.fullmatch(ln) or k in rows or _shape(ln) in other.passed:
            continue
        if only_days and not dated(ln) and not re.search(rf"(?<!\w)(?:{_WEEKDAY})(?!\w)", ln, re.I):
            continue                                                            # says nothing of a day
        if not only_days and divider and divider[0] in ln.strip():
            continue                                                            # another row of the same table
        return f"line {k} ('{' '.join(ln.split())[:60]}') stands between it and the line that gives the {what}"
    return f"no line gives its {what}"


def _written(form: Form, f: Reading, doc_id: str, n: int, got: dict[str, str], rows: set[int], source: Reading) -> dict | str:
    """The entry for line n: the one shown, with the values of this line; or what it lacks."""
    got = dict(got)
    for other in form.others:
        m = _walk(form, f.lines, n, other, rows)
        if isinstance(m, str):
            return m
        got |= {name: m.group(g).strip() for g, name in other.like.slots.items()}
    out = {k: v for k, v in form.entry.items() if k not in ("by", "note", "text", "why", "like", "document", "line", "set_aside")}
    if "at" in out:
        day = f.day_of_document() if form.day_of_paper else got["date"]
        if not day:
            return "the paper does not say its day"
        out["at"] = " ".join(x for x in (day, got.get("clock"), form.zone) if x)
        if "until" in out:
            out["until"] = " ".join(x for x in (got.get("until_date") or day, got.get("until"), form.zone) if x)
    if names := _people(form.entry):
        out["people"] = [[got[f"person:{i}"], role] for i, (_, role) in enumerate(names)]
    for k in ("amount", "share_pct"):
        if k in got and (v := amount_in(got[k])) is not None:
            out[k] = v
    for k in ("place", *NAMED):
        if k in got:
            out[k] = got[k]
    here = doc_id == form.source[0]
    if form.place_line is not None and (form.place_names or here):
        k, lid = _place_above(f, n, rows, form.remarks)
        if k == 0 and form.place_names:
            return "no line above it names its place"
        alike_ = form.place_names and k and _but_for_place(f, f.lines[k - 1]) == _but_for_place(source, source.lines[form.place_line - 1])
        if not (k == form.place_line if here else k < min(rows)) and not alike_:
            return f"line {k} ('{' '.join(f.lines[k - 1].split())[:60]}') names a place too: it is not sure which one it is"
        if form.place_names:
            out["place"] = lid
    elif form.place_line is not None:
        out["place"] = f.doc_place()
        if out["place"] is None:
            return "the paper names no place for it"
    return {"document": doc_id, "line": n, "text": " ".join(f.lines[n - 1].split()), "like": "%s:%d" % form.source, **out}


def alike(form: Form, papers: Papers, ignore: list[str] = ()) -> tuple[list[dict], list[dict], list[dict]]:
    """(the entries for the lines of this form; the lines of this form that lack something: {document, line, text, why};
    what kept other lines out: {columns: [{column, shown, here}], lines})."""
    doc_id, number = form.source
    source = papers.lines[doc_id]
    whole = line_form(form.text, form.slots)
    divider = _divider(form.text)
    cells = _cells(form.text, divider[1]) if divider else []
    names = {key: (_heading(source, number, cells[int(key) - 1]) or f"column {key}") if "." not in key else f"the words '{text}'" for key, text in whole.words.items()} if divider else \
            {key: f"the words '{text}'" for key, text in whole.words.items()}
    said = {" ".join(str(x).split()).casefold() for x in ignore}
    loose = {key for key, text in whole.words.items() if {names[key].casefold(), text.casefold()} & said}
    if len(form.slots) < 2:
        loose = set()                                                           # its words are all that tells this line from any other
    like = line_form(form.text, form.slots, loose)
    shown = like.pattern.fullmatch(form.text)
    if shown is None:
        return [], [], []
    hits = {(d, k): m for d, lines in papers.lines.items() for k, ln in enumerate(lines, 1) if len(ln) <= LONGEST and (m := like.pattern.fullmatch(ln))}
    counts = {d: [m for (e, _), m in hits.items() if e == d] for d in {d for d, _ in hits}}
    called = {g: names[key] if whole.words[key] == own else f"the number {own} in {names[key].removeprefix('the words ')}" for g, (key, own) in like.codes.items()}
    most = doc_id if len(counts[doc_id]) > 2 else max(counts, key=lambda d: (len(counts[d]), d == doc_id))
    apart = _told_apart(form, like, counts[most], source) | {g for g, name in called.items() if name.casefold() in said}
    wide = line_form(form.text, form.slots, None) if set(like.slots.values()) & SHAPED else None
    nearly = {(d, k): m for d, lines in papers.lines.items() for k, ln in enumerate(lines, 1) if len(ln) <= LONGEST and (d, k) not in hits and (m := wide.pattern.fullmatch(ln))} if wide else {}
    money = "amount" in like.slots.values()
    rows = {d: {k for e, k in (*hits, *nearly) if e == d} for d in papers.lines}
    out, lacking, kept = [], [], {}

    def keep(columns: list[dict], d: str, k: int):
        x = kept.setdefault(tuple(c["column"] for c in columns), {"columns": [{**c, "here": []} for c in columns], "lines": []})
        x["lines"].append(f"{d}:{k}")
        for c, new in zip(x["columns"], columns):
            if new["here"] not in c["here"] and len(c["here"]) < 4:
                c["here"].append(new["here"])

    for (d, k), m in hits.items():
        if (d, k) == (doc_id, number):
            continue
        lines = papers.lines[d]
        other = [{"column": called[g], "shown": own, "here": m.group(g)} for g, (_, own) in like.codes.items() if g not in apart and m.group(g) != own]
        other += [{"column": names[key], "shown": whole.words[key], "here": here} for g, key in like.loose.items()
                  if _turns(here := " ".join((m.group(g) or "").split()), money) != _turns(whole.words[key], money)]
        if moved := _moved(form, shown, like, lines, d, k, m, source):
            other.append(moved)
        if other:
            keep(other, d, k)
            continue
        if (no := _undone(lines, k, rows[d])) and not _undone(source, number, rows[doc_id]):
            lacking.append({"document": d, "line": k, "text": " ".join(lines[k - 1].split()), "why": f"line {no} ('{' '.join(lines[no - 1].split())[:60]}') speaks against it"})
            continue
        entry = _written(form, papers[d], d, k, {name: m.group(g).strip() for g, name in like.slots.items()}, rows[d], papers[doc_id])
        if isinstance(entry, str):
            lacking.append({"document": d, "line": k, "text": " ".join(lines[k - 1].split()), "why": entry})
        else:
            out.append(entry)
    def same(key: str, here: str) -> bool:
        m = re.fullmatch(r"\s*" + like.parts[key] + r"\s*", here, re.I)
        return bool(m) and all(g in apart or m.group(g) == like.codes[g][1] for g in m.groupdict())

    for (d, k), m in nearly.items():
        other = [{"column": names[key], "shown": whole.words[key], "here": " ".join((m.group(g) or "").split())} for g, key in wide.loose.items()
                 if key not in loose and not same(key, m.group(g) or "")]
        if other:
            keep(other, d, k)
    return out, lacking, list(kept.values())


def propose(db, ignore: list[str] = ()) -> dict:
    """What the lines a person has entered say about the others. {entries: each checked and ready for by_hand.enter(), at most MOST;
    more: how many lines are left for the next time;
    take_back: entries that set aside what was made after a line the person has since called wrong; refused: lines of the same
    form that lack something, {document, line, text, like, why}; differ: what kept other lines out, {like, columns: [{column, shown,
    here}], lines}; unfit: {line, why} for entries that make no form}."""
    from .pipeline import registry_from_db
    settings = from_db(db)
    texts = {r["id"]: r["text"] or "" for r in graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.text AS text ORDER BY id")}
    papers = Papers(texts, lambda d, t: Reading(d, t, settings.timezone, settings.timezones, [dict(x) for x in settings.locations]))
    out = {"entries": [], "more": 0, "take_back": [], "refused": [], "differ": [], "unfit": []}
    shown, made, closed, wrong = {}, {}, set(), set()
    for e in entered(db):                                                       # in the order in which they were entered
        at = (e.get("document"), e.get("line"))
        if at[0] not in papers.lines or not 1 <= at[1] <= len(papers.lines[at[0]]):
            continue                                                            # the paper has been replaced since
        what = str(e.get("kind") or e.get("relation") or ("LIMIT" if e.get("limit_of") else "")).upper()
        if not what:
            closed.add(at)
            if e.get("wrong"):
                wrong.add(at)
                for given in (shown, made):
                    for key in [key for key in given if key[:2] == at]:
                        del given[key]
            continue
        closed.discard(at)
        wrong.discard(at)
        (made if e.get("like") else shown)[(*at, what)] = e
    for (d, n, _), e in made.items():
        if e["like"] in {f"{a}:{b}" for a, b in wrong}:
            out["take_back"].append({"document": d, "line": n, "text": papers.lines[d][n - 1].strip(), "wrong": True, "note": f"made after {e['like']}, which was read wrongly"})
    registry = registry_from_db(db, settings.gazetteer, settings.timezone)
    given: dict[tuple, set] = {}                                                # line -> what it gave already, by the program or by a person
    for r in graph.q(db, "MATCH (e:Event)-[s:SOURCED_FROM]->(d:Document) WHERE e.kind <> 'ON_SITE' RETURN DISTINCT d.id AS d, s.line AS n, e.kind AS what") + \
            graph.q(db, "MATCH ()-[r]->() WHERE type(r) IN $types RETURN DISTINCT r.doc AS d, r.line AS n, type(r) AS what", {"types": sorted(RELATION_TYPES)}):
        given.setdefault((r["d"], r["n"]), set()).add(r["what"])
    for d, n, what in (*shown, *made):
        given.setdefault((d, n), set()).add(what)
    refused, laid = [], {}
    for (d, n, what), e in shown.items():
        form = learn(papers[d], d, e)
        if isinstance(form, str):
            out["unfit"].append({"line": f"{d}:{n}", "why": form})
            continue
        entries, lacking, differ = alike(form, papers, ignore)
        for x in entries:
            at = (x["document"], x["line"])
            if at in closed or what in given.get(at, ()):
                continue
            if len(out["entries"]) == MOST:
                out["more"] += 1
                continue
            try:
                ready = _prepare(db, {k: v for k, v in x.items() if k != "text"}, "a person", texts, registry, settings, set(), laid)
            except EntryError as why:
                lacking.append({k: x[k] for k in ("document", "line", "text")} | {"why": _plain(str(why), registry).partition("; its places")[0]})
                continue
            if ready["what"] == "fact":
                given.setdefault(at, set()).add(what)
                out["entries"].append(x)
        own = given[d, n] - {what}                                              # two facts of one line: that a line gave the other says nothing of this one
        refused += [(own, {**x, "like": f"{d}:{n}"}) for x in lacking]
        out["differ"] += [{"like": f"{d}:{n}", "own": own, "what": what, **x} for x in differ]
    done = {f"{a}:{b}": kinds for (a, b), kinds in given.items()} | {f"{a}:{b}": {""} for a, b in closed}
    out["refused"] = [x for own, x in refused if not done.get(f"{x['document']}:{x['line']}", set()) - own]
    named: set[tuple] = set()
    for x in sorted(out["differ"], key=lambda x: len(x["columns"])):            # a line that several forms leave out is named once, with the one it is nearest to
        own, what = x.pop("own"), x.pop("what")
        x["lines"] = [ln for ln in x["lines"] if not done.get(ln, set()) - own and (ln, what) not in named]
        named |= {(ln, what) for ln in x["lines"]}
    out["differ"] = [x for x in out["differ"] if x["lines"]]
    return out
