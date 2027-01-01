# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Dates, UTC offsets and currencies a document states, to check a model's fields (roadmap 1.4, 5).

A quote proves that an event is in the document. It does not prove the date, the time zone or the
currency the model attached to it: a payment moved to another day with the same clock time, written
in UTC instead of local time, or relabelled EUR would otherwise pass. These functions say what the
document itself gives for a quoted line; `extract.check_fields` compares the model's values with it.

- date: the date written on the quoted line. A line without one (a log row under a dated header,
  an answer in an interview) takes any date within WINDOW lines, the closest dated line above, the
  header, or a date in the document id ("..._log_HQ_2026-03-12").
- UTC offset: offsets written near the line ("11:00 (GST, UTC+04:00)", "21:40 Istanbul time",
  "08:14 UTC") and offsets the header declares for the whole document ("ALL TIMESTAMPS IN UTC",
  "Time zone: UTC+05:00"). The case default is accepted only if the header declares none.
- currency: the currency on the quoted line; if it has none, near it or in the header ("Currency:
  USD", a column "amount USD"); if still none, anywhere in the document.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from functools import lru_cache

from .airports import airport_zones
from .names import norm_name
from .settings import default_settings, offset_at

WINDOW = 3          # lines around the quoted line that count as "near"
HEADER_LINES = 12   # lines at the top that count as the document header
PLACE_LINES = 4     # of them, those that say whose document it is

_EN = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
       "november", "december"]
_RU = ["январ", "феврал", "март", "апрел", "ма", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр"]
_UZ = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentyabr", "oktyabr", "noyabr",
       "dekabr"]
_MONTH: dict[str, int] = {}
for _i, _n in enumerate(_EN):
    _MONTH[_n] = _MONTH[_n[:3]] = _i + 1
_MONTH["sept"] = 9
_MONTH["sentabr"], _MONTH["oktabr"] = 9, 10
for _i, _n in enumerate(_UZ):
    _MONTH.setdefault(_n, _i + 1)
_RU_FORMS = {f"{stem}{end}": i + 1 for i, stem in enumerate(_RU) for end in ("я", "а", "й", "ь", "")
             if len(stem + end) > 2}
_MONTH.update(_RU_FORMS)
_MONTH_RE = "|".join(sorted((re.escape(k) for k in _MONTH), key=len, reverse=True))

# days in words: 'шестого октября', 'the sixth of October'
_RU_TENS = dict(zip("первого второго третьего четвёртого пятого шестого седьмого восьмого девятого".split(), range(1, 10)))
_DAY_WORDS = {**_RU_TENS, "четвертого": 4, **dict(zip("десятого одиннадцатого двенадцатого тринадцатого четырнадцатого пятнадцатого шестнадцатого семнадцатого восемнадцатого девятнадцатого двадцатого".split(), range(10, 21))),
              **{f"двадцать {w}": 20 + n for w, n in [*_RU_TENS.items(), ("четвертого", 4)]}, "тридцатого": 30, "тридцать первого": 31}
_EN_TENS = dict(zip("first second third fourth fifth sixth seventh eighth ninth".split(), range(1, 10)))
_DAY_WORDS |= {**_EN_TENS, **dict(zip("tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(), range(10, 21))),
               **{f"twenty{s}{w}": 20 + n for w, n in _EN_TENS.items() for s in "- "}, "thirtieth": 30, "thirty-first": 31, "thirty first": 31}
_DAY_WORD_RE = "|".join(sorted(_DAY_WORDS, key=len, reverse=True))

_DATE_PATTERNS = [
    # 2026-03-12, 2026/03/12
    ("ymd", re.compile(r"(?<!\d)(20\d{2})([-/])(\d{1,2})\2(\d{1,2})(?!\d)")),
    # 20260310 in calendar exports (DTSTART:20260310T090000)
    ("ymd8", re.compile(r"(?<![0-9A-Za-z])(20\d{2})(\d{2})(\d{2})(?=T\d|\b)")),
    # 12.03.2026, 12/03/2026, 12-03-26
    ("dmy", re.compile(r"(?<![\d.])(\d{1,2})([./-])(\d{1,2})\2(\d{4}|\d{2})(?![\d])")),
    # SWIFT value date: :32A:260331USD...
    ("swift", re.compile(r"(?m)^\s*:\d{2}[A-Z]?:(\d{2})(\d{2})(\d{2})")),
    # 2 April 2026, 02APR2026, 02APR26, 10 March, 16 марта, 16-mart
    ("dmon", re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th|-?(?:го|ого|е|ое))?[\s\-]*(?:of\s+)?({_MONTH_RE})(?:da|dan|ga|gacha|dagi|ning|ni)?(?![^\W\d_])\.?"
                        rf"(?:[\s,\-]*(\d{{4}})(?![\d:])|(\d{{2}})(?![\d:]))?", re.I)),
    # 'on the 10th', '21-го утром', '21-kuni' in an answer about a month named before: the day only
    ("day", re.compile(r"\bthe\s+(\d{1,2})(?:st|nd|rd|th)\b", re.I)),
    ("day", re.compile(r"(?<![\w№-])(\d{1,2})(?:-?(?:го|ого)(?!\w)(?:\s+числа)?|\s+числа)(?!\w|\s*(?:этаж|отдел|подъезд|цех|участ|квартал|раз|класс|курс|дом|корпус|год|пункт|абзац|разряд|ряд|номер))", re.I)),
    ("day", re.compile(r"(?<![\w-])(\d{1,2})-(?:kuni|sana(?:da|si)?)(?!\w)", re.I)),
    ("words", re.compile(rf"(?<!\w)({_DAY_WORD_RE})\s+(?:of\s+)?({_MONTH_RE})(?![^\W\d_])(?:[\s,]*(\d{{4}})(?![\d:]))?", re.I)),
    # April 2, 2026; March 16
    ("mond", re.compile(rf"\b({_MONTH_RE})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?![\d:])(?:,?\s+(\d{{4}})(?![\d:]))?",
                        re.I)),
]


# Uzbek names the year first: '2026-yil 21-sentabr'
_YEAR_BEFORE = re.compile(r"(?<!\d)(20\d{2})[\s-]*(?:yil|йил)(?:i|da|ning|нинг|да)?[\s,-]*$", re.I)


def _valid(y: int | None, m: int, d: int) -> bool:
    try:
        datetime(y or 2000, m, d)      # 2000 is a leap year: 29 February without a year is valid
        return True
    except ValueError:
        return False


def dated(text: str) -> list[tuple[int, int, int | None, int | None, int]]:
    """Every date written in `text`: (start, end, year or None, month or None, day), month None: 'the 10th'."""
    out = []
    for kind, pat in _DATE_PATTERNS:
        for m in pat.finditer(text):
            if kind == "ymd":
                y, mo, d = int(m.group(1)), int(m.group(3)), int(m.group(4))
            elif kind == "ymd8":
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            elif kind == "dmy":
                d, mo, yy = int(m.group(1)), int(m.group(3)), m.group(4)
                y = int(yy) if len(yy) == 4 else 2000 + int(yy)
            elif kind == "swift":
                y, mo, d = 2000 + int(m.group(1)), int(m.group(2)), int(m.group(3))
            elif kind == "day":
                d = int(m.group(1))
                if 1 <= d <= 31:
                    out.append((m.start(), m.end(), None, None, d))
                continue
            elif kind == "words":
                d, mo = _DAY_WORDS[" ".join(m.group(1).lower().split())], _MONTH.get(m.group(2).lower())
                y = int(m.group(3)) if m.group(3) else None
            elif kind == "dmon":
                mo = _MONTH.get(m.group(2).lower())
                d = int(m.group(1))
                y = int(m.group(3)) if m.group(3) else (2000 + int(m.group(4)) if m.group(4) else None)
                if y is None and (before := _YEAR_BEFORE.search(text[max(0, m.start() - 16):m.start()])):
                    y = int(before.group(1))
            else:
                mo, d = _MONTH.get(m.group(1).lower()), int(m.group(2))
                y = int(m.group(3)) if m.group(3) else None
            if mo and _valid(y, mo, d):
                out.append((m.start(), m.end(), y, mo, d))
    return out


def dates_in(text: str) -> set[tuple[int | None, int | None, int]]:
    """(year or None, month or None, day) for every date written in `text`."""
    return {(y, mo, d) for _, _, y, mo, d in dated(text)}


# 'the next day', 'yesterday': the day after or before one the text names
_DAY_LATER = re.compile(r"(?<!\w)(?:(?:next|following) (?:day|morning|afternoon|evening)|the day after|на следующ(?:ий день|ее утро)|наутро|ertasi(?:ga)?(?: kuni)?|keyingi kuni?)(?!\w)", re.I)
_DAY_EARLIER = re.compile(r"(?<!\w)(?:yesterday|the (?:day|evening|night) before|(?:the )?previous (?:day|evening)|вчера|накануне|дн[её]м раньше|kecha|bir kun oldin)(?!\w)", re.I)


def _shifted(found: set, text: str) -> set:
    """Days a text gives by counting one on or one back from a day it names."""
    steps = ([1] if _DAY_LATER.search(text) else []) + ([-1] if _DAY_EARLIER.search(text) else [])
    out = set()
    for y, mo, d in found:
        for n in steps if mo else ():
            x = datetime(y or 2026, mo, d) + timedelta(days=n)
            out.add((x.year if y else None, x.month, x.day))
    return out


def line_dates(lines: list[str], li: int, span: int = 1, doc_id: str = "") -> tuple[set, bool]:
    """(dates the document gives for the quoted line li (0-based), True if the line itself states one)."""
    quoted = "\n".join(lines[li:li + span])
    own = dates_in(quoted)
    if own:
        return own | _shifted(own, quoted), True
    found = dates_in("\n".join(lines[max(0, li - WINDOW):li + span + WINDOW]))
    for h in range(max(0, li - WINDOW) - 1, -1, -1):        # the closest dated line above
        above = dates_in(lines[h])
        if above:
            found |= above
            break
    found |= dates_in("\n".join(lines[:HEADER_LINES]))
    found |= dates_in(doc_id.replace("_", " "))
    near = "\n".join(lines[max(0, li - 1):li + span + 1])
    return found | _shifted(found, near), False


def date_matches(at: str, dates: set) -> bool:
    d = datetime.fromisoformat(at)
    return any(day == d.day and (m is None or m == d.month) and (y is None or y == d.year) for y, m, day in dates)


# --- UTC offsets ---
_ABBR = {"GST": "+04:00", "MSK": "+03:00", "TRT": "+03:00", "UZT": "+05:00", "CET": "+01:00",
         "CEST": "+02:00", "EET": "+02:00", "EEST": "+03:00", "BST": "+01:00", "EST": "-05:00",
         "EDT": "-04:00", "PST": "-08:00", "PDT": "-07:00"}
_UTC_OFFSET = re.compile(r"\b(?:UTC|GMT)\s*([+\-−])\s*(\d{1,2})(?::?(\d{2}))?(?![\d:])", re.I)
_UTC_BARE = re.compile(r"\b(?:UTC|GMT)\b(?!\s*[+\-−]\s*\d)", re.I)
_ISO_OFFSET = re.compile(r"(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?|\b\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s?([+\-−])(\d{2}):?(\d{2})(?![\d:])")
_ZULU = re.compile(r"\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?Z\b")
_ABBR_RE = re.compile(r"\b(" + "|".join(_ABBR) + r")\b")
_DECLARES = re.compile(r"\b(times|timestamps?|time\s*zone|timezone|tz|clock|часово\w+\s+пояс\w*|vaqt\s+mintaqa\w*)\b|"
                       # a title or a field: 'Time (UTC+05:00)', 'Время: UTC+5', 'Vaqt (UTC+05:00)'
                       r"\b(?:time|время|vaqti?)\b(?:\s+(?:is|местное|mahalliy|local))?\s*[(\[:,=-]?\s*(?:in\s+)?(?:UTC|GMT)\b", re.I)


def _fmt(sign: str, hh: str, mm: str | None) -> str:
    neg = sign in ("-", "−")
    return f"{'-' if neg else '+'}{int(hh):02d}:{int(mm or 0):02d}"


_REGION = re.compile(r"\b(?:Africa|America|Antarctica|Asia|Atlantic|Australia|Europe|Indian|Pacific)/[A-Za-z_]+(?:/[A-Za-z_]+)?\b")


def _offsets(zone: str, when: str | None) -> set[str]:
    """The offset of a zone on the day of the record; without a day, both its winter and summer offsets."""
    try:
        return {offset_at(zone, when[:19])} if when else {offset_at(zone, "2026-01-15"), offset_at(zone, "2026-07-15")}
    except ValueError:
        return set()


@lru_cache(maxsize=32)
def _place_patterns(names: tuple[str, ...]) -> tuple:
    alt = "|".join(sorted((re.escape(p) for p in names), key=len, reverse=True))
    return tuple(re.compile(pat, re.I) for pat in (rf"\b({alt})\s+(?:local\s+)?time\b", rf"\b({alt})\s+local\b",
                                                   rf"\blocal\s+time\s+(?:in\s+)?({alt})\b"))


def zones_in(text: str, places: dict | None = None, when: str | None = None) -> set[str]:
    """UTC offsets written in `text`: 'UTC+05:00', 'UTC', '...T10:00:00+03:00', '08:14Z', 'GST', 'Europe/Berlin',
    '21:40 Istanbul time', '20:58 IST local'. `places`: the case's place names and their time zones (without
    them, those of the demo case). `when`: the local time of the record, for zones with summer time."""
    out = {_fmt(*m.groups()) for m in _UTC_OFFSET.finditer(text)}
    out |= {"+00:00" for _ in _UTC_BARE.finditer(text)}
    out |= {_fmt(*m.groups()) for m in _ISO_OFFSET.finditer(text)}
    out |= {"+00:00" for _ in _ZULU.finditer(text)}
    out |= {_ABBR[m.group(1)] for m in _ABBR_RE.finditer(text)}
    for m in _REGION.finditer(text):
        out |= _offsets(m.group(0), when)
    known = {k.lower(): v for k, v in (default_settings().timezones if places is None else places).items()}
    for pat in _place_patterns(tuple(sorted(known))) if known else ():
        for m in pat.finditer(text):
            out |= _offsets(known[m.group(1).lower()], when)
    return out


def named_zones(text: str, places: dict | None = None, when: str | None = None) -> set[str]:
    """UTC offsets of the places of the case that `text` names, a time beside them or not: 'HOTEL ANKARA PALAS',
    'TK 372   Ankara (ESB)'. A hotel, a door and an airport keep the time of their own place."""
    doc = f" {norm_name(text)} "
    known = default_settings().timezones if places is None else places
    return {z for name, zone in known.items() if len(key := norm_name(name)) >= 3 and f" {key} " in doc for z in _offsets(zone, when)}


def flight_zones(text: str, places: dict | None = None, when: str | None = None) -> set[str]:
    """UTC offsets of the airports and cities a ticket names."""
    return named_zones(text, places, when) | {z for zone in airport_zones(text) for z in _offsets(zone, when)}


def place_zones(lines: list[str], places: dict | None = None, when: str | None = None) -> set[str]:
    """The UTC offset of the place a document belongs to: of the first line at the top that names a place of the
    case. Empty if none does, or if that line names places of different time zones."""
    for ln in [ln for ln in lines[:HEADER_LINES] if ln.strip()][:PLACE_LINES]:
        if found := named_zones(ln, places, when):
            return found if len(found) == 1 else set()
    return set()


def declared_zones(lines: list[str], places: dict | None = None, when: str | None = None) -> set[str]:
    """Offsets the header declares for the whole document ('Time zone: UTC+05:00',
    'ALL TIMESTAMPS IN UTC'). A zone attached to one time ('21:40 Istanbul time') is not a declaration."""
    return {z for ln in lines[:HEADER_LINES] if _DECLARES.search(ln) for z in zones_in(ln, places, when)}


def line_zones(lines: list[str], li: int, default: str, span: int = 1, *, places: dict | None = None,
               when: str | None = None) -> set[str]:
    """UTC offsets the document allows for a time on line li (0-based). `default`: the time zone of the case."""
    near = zones_in("\n".join(lines[max(0, li - WINDOW):li + span + WINDOW]), places, when)
    declared = declared_zones(lines, places, when)
    return near | declared | (set() if declared else _offsets(default, when))


def offset_of(at: str) -> str:
    off = datetime.fromisoformat(at).utcoffset()
    mins = int(off.total_seconds() // 60) if off is not None else 0
    sign = "-" if mins < 0 else "+"
    return f"{sign}{abs(mins) // 60:02d}:{abs(mins) % 60:02d}"


# --- currencies ---
_CODES = ("USD", "EUR", "GBP", "UZS", "KZT", "KGS", "TJS", "TMT", "AZN", "BYN", "UAH", "AED", "TRY", "RUB", "CHF", "CNY", "JPY", "KRW", "INR", "PLN", "CZK", "SEK", "NOK", "DKK",
          "SGD", "HKD", "AUD", "QAR", "KWD", "XLM", "STROOP")
_CODE_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(_CODES) + r")(?![A-Za-z])")
# codes that are also other words ('12 CAD drawings', 'AMD 5 processor'): only next to an amount of three digits or more,
# or after the word 'currency'
_RARE = "AMD|CAD|GEL|ILS|MDL|RON|SAR|THB"
_RARE_RE = re.compile(rf"(?<![A-Za-z])(?:({_RARE})(?=\s?[+-]?(?:\d{{3}}|\d{{1,2}}[.,]\d\d|\d{{1,2}}[ ,.']\d{{3}}))|(?:(?<=\d\d\d)|(?<=[.,]\d\d))\s?({_RARE})(?![A-Za-z])|(?i:currency|ccy|валюта|valyuta)(?: [^\W\d_]+)?\s*[:=]?\s+({_RARE})(?![A-Za-z]))")
_WORDS = [(r"us\s?\$|\$", "USD"), (r"€", "EUR"), (r"£", "GBP"), (r"₸", "KZT"), (r"₽", "RUB"),
          (r"\bdollars?\b|\bдоллар\w*", "USD"), (r"\beuros?\b|\bевро\b", "EUR"), (r"\btenge\b|\bтенге\b", "KZT"),
          (r"\bdirhams?\b|\bдирхам\w*", "AED"), (r"\blira\b|\bliras\b", "TRY"),
          (r"\b(?:rubles?|roubles?)\b|\bрубл\w*", "RUB"), (r"\bso['ʻ’‘`]m\b|\bсум(?:ов|ах)?\b|\bсўм\b", "UZS"), (r"\bсом(?:а|ов|ах)?\b", "KGS"),
          (r"\bсомони\b|\bsomoni\b", "TJS"), (r"\bгрн\b|\bгривен\b|\bгривн\w+|\bhryvnias?\b", "UAH"), (r"\bюан\w{1,3}\b|\byuan\b", "CNY")]
_SOM = re.compile(r"\bsom\b", re.I)            # the Kyrgyz som, and the Uzbek so'm without its apostrophe


def currencies_in(text: str) -> set[str]:
    out = {m.group(1) for m in _CODE_RE.finditer(text)}
    out |= {next(g for g in m.groups() if g) for m in _RARE_RE.finditer(text)}
    for pat, code in _WORDS:
        if re.search(pat, text, re.I):
            out.add(code)
    return out or ({"KGS", "UZS"} if _SOM.search(text) else out)


# Accounts of 20 digits (Uzbekistan, Russia) carry the code of their currency in digits 6 to 8: 20208 000 ..., 40702 810 ...
_ACCOUNT_20 = re.compile(r"(?<![\w-])(?:[A-Z]{2}\d{2} ?)?(\d(?: ?\d){19})(?![\w-]| \d)")
_ACCOUNT_CURRENCY = {"000": "UZS", "643": "RUB", "810": "RUB", "840": "USD", "978": "EUR"}


def account_currencies(text: str) -> set[str]:
    """The currencies of the 20-digit accounts in a text, by the code each of them carries."""
    return {_ACCOUNT_CURRENCY[code] for m in _ACCOUNT_20.finditer(text) if (code := m.group(1).replace(" ", "")[5:8]) in _ACCOUNT_CURRENCY}


def line_currencies(lines: list[str], li: int, span: int = 1) -> set[str]:
    """Currencies the document gives for an amount on line li: the line's own, else near it or in the header, else
    anywhere in the document, else those of the accounts it prints (empty: the document names no currency)."""
    own = currencies_in("\n".join(lines[li:li + span]))
    if own:
        return own
    near = currencies_in("\n".join(lines[max(0, li - WINDOW):li + span + WINDOW] + lines[:HEADER_LINES]))
    return near or currencies_in("\n".join(lines)) or account_currencies("\n".join(lines))
