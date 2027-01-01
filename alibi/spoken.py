# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""What a text says about time, people and places, with the position of each (D46). Used to read statements.

- clocks(): times of day in digits and in words, in English, Russian and Uzbek: '14:00', 'в 18-00', 'at half past
  six', 'около девяти вечера', 'soat olti yarimda'. An hour that may be morning or evening keeps both readings;
- days(): dates, also 'the 9th' after '11 March', 'that day', 'yesterday', 'в тот же день', 'kecha';
- CaseNames: the people, companies, places, contracts and computers of the case named in a text, in any
  grammatical case ('с Денисом Кравцовым на складе'). A word that fits two of them names neither.

Only what the text says: nothing here decides what happened."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from .extract import _GENERIC
from .inflect import DocWords, all_words, is_ambiguous, settled
from .names import _initial, _initial_of, company, norm_name, same_word, words
from .reading import _ORG_WORDS
from .source_values import _MONTH, dated

A = "['’ʻʼ‘`]"                            # apostrophes of Uzbek Latin and English
_W = r"[^\W\d_]"


def one_of(table: dict[str, int]) -> str:
    return "|".join(sorted(table, key=len, reverse=True))


# --- text over several lines ---
class Said:
    """A stretch of text over one or more lines that remembers the line of every character."""

    def __init__(self, lines: list[tuple[int, str]]):
        self.text, self._at = "", []
        for n, s in lines:
            s = re.sub(r"\s+", " ", s.strip())
            if not s:
                continue
            if self.text:
                self.text += " "
                self._at.append(n)
            self.text += s
            self._at += [n] * len(s)

    def line(self, pos: int) -> int:
        return self._at[max(0, min(pos, len(self._at) - 1))] if self._at else 0

    @property
    def lines(self) -> list[int]:
        return sorted(set(self._at))


_ABBREVIATIONS = set("""mr mrs ms dr prof st ave blvd no nos jr sr inc ltd co corp approx vs etc fl rm ext tel fig art sec para vol p pp
    г гр г-н г-жа ул д кв т тов им стр руб тыс млн млрд долл см ст ч мин кг обл р-н пр просп пом каб эт тел акад проф
    sh yil k tel xon""".split())


def sentences(text: str) -> list[tuple[int, int]]:
    """(start, end) of each sentence. 'Mr. Aliev', 'R. Aliev', 'No. 5' and '10.00' do not end one."""
    out, start = [], 0
    for m in re.finditer(r"([.!?…]+)[\"»”’)\]]*(\s+)(?=[\"«“„(\[–—-]*\s*[A-ZА-ЯЁЎҚҒҲ0-9])", text):
        before = re.search(rf"({_W}(?:[\w-]|{A}(?=\w))*|\d+)$", text[start:m.start()])
        word = before.group(1) if before else ""
        if m.group(1) == "." and (word.lower() in _ABBREVIATIONS or len(word) == 1 and word.isalpha() and word.lower() not in "iяu"):
            continue
        out.append((start, m.end(1)))
        start = m.end()
    if text[start:].strip():
        out.append((start, len(text)))
    return out


# --- times of day ---
@dataclass(frozen=True)
class Clock:
    start: int
    end: int
    options: tuple[int, ...]        # minutes after midnight; two if the text does not say morning or evening
    precision: int                  # minutes: 0 as written in digits, 15 said in words, 30 'about'


_EN = {w: i + 1 for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split())}
_RU_BASE = [("час", "часа", "часу"), ("два", "двух"), ("три", "трёх", "трех"), ("четыре", "четырёх", "четырех"), ("пять", "пяти"), ("шесть", "шести"), ("семь", "семи"),
            ("восемь", "восьми"), ("девять", "девяти"), ("десять", "десяти"), ("одиннадцать", "одиннадцати"), ("двенадцать", "двенадцати"), ("тринадцать", "тринадцати"),
            ("четырнадцать", "четырнадцати"), ("пятнадцать", "пятнадцати"), ("шестнадцать", "шестнадцати"), ("семнадцать", "семнадцати"),
            ("восемнадцать", "восемнадцати"), ("девятнадцать", "девятнадцати"), ("двадцать", "двадцати")]
_RU = {w: i + 1 for i, forms in enumerate(_RU_BASE) for w in forms}
_RU_ORDINAL = {w: i + 1 for i, w in enumerate("первого второго третьего четвёртого пятого шестого седьмого восьмого девятого десятого одиннадцатого двенадцатого".split())}
_RU_ORDINAL["четвертого"] = 4
_RU_PART = {"пяти": 5, "десяти": 10, "четверти": 15, "двадцати": 20, "двадцати пяти": 25}
_EN_PART = {"five": 5, "ten": 10, "a quarter": 15, "quarter": 15, "twenty": 20, "twenty-five": 25}
_UZ = {"bir": 1, "ikki": 2, "uch": 3, f"to{A}rt": 4, "besh": 5, "olti": 6, "yetti": 7, "sakkiz": 8, f"to{A}qqiz": 9, f"o{A}n bir": 11, f"o{A}n ikki": 12, f"o{A}n": 10}

_ABOUT = re.compile(rf"(?:(?<!\w)(?:at |в )?(?:about|around|approximately|approx\.?|roughly|circa|nearly|almost|some ?time|somewhere|maybe|perhaps|около|примерно|приблизительно|где-то|"
                    rf"ориентировочно|ближе к|порядка|часов|taxminan|chamasi|tahminan|qariyb)|~)\s*(?:at|around|about|в|около|к|soat|\s)*$", re.I)
_ABOUT_AFTER = re.compile(rf"^\s*(?:,?\s*(?:or so|give or take|approximately|roughly|примерно|приблизительно|или около того|(?:ga )?yaqin|atrofida|atroflarida|chamasi)|-?ish\b)", re.I)
# an open end is not a time: 'after 18:00', 'до девяти', 'soat oltidan keyin'
_OPEN = re.compile(r"(?<!\w)(?:after|before|by|until|till|since|past|from|between|(?:no|not) (?:later|earlier|sooner) than|(?:later|earlier|sooner) than|not before|after about|после|до|с|со|к|между|не позднее|не позже|не раньше|не ранее|позже|позднее|раньше|ранее|начиная с)"
                   r"(?:\s+(?:about|around|около|примерно))?\s*$", re.I)
_AT_MOST = re.compile(r"(?<!\w)(?:at the (?:very )?(?:latest|earliest)|самое (?:позднее|раннее))\s*,?\s*(?:at|by|в|к)?\s*$", re.I)
_OPEN_WORD = re.compile(r"(?<!\w)(?:after|before|by|until|till|since|from|between|(?:no|not) (?:later|earlier|sooner) than|(?:later|earlier|sooner) than|not before|после|до|с|со|не позднее|не позже|не раньше|не ранее|позже|позднее|раньше|ранее|начиная с)\s*$", re.I)
# the end of a stretch of time: 'from 9 to 11', 'с 9:00 до 11:00'
_OF_A_THING = re.compile(r"(?<!\w)(?:the|a|an|our|my|his|her|their)\s+$", re.I)          # 'the 15:30 train', 'the nine o'clock meeting'
_RANGE = re.compile(r"(?<!\w)(?:from|between|с|со|между)\s+[\d:.]*(?:[^\W\d_]+)?(?:\s+(?:am|pm|утра|часов|часа|час))?\s*(?:to|and|till|until|до|и|по|[-–—])\s*$", re.I)
_OPEN_AFTER = re.compile(rf"^(?:dan|gacha|largacha)(?!\w)|^\s*,?\s*(?:at (?:the )?(?:very )?(?:latest|earliest)|or (?:so )?(?:earlier|later|before|after)|(?:и|или) (?:позже|позднее|раньше|ранее)|самое (?:позднее|раннее))(?!\w)|^\s*(?:ga(?!\s*yaqin)|dan|gacha|largacha|{_W}{{0,3}}dan (?:keyin|oldin))(?!\w)", re.I)

_DAY_PART = (
    ("am", rf"a\.?m\b\.?|(?:in|on|during) the (?:early |late )?morning|(?:that|this|next) morning|early morning|утра|утром|с утра|ertalab\w*|tong(?:da|gi)|saharda"),
    ("night", rf"at night|(?:that|last) night|ночи|ночью|kechasi|tun(?:da|gi)"),
    ("pm", rf"p\.?m\b\.?|(?:in|on|during) the (?:early |late )?(?:afternoon|evening)|(?:that|this) (?:afternoon|evening)|дня|дн[её]м|вечера|вечером|после обеда|пополудни|"
           rf"kunduzi|tushdan keyin|peshindan keyin|kechqurun\w*|oqshom\w*|kechki"),
)
_DAY_PART = tuple((k, re.compile(rf"(?<!\w)(?:{v})(?!\w)", re.I)) for k, v in _DAY_PART)
_COUNTED = r"%|percent|minutes?|mins?\b|hours?|days?|weeks?|months?|years?|times|people|copies|boxes|crates|pages?|metres?|meters?|km|kg|tons?|usd|eur|dollars?|мину\w*|ми[нл]\b|дней|" \
           r"сут\w*|недел\w*|месяц\w*|лет|год\w*|раз\w*|человек\w*|экземпляр\w*|штук\w*|руб\w*|долл\w*|daqiqa\w*|kun\w*|hafta\w*|oy\w*|yil\w*|marta|kishi\w*|nusxa\w*|ta\b|so" + A + r"?m"
_NOT_COUNT = rf"(?!\s*(?:{_COUNTED}))"
# what may follow an hour said without 'o'clock': the end, a comma, or a word that cannot be counted
_ENDS = rf"(?=\s*(?:$|[.,;:!?)\]\"”»—–-]|(?:sharp|exactly|in the|at night|that|this|on|when|and|or|but|we|i|he|she|they|local|then|o{A}?clock|" \
        rf"a\.?m|p\.?m|утра|дня|вечера|ночи|часов|часа|час|мы|я|он|она|они|когда|и|а|но|ровно|по|местного|[A-Z]\w+ time)(?!\w)))"

_MINUTES_EN = {"oh five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "twenty-five": 25, "twenty five": 25, "thirty": 30, "thirty-five": 35, "thirty five": 35, "forty": 40, "forty-five": 45, "forty five": 45, "fifty": 50, "fifty-five": 55, "fifty five": 55}
_MINUTES_RU = {"ноль пять": 5, "десять": 10, "пятнадцать": 15, "двадцать": 20, "двадцать пять": 25, "тридцать": 30, "тридцать пять": 35, "сорок": 40, "сорок пять": 45, "пятьдесят": 50, "пятьдесят пять": 55}
_MINUTES_UZ = {"besh": 5, f"o{A}n": 10, f"o{A}n besh": 15, "chorak": 15, "yigirma": 20, "yigirma besh": 25}

_TIMES = [  # (pattern, how to read it)
    ("digits", re.compile(r"(?<![\d.:/,-])([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?(?![\d:])")),
    ("digits", re.compile(rf"(?<![\w.])(?:в|во|к|с|до|около|после|часов в|примерно в|at|soat|соат)\s+([01]?\d|2[0-3])[.-]([0-5]\d)(?!\d|\.\d|\s*(?:usd|%|руб|so{A}?m))", re.I)),
    ("digits", re.compile(r"(?<!\d)([01]?\d|2[0-3])\s*(?:часов|часа|час|ч\.?)\s*([0-5]?\d)\s*(?:минут\w*|мин\.?|м\.?)(?!\w)", re.I)),
    ("digits", re.compile(r"(?<!\d)([01]\d|2[0-3])([0-5]\d)\s*(?:hrs|hours|h)\b")),
    ("minutes", re.compile(rf"(?<!\w)({one_of(_EN)})[ -]({one_of(_MINUTES_EN)})(?!\w|\s*(?:%|percent|thousand|hundred|million|usd|dollars|people|years?|days?|minutes))", re.I)),
    ("minutes", re.compile(rf"(?<!\w)(?:в|во|около|к|с|до|после)\s+({one_of(_RU)})\s+({one_of(_MINUTES_RU)})(?!\w|\s*(?:%|процент|тысяч|сотен|миллион|руб|долл|человек|лет|дн))", re.I)),
    ("past_uz", re.compile(rf"(?<!\w)(?:soat\s+)?({one_of(_UZ)})dan\s+({one_of(_MINUTES_UZ)})(?:ta|\s+(?:daqiqa|minut))?\s+o{A}t(?:ganda|gan|ib)(?!\w)", re.I)),
    ("to_uz", re.compile(rf"(?<!\w)(?:soat\s+)?({one_of(_UZ)})ga\s+({one_of(_MINUTES_UZ)})(?:ta|\s+(?:daqiqa|minut))?\s+qolganda(?!\w)", re.I)),
    ("half_en", re.compile(rf"(?<!\w)half[ -](?:past )?({one_of(_EN)}|\d{{1,2}})(?!\w)", re.I)),
    ("past_en", re.compile(rf"(?<!\w)({one_of(_EN_PART)})(?: minutes)? past ({one_of(_EN)})(?!\w)", re.I)),
    ("to_en", re.compile(rf"(?<!\w)({one_of(_EN_PART)})(?: minutes)? to ({one_of(_EN)}){_ENDS}", re.I)),
    ("half_ru", re.compile(rf"(?<!\w)(?:половин[аеуы]\s+|пол-?)({one_of(_RU_ORDINAL)})(?!\w)", re.I)),
    ("quarter_ru", re.compile(rf"(?<!\w)четверть\s+({one_of(_RU_ORDINAL)})(?!\w)", re.I)),
    ("near_ru", re.compile(rf"(?<!\w)в\s+(начале|конце)\s+({one_of(_RU_ORDINAL)})(?!\w)", re.I)),
    ("near_en", re.compile(rf"(?<!\w)(?:shortly|just|soon|a (?:little|bit)|a few minutes)\s+(after|before)\s+({one_of(_EN)}|\d{{1,2}}){_ENDS}", re.I)),
    ("to_ru", re.compile(rf"(?<!\w)без\s+({one_of(_RU_PART)})(?:\s+минут)?\s+({one_of(_RU)})(?!\w)", re.I)),
    ("half_uz", re.compile(rf"(?<!\w)soat\s+({one_of(_UZ)}|\d{{1,2}})\s+yarim(?:da|larda|lar)?(?!\w)", re.I)),
    ("half_uz", re.compile(rf"(?<!\w)({one_of(_UZ)})\s+yarim(?:da|larda)(?!\w)", re.I)),
    ("noon", re.compile(rf"(?<!\w)(?:(?:at|around|about) (?:noon|midday)|в полдень|около полудня|(?:aynan )?(?:tush|peshin)(?:da| payti(?:da)?))(?!\w)", re.I)),
    ("midnight", re.compile(rf"(?<!\w)(?:(?:at|around|about) midnight|в полночь|около полуночи|yarim (?:tun|kecha)(?:da|si)?)(?!\w)", re.I)),
    ("hour", re.compile(rf"(?<![\d.:,/-])(\d{{1,2}})(?=\s*(?:a\.?m|p\.?m)\b)", re.I)),
    ("hour", re.compile(rf"(?<!\w)({one_of(_EN)}|\d{{1,2}})\s*o{A}?\s?clock(?!\w)", re.I)),
    ("hour", re.compile(rf"(?<!\w)(?:at|around|about|until|till|by|before|after|nearly|almost|approximately|roughly|~)\s*({one_of(_EN)}|\d{{1,2}})(?![\w:]|[.,-]\d){_NOT_COUNT}{_ENDS}", re.I)),
    ("hour", re.compile(rf"(?<!\w)(?:в|во|к|с|до|около|после|примерно в|часов в|где-то в|~)\s*({one_of(_RU)}|\d{{1,2}})(?![\w:]|[.,-]\d){_NOT_COUNT}{_ENDS}", re.I)),
    ("hour", re.compile(rf"(?<!\w)({one_of(_RU)}|\d{{1,2}})\s+(?:часов|часа|час)\s+(?=утра|дня|вечера|ночи|ровно)", re.I)),
    ("hour", re.compile(rf"(?<!\w)(?:soat|соат)\s+(?:taxminan\s+|chamasi\s+)?({one_of(_UZ)}|\d{{1,2}})\s*(lar)?(?:da|larda|lar|ga|dan|gacha|larga|да|ларда)?(?![\w:]|[.,-]\d)", re.I)),
]


def _number(word: str) -> int | None:
    w = re.sub(A, "'", word.lower())
    if w.isdigit():
        return int(w)
    for table in (_EN, _RU):
        if w in table:
            return table[w]
    return next((n for k, n in _UZ.items() if re.fullmatch(k, w)), None)


def _minutes(words_: str) -> int:
    w = re.sub(A, "'", " ".join(words_.lower().split()))
    for table in (_MINUTES_EN, _MINUTES_RU):
        if w in table:
            return table[w]
    return next(n for k, n in _MINUTES_UZ.items() if re.fullmatch(k, w))


def _part_of_day(text: str, start: int, end: int, near_only: bool) -> str | None:
    """'in the morning', 'вечера' said of the time at start..end: right after it, right before it, else the only
    such word of the sentence."""
    after, before = text[end:end + 40], text[max(0, start - 40):start]
    for k, pat in _DAY_PART:
        if (m := pat.search(after)) and re.fullmatch(r"[\s,]*(?:часов|часа|час|o.?clock|sharp|ровно)?[\s,]*", after[:m.start()], re.I):
            return k
    for k, pat in _DAY_PART:
        for m in pat.finditer(before):
            if re.fullmatch(r"[\s,]*(?:at|around|about|approximately|в|около|примерно|soat|taxminan|\s|,)*", before[m.end():], re.I):
                return k
    if near_only:
        return None
    a, b = next(((x, y) for x, y in sentences(text) if x <= start < y), (0, len(text)))
    found = {k for k, pat in _DAY_PART if pat.search(text[a:b])}
    return next(iter(found)) if len(found) == 1 else None


def _half(minutes: int, part: str | None) -> tuple[int, ...]:
    """A time of the twelve-hour clock with the part of the day applied; both halves if none is said."""
    if minutes >= 13 * 60 or minutes == 0:
        return (minutes % 1440,)
    h12 = minutes % 720
    if part == "am":
        return (h12,)
    if part == "pm":
        return (h12 + 720,)
    if part == "night":
        return (h12,) if h12 < 6 * 60 else (h12 + 720,)
    return (h12, h12 + 720)


_BOUND_NOON = re.compile(r"(?<!\w)(?:(?:by|until|till|before|after|since|past) (?:noon|midday|midnight)|(?:к|до|после|с) (?:полудн|полуноч)\w+|(?:tush|peshin)gacha)(?!\w)", re.I)


def clocks(text: str, every: bool = False) -> list[Clock]:
    """The times of day a text states. 'after six', 'до девяти', 'the 15:30 train' state none; `every`: these too, for the
    list of what a person should read."""
    out: list[Clock] = [Clock(m.start(), m.end(), (), 0) for m in _BOUND_NOON.finditer(text)] if every else []
    for how, pat in _TIMES:
        for m in pat.finditer(text):
            first = next((i for i in range(1, (m.re.groups or 0) + 1) if m.group(i)), None) if how in ("digits", "hour") else None
            a, b = (m.start(first) if first else m.start()), m.end()
            if any(a < c.end and c.start < b for c in out):
                continue
            lead, rest = text[max(0, a - 30):a], text[b:b + 24]
            inside = text[m.start():a]                          # the preposition the pattern itself took
            digits, options = how == "digits", ()
            if digits:
                h, mi = int(m.group(1)), int(m.group(2))
                part = _part_of_day(text, a, b, near_only=True)
                options = (_half(h * 60 + mi, part)[0] if part and h <= 12 else h * 60 + mi,)
                if (half := re.match(r"\s*([ap])\.?\s?m\b", rest, re.I)) and h <= 12:
                    options = (h % 12 * 60 + mi + (720 if half.group(1).lower() == "p" else 0),)
            elif how in ("noon", "midnight"):
                options = (720,) if how == "noon" else (0,)
            elif how in ("minutes", "past_uz", "to_uz"):        # 'at eight ten', 'soat sakkizdan o'n daqiqa o'tganda'
                n, mi = _number(m.group(1)), _minutes(m.group(2))
                options = _half((n * 60 + (-mi if how == "to_uz" else mi)) % 1440 or 720, _part_of_day(text, a, b, near_only=False))
            elif how in ("near_ru", "near_en"):                 # 'в начале седьмого', 'shortly after six': ten past six, give or take
                n = _RU_ORDINAL[m.group(2).lower()] - 1 if how == "near_ru" else _number(m.group(2))
                if n is None or n > 23:
                    continue
                late = m.group(1).lower() in ("конце", "before")
                options = _half((n * 60 + (50 if how == "near_ru" and late else -10 if late else 10)) % 1440 or 720, _part_of_day(text, a, b, near_only=False))
            else:
                n = _number(m.group(2 if how in ("past_en", "to_en", "to_ru") else 1)) if how not in ("half_ru", "quarter_ru") else _RU_ORDINAL.get(m.group(1).lower())
                if n is None or n > 23 or n == 0:
                    continue
                minutes = {"half_en": n * 60 + 30, "half_uz": n * 60 + 30, "half_ru": n * 60 - 30, "quarter_ru": n * 60 - 45}.get(how, n * 60)
                if how == "past_en":
                    minutes = n * 60 + _EN_PART[m.group(1).lower()]
                elif how == "to_en":
                    minutes = n * 60 - _EN_PART[m.group(1).lower()]
                elif how == "to_ru":
                    minutes = n * 60 - _RU_PART[m.group(1).lower()]
                options = _half(minutes, _part_of_day(text, a, b, near_only=False))
            about = bool(_ABOUT.search(lead + inside if first else lead) or _ABOUT.search(text[max(0, m.start() - 30):a]) or _ABOUT_AFTER.match(rest)
                         or how in ("noon", "midnight") and re.match(r"(?:around|about|около)", m.group(0), re.I) or how == "near_ru" or how == "near_en"
                         or re.search(r"larda?$", m.group(0), re.I) or re.match(r"\s*larda?(?!\w)", rest, re.I))
            if every:
                out.append(Clock(a, b, options, 0))
                continue
            if _RANGE.search(text[max(0, a - 40):a]) or how in ("digits", "hour") and _OF_A_THING.search(text[:a]):
                continue
            lead = text[max(0, a - 30):a]
            lead = lead[:near.start()] + " " if about and (near := _ABOUT.search(lead)) else lead        # 'until about four' is open too
            if how == "hour" and re.search(r"ga$", m.group(0)) and re.match(r"soat", m.group(0), re.I) and not about:
                continue                                        # 'soat uchga': for three, an appointment
            if _AT_MOST.search(text[:a]) or how not in ("near_ru", "near_en") and (_OPEN_WORD if about else _OPEN).search(lead) or not about and re.search(r"(?:dan|gacha)$", m.group(0), re.I) or _OPEN_AFTER.match(rest):
                continue
            out.append(Clock(a, b, options, 30 if about else 0 if digits else 15))
    out.sort(key=lambda c: c.start)
    if every:
        return out
    # 'at two o'clock, 14:00 sharp', 'around six, 18:00': one time said twice
    merged: list[Clock] = []
    for c in out:
        last = merged[-1] if merged else None
        if last and re.fullmatch(rf"[\s,–—-]*(?:sharp|exactly|or|i\.?e\.?|that is|то есть|ya{A}?ni|in the \w+)?[\s,–—-]*", text[last.end:c.start], re.I) and set(last.options) & set(c.options):
            both = tuple(o for o in last.options if o in c.options)
            merged[-1] = Clock(last.start, c.end, both, max(last.precision if last.precision == 30 else 0, c.precision if c.precision == 30 else 0)
                               if 0 in (last.precision, c.precision) else max(last.precision, c.precision))
        else:
            merged.append(c)
    return merged


def working_hour(c: Clock, kind: str, at_work: bool = False) -> Clock:
    """An hour said without 'in the morning' about a working day: people come to work at eight in the morning and leave
    at seven in the evening. Elsewhere 'at three' is in the afternoon, and 'at seven' stays open."""
    if len(c.options) == 1:
        return c
    usual = {"ARRIVAL": (360, 720), "DEPARTURE": (900, 1230)}.get(kind) if at_work else None
    for low, high in ([usual] if usual else []) + [(465, 1125)]:
        fits = [o for o in c.options if low <= o <= high]
        if len(fits) == 1:
            return Clock(c.start, c.end, (fits[0],), c.precision)
    return c


# a stretch of time: 'from 14 to 18', 'с девяти до шести', '8:00 to 19:00', 'soat 14 dan 18 gacha'
_T = rf"\d{{1,2}}(?:[:.]\d{{2}})?|{one_of(_EN)}|{one_of(_RU)}|{one_of(_UZ)}"
_HOUR_WORD = rf"(?:\s*(?:a\.?m\.?|p\.?m\.?|o{A}?\s?clock|часов|часа|час|ч\.?|утра|дня|вечера|in the (?:morning|afternoon|evening)))?"
_STRETCHES = tuple(re.compile(p, re.I) for p in (
    rf"(?<![\w:.])(?:from|between|с|со|между)\s+({_T}){_HOUR_WORD}\s+(?:to|and|till|until|up to|до|и)\s+(?:about\s+|around\s+|около\s+)?({_T})(?!\w|[:.]\d)",
    r"(?<![\w:.])(\d{1,2}:\d{2})\s*(?:to|till|until|до|[-–—])\s*(\d{1,2}:\d{2})(?![\d:])",
    rf"(?<![\w:.])(?:soat\s+)?({_T})\s*(?:dan|lardan)\s+(?:soat\s+)?({_T})\s*(?:gacha|largacha)(?!\w)"))


def stretch_spans(text: str) -> list[tuple[int, int]]:
    """Where 'from 14 to 18' and 'between two and four' stand."""
    return [m.span() for pat in _STRETCHES for m in pat.finditer(text)]


def stretch(text: str) -> tuple[int, int] | None:
    """(from, to) in minutes after midnight, if the text names one stretch of a day; None if it is open whether an hour
    is in the morning or in the evening."""
    found = []
    for pat in _STRETCHES:
        for m in pat.finditer(text):
            ends = []
            for g in (1, 2):
                h, _, mi = m.group(g).replace(".", ":").partition(":")
                n = _number(h)
                if n is None or n > 24 or mi and int(mi) > 59:
                    break
                options = (n * 60 + int(mi or 0),) if mi or n > 12 else _half(n * 60, _part_of_day(text, m.start(g), m.end(g), near_only=True))
                c = working_hour(Clock(m.start(g), m.end(g), options, 0), "SIGHTING")
                if len(c.options) > 1:
                    break
                ends.append(c.options[0])
            if len(ends) == 2 and ends[0] < ends[1] and not re.match(rf"[\s-]*(?:{'|'.join(_MONTH)}|{_COUNTED})", text[m.end():], re.I):
                found.append((ends[0], ends[1]))
    return found[0] if len(set(found)) == 1 else None


# a part of the day without a clock: the middle and half the length of the window
WINDOWS = {"am": (9 * 60, 180), "pm": (15 * 60, 180), "evening": (20 * 60, 180), "lunch": (13 * 60, 60), "day": (13 * 60 + 30, 270)}
OFFICE_HOURS = {"am": (10 * 60 + 30, 90), "pm": (15 * 60, 180), "lunch": (13 * 60, 60)}         # an office that takes papers opens at nine
_EVENING = re.compile(rf"(?<!\w)(?:evening|вечер\w*|kechqurun\w*|oqshom\w*)(?!\w)", re.I)


_LUNCH = re.compile(r"(?<!\w)(?:(?:at|over|during) (?:the )?lunch(?:time)?(?: break)?|at lunch ?time|(?:в|во время) обеда?|в обеденн\w+ \w+|tushlik(?:da| payt\w*| vaqt\w*))(?!\w)", re.I)


_WHOLE_DAY = re.compile(rf"(?<!\w)(?:(?:all|the whole|the entire) day(?: long)?|from morning (?:to|till|until) (?:evening|night)|(?:весь|целый) день|с утра до (?:вечера|ночи)|(?:kun bo{A}yi|butun kun|ertalabdan kechgacha))(?!\w)", re.I)


def part_of_day(text: str) -> str | None:
    """'am', 'pm', 'evening', 'lunch' or 'day' (the whole working day) if the text names one part of the day and no hour."""
    if _WHOLE_DAY.search(text):
        return "day"
    if _LUNCH.search(text):
        return "lunch"
    found = {k if k != "pm" or not _EVENING.search(m.group(0)) else "evening" for k, pat in _DAY_PART for m in pat.finditer(text)}
    return next(iter(found)) if len(found) == 1 and "night" not in found else None


# --- days ---
@dataclass(frozen=True)
class Day:
    start: int
    end: int
    day: date


_NEXT = re.compile(rf"(?<!\w)(?:(?:the )?(?:next|following) (?:day|morning|afternoon|evening)|the day after|на следующ(?:ий день|ее утро)|наутро|ertasi(?:ga)?(?: kuni)?|keyingi kuni?)(?!\w)", re.I)
_BEFORE = re.compile(r"(?<!\w)(?:the (?:day|evening|night) before|the previous (?:day|evening)|накануне|днём раньше|днем раньше|bir kun oldin)(?!\w)", re.I)
_SAME = re.compile(rf"(?<!\w)(?:(?:that|the same) (?:same )?(?:day|morning|afternoon|evening|night|time)|on that day|в (?:тот|этот)(?: же)? (?:день|вечер)|(?:тем|этим) (?:утром|вечером)|"
                   rf"(?:в )?то утро|того дня|o{A}sha (?:kun\w*|oqshom\w*|kecha\w*|tong\w*)|shu kuni)(?!\w)", re.I)
_YESTERDAY = re.compile(r"(?<!\w)(?:yesterday|вчера|kecha(?!\w*(?:si|qurun))|кеча)(?!\w)", re.I)
_TODAY = re.compile(r"(?<!\w)(?:today|this morning|сегодня|bugun|бугун)(?!\w)", re.I)


# 'the contract of 6 October', 'акт от 06.10.2026': the day of a paper, not of what happened
_PAPERS_DAY = re.compile(r"(?:(?<!\w)(?:dated|от)|(?<!morning)(?<!afternoon)(?<!evening)(?<!night)(?<!day)(?<!hours) of)\s+(?:the\s+)?$", re.I)
_PAPERS_DAY_UZ = re.compile(r"^dagi\s+(?:shartnoma|hujjat|xat|hisob|dalolatnoma|buyruq|taklif|ariza|bayonnoma)", re.I)


# 'by 20 October', 'до 20 октября', 'two days after the 20th': a bound, not the day something happened
_OPEN_DAY = re.compile(r"(?<!\w)(?:before|after|by|until|till|since|from|prior to|as of|(?:no|not) (?:later|earlier) than|(?:later|earlier) than|к|до|после|с|со|начиная с|накануне|не позднее|не позже|не ранее|не раньше)\s+(?:the\s+)?$", re.I)
_TWO_DAYS = re.compile(r"(?<![\d:.])\d{1,2}(?:st|nd|rd|th|-?(?:го|ого|е))?(?:\s+[^\W\d_]{3,9})?\s+(?:or|или|yoki)\s+(?:on\s+|на\s+)?(?:the\s+)?(?:\d{1,2}(?![\d:])|(?:day|next|following|previous|следующ\w+|дн[её]м|ertasi\w*)(?!\w))", re.I)
_LAST_YEAR = re.compile(r"^\s*,?\s*(?:of\s+)?(?:last year|the (?:previous|last) year|прошлого года|прошлом году|o.?tgan yil\w*)", re.I)


def open_day(text: str) -> bool:
    """Does a text name a day only as a bound ('by 20 October') or as one of two ('on 20 or 21 October')?"""
    return bool(_TWO_DAYS.search(text)) or any(_is_open(text, x) for x in dated(text))


def _is_open(text: str, x: tuple) -> bool:
    own, after = text[x[0]:x[1]], text[x[1]:]
    return bool(_OPEN_DAY.search(text[:x[0]]) or re.search(r"(?:gacha|dan)$", own, re.I) and not re.match(r"\s*\d|\s+[\w-]*gacha", after) or re.search(r"(?:gacha)$", own, re.I) or re.search(r"(?:ning|ga)$", own, re.I) and re.match(r"\s*(?:ertasi|qadar)", after, re.I))


def days(text: str, said_on: date | None, last: date | None = None, every: bool = False) -> list[Day]:
    """The days a text names. `said_on`: when it was said (gives the year, 'yesterday'). `last`: the last day named
    before, for 'the 9th' and 'that day'. `every`: also the days that are only a bound ('by 20 October')."""
    found = sorted(x for x in dated(text) if not _PAPERS_DAY.search(text[:x[0]]) and not _PAPERS_DAY_UZ.match(re.sub(r"^.*?(dagi)$", r"\1", text[x[0]:x[1]]) + text[x[1]:] if text[x[0]:x[1]].endswith("dagi") else text[x[1]:])
                   and (every or not _is_open(text, x)))
    whole = [x for x in found if x[3] is not None]
    out: list[Day] = []
    for a, b, y, m, d in found:
        if m is None and any(a < w[1] and w[0] < b for w in whole):
            continue                                            # 'the 25th' of 'the 25th of May'
        month_of = last or said_on
        if m is None:
            if out:
                month_of = out[-1].day
            elif whole:
                month_of = _real(whole[0][2] or (said_on.year if said_on else 0), whole[0][3], whole[0][4]) or month_of
            if month_of is None:
                continue
            y, m = month_of.year, month_of.month
        if y is None:
            if said_on is None:
                continue
            y = said_on.year - bool(_LAST_YEAR.match(text[b:]))
            if (guess := _real(y, m, d)) and guess > said_on + timedelta(days=7):
                y -= 1                                          # 'on 20 December' said in January
        if when := _real(y, m, d):
            out.append(Day(a, b, when))
    if last:
        out += [Day(m.start(), m.end(), last) for m in _SAME.finditer(text) if not out]
        out += [Day(m.start(), m.end(), last + timedelta(days=n)) for pat, n in ((_NEXT, 1), (_BEFORE, -1)) for m in pat.finditer(text) if not out]
    if said_on:
        out += [Day(m.start(), m.end(), said_on - timedelta(days=1)) for m in _YESTERDAY.finditer(text)]
        out += [Day(m.start(), m.end(), said_on) for m in _TODAY.finditer(text)]
    return sorted(out, key=lambda x: x.start)


def _real(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


# --- names of the case ---
@dataclass(frozen=True)
class Named:
    start: int
    end: int
    id: str | None                  # None: the words fit two people of the case
    text: str
    sure: bool = True               # False: a short name that only one of the case fits


_TOKEN = re.compile(rf"{_W}+(?:{A}{_W}+)*")
_ORG_ENDS = ("LLC", "Ltd", "Inc", "JSC", "MChJ", "AJ", "ning")
_AT_A_PLACE = r"(?<!\w)(?:at|in|on|near|from|to|into|inside|outside|в|во|на|у|из|от|возле|около|до|с)\s+(?:the\s+)?(?:[\w'’-]+\s+){0,2}[\"«“„(]?$"
_BARE_PLACE = re.compile(r"(?<!\w)(?:(?:at|to|from|in|left|reached)\s+([a-z]{3,})|(?:в|во|на|из|с|до|от|у|около)\s+([а-яё]{3,}))(?!\w)|(?<!\w)([a-z]{3,}(?:da|dan|ga|dagi))(?!\w)", re.I)
_PLACE_KIND = set("""hotel inn hostel motel guesthouse restaurant cafe bar teahouse choyxona choykhona mehmonxona gostinitsa restoran kafe office branch building centre center plant factory warehouse store shop
    street avenue road square lane boulevard ulitsa prospekt kochasi kocha the of and no""".split())
# how a place stands in its sentence: at it, to it, from it, near it
_WAY_WORDS = {
    "near": "near to|near|outside of|outside|opposite|behind|beside|next to|close to|not far from|around|past|across from|у|около|возле|рядом со|рядом с|недалеко от|неподалёку от|неподалеку от|напротив|за|перед|мимо|вокруг",
    "from": "from|out of|off|left|leave|leaves|leaving|departed|из|с|со|от|покинул|покинула|покинули",
    "to": "to|into|onto|towards|toward|for|reached|reach|entered|к|ко|до",
    "at": "at|in|inside|on|within|в|во|на|внутри",
}
_WAY_OF = {w: k for k, ws in _WAY_WORDS.items() for w in ws.split("|")}
_IN_IT = r"building|premises|office|rooms?|hall|lobby|reception|gates?|yard|grounds?|territory|area|entrance|corridor|basement|stores?|canteen|kitchen|car park|помещени\w+|здани\w+|территори\w+|кабинет\w*|комнат\w+|зал\w*|двор\w*|" \
         r"проходн\w+|ворот\w*|столов\w+|коридор\w*|вестибюл\w*|подвал\w*|склад\w*|цех\w*|вагончик\w*"
_KIND_OF_PLACE = r"hotel|inn|hostel|teahouse|restaurant|cafe|bar|bank|branch|plant|factory|warehouse|school|shop|centre|center|clinic|hospital|гостиниц\w*|отел\w*|хостел\w*|чайхан\w*|ресторан\w*|кафе|бар\w*|банк\w*|филиал\w*|отделени\w+|завод\w*|фабрик\w+|" \
                 r"склад\w*|школ\w+|магазин\w*|центр\w*|клиник\w+|больниц\w+"
_WAY = re.compile(rf"(?<!\w)({'|'.join(sorted(_WAY_OF, key=len, reverse=True))})\s+(?:(?:the|our|my|this|that|same|main|own|{_IN_IT}|{_KIND_OF_PLACE}|of|[а-яё]{{2,}}(?:ом|ем|ой|ей|ого|его|ую|ый|ий|их|ых|ей))\s+){{0,4}}[\"«“„(]*$", re.I)
_WAY_UZ = (("from", re.compile(r"dan$", re.I)), ("to", re.compile(r"(?:ga|ka|qa)$", re.I)), ("at", re.compile(r"(?:da|dagi)$", re.I)))
_BESIDE_UZ = re.compile(rf"\s*(?:yon|old|yaqin|ro{A}para|atrof|orqa|tashqari)[a-z]*(?:da|dan|ga)(?!\w)", re.I)
_INSIDE_UZ = re.compile(r"\s*(?:bino|hudud|ich|hovli|darvoza|xona|zal)[a-z]*(dan|ga|da)(?!\w)", re.I)
_TITLES = {"mr", "mrs", "ms", "miss", "dr", "г-н", "г-жа", "господин", "госпожа", "господином", "госпожой", "гражданин", "гражданка", "janob", "xonim", "opa", "aka", "fuqaro"}


# 'the site of another company', 'главный офис фирмы «Орион»', 'the head office of Orion LLC'
_SOMEBODY_ELSES = re.compile(r"\s+(?:(?:of|at)\s+(?:another|(?:the )?other|a different|some|their|his|her)(?!\w)|of\s+(?:the\s+)?(?:(?-i:[A-Z])\w+\s+(?-i:[A-Z]|LLC|Ltd|Inc|JSC))|(?:другой|другого|друг\w+|чуж\w+|соседн\w+|их|его|её|ее)(?!\w)|(?:(?:фирм|компани|организаци|предприяти)\w+\s+)?(?:(?:ООО|ОАО|ЗАО|АО|ИП|ЧП|ТОО)\s*)?[\"«“„](?-i:[A-ZА-ЯЁ])|(?:ООО|ОАО|ЗАО|АО|ИП|ЧП|ТОО)\s)", re.I)


# 'at another site', 'в их главном офисе', 'boshqa qurilish maydonida'
_ANOTHER = re.compile(rf"(?<!\w)(?:another|other|a different|different|their|his|her|new|old|former|second|neighbou?ring|друг(?:ой|ом|ого|ую|ие|их)|чуж\w+|их|его|её|ее|нов\w+|стар\w+|бывш\w+|соседн\w+|втор\w+|boshqa|ularning|uning|qo{A}shni|begona|yangi|eski|ikkinchi)\s+(?:{_W}+\s+)?[\"«“„]?$", re.I)


class CaseNames:
    """Finds the people, companies, places, contracts and computers of the case in a text."""

    def __init__(self, text: str, entities: list[dict], locations: list[tuple], relations: list[dict] = (), *, labels: dict[str, str] | None = None):
        self.forms, self.labels = DocWords(text), labels or {}
        self.forms.words                                    # finds out whether the text is Uzbek
        self.names = {e["id"]: e["name"] for e in entities}
        self.people: dict[str, list[list[str]]] = {}
        self._by_start: dict[str, list[tuple[str, str]]] = {}
        for e in entities:
            if e["type"] != "Person":
                continue
            own = [words(n) for n in [e["name"], *(e.get("aliases") or [])] if not re.fullmatch(r"[a-z][a-z0-9]*[._-][a-z0-9]+", n)]
            self.people[e["id"]] = own
            for w in {w for ws in own for w in ws if not _initial(w)}:
                self._by_start.setdefault(norm_name(w)[:2], []).append((e["id"], w))
        name_words = {norm_name(w) for ws in self.people.values() for n in ws for w in n}
        self.companies = [(e["id"], ws) for e in entities if e["type"] == "Organization" for n in [e["name"], *(e.get("aliases") or [])] if (ws := company(n)[0])]
        towns = {norm_name(city) for _, _, city in locations if city}
        firsts: dict[str, set[str]] = {}
        for eid, ws in self.companies:
            firsts.setdefault(norm_name(ws[0]), set()).add(eid)
        self.companies += [(next(iter(ids)), [w]) for w, ids in firsts.items() if len(ids) == 1 and len(w) >= 5 and w not in _GENERIC | _ORG_WORDS | name_words | towns]
        self.places = [(lid, ws) for lid, names, _ in locations for n in names if (ws := all_words(n)) and max(map(len, ws)) >= 3]
        self.cities = {lid: city for lid, _, city in locations}
        self.bare = {norm_name(ws[-1]): lid for lid, ws in self.places if len(ws) == 1 or len(ws) == 2 and ws[0] == "the"}
        cities = {norm_name(c) for c in self.cities.values() if c}
        own_words: dict[str, set[str]] = {}
        for lid, ws in self.places:
            for w in ws:
                k = norm_name(w)
                if len(k) >= 5 and k not in _GENERIC and k not in cities and k not in name_words and not k.isdigit():
                    own_words.setdefault(k, set()).add(lid)
        self.place_words = {k: next(iter(ids)) for k, ids in own_words.items() if len(ids) == 1}
        cores: dict[tuple, set[str]] = {}                   # 'Ala Tau' of 'Hotel Ala-Tau': two words and more
        for lid, names, _ in locations:
            for n in names:
                own = [w for w in all_words(n.split(",")[0]) if norm_name(w) not in _GENERIC | _PLACE_KIND and not w.isdigit()]
                if 2 <= len(own) <= 3 and not {norm_name(w) for w in own} & (cities | name_words):
                    cores.setdefault(tuple(own), set()).add(lid)
        self.cores = [(next(iter(ids)), list(ws)) for ws, ids in cores.items() if len(ids) == 1]
        self.contracts = {re.sub(r"[^\w]+", " ", norm_name(e["name"])).strip(): e["id"] for e in entities if e["type"] == "Contract"}
        self.parties: dict[str, set[str]] = {}
        for r in relations:
            if r["type"] == "PARTY_TO":
                self.parties.setdefault(r["to"], set()).add(r["from"])
        self.devices = {n.lower(): e["id"] for e in entities if e["type"] == "Device" for n in [e["name"], *(e.get("aliases") or [])] if re.search(r"\d", n)}
        self.files = {e["name"].lower(): e["id"] for e in entities if e["type"] == "File"}
        self.in_full: set[str] = set(self.labels.values())      # who the document names with a given name and a surname
        for m in self.people_in(text):
            if m.id and len([w for w in words(m.text) if not _initial(w)]) >= 2:
                self.in_full.add(m.id)

    # --- people ---
    def _fits(self, w: str) -> dict[str, bool]:
        """Who of the case has this word as a name, in any grammatical case: {id: the form is clear}."""
        out: dict[str, bool] = {}
        for pid, base in self._by_start.get(norm_name(w)[:2], ()):
            if same_word(w, base):
                out[pid] = True
            elif len(w) > 3 and self.forms.same(w, base):
                out[pid] = out.get(pid, False) or not is_ambiguous(w, base)
        return out

    def people_in(self, text: str) -> list[Named]:
        tokens = []                                         # (start, end, word, {person: clear}, is an initial, is a title)
        for m in _TOKEN.finditer(text):
            t = m.group(0)
            low = (words(t) or [""])[0]
            dot = text[m.end():m.end() + 1] == "."
            initial = t[0].isupper() and dot and (len(t) == 1 or norm_name(t) in ("sh", "ch", "yu", "ya", "zh", "kh"))
            fits = self._fits(low) if t[0].isupper() and low and not initial else {}
            tokens.append((m.start(), m.end(), low, fits, initial, t.lower() in _TITLES))
        out, i = [], 0
        while i < len(tokens):
            s, e, low, fits, initial, _ = tokens[i]
            label = text[s:e]
            if label in self.labels and (e == len(text) or not text[e].isalnum()):
                out.append(Named(s, e, self.labels[label], label))
                i += 1
                continue
            if not fits and not initial:
                i += 1
                continue
            j, run = i, []
            while j < len(tokens) and (tokens[j][3] or tokens[j][4]) and (not run or re.fullmatch(r"\.?[\s-]{1,2}", text[run[-1][1]:tokens[j][0]])):
                run.append(tokens[j])
                j += 1
            while run and not any(x[3] for x in run):
                run = []
            if run:
                found = self._who(run, text)
                out += found
            i = max(j, i + 1)
        return out

    def _who(self, run: list, text: str) -> list[Named]:
        """The person a run of name words means: 'R. Aliev', 'Мээрим Осмоновой', 'Yusupova Malika Rustamovna'."""
        full = [x for x in run if x[3]]
        can = set.intersection(*(set(x[3]) for x in full))
        for x in run:
            if x[4]:
                taken = {w[2] for w in full}
                can = {p for p in can if any(_initial_of(x[2], w) for ws in self.people[p] for w in ws if not any(same_word(w, t) or self.forms.same(t, w) for t in taken))}
        if not can:                                     # two people next to each other: each word for itself
            return [n for x in full for n in self._who([x], text)] if len(run) > 1 else []
        before, after = text[:run[0][0]], text[run[-1][1]:]
        clear = {p for p in can if all(x[3][p] for x in full)} or {p for p in can if len(full) == 1 and any(settled(full[0][2], w, before, after) for ws in self.people[p] for w in ws if not _initial(w))}
        some = {p for p in can if any(x[3][p] for x in full)}
        # one clear word settles a doubtful form next to it: 'Аида Абдыкадырова' is not a case of Абдыкадыров
        best = clear or (some or can if len(run) > 1 else set())
        if len(best) > 1:
            best = best & self.in_full if len(best & self.in_full) == 1 else best
        s, e = run[0][0], run[-1][1]
        sure = len(full) > 1 or not any(True for p in best if p not in self.in_full)
        return [Named(s, e, next(iter(best)) if len(best) == 1 else None, text[s:e], sure)]

    # --- companies, places ---
    def _phrases(self, text: str, names: list[tuple[str, list[str]]], capital: bool) -> list[Named]:
        tokens = [(m.start(), m.end(), w) for m in re.finditer(rf"{_W}+(?:{A}{_W}+)*|\d+", text) for w in (all_words(m.group(0)) or [""])[:1]]
        hits = []
        for eid, ws in names:
            for i in range(len(tokens) - len(ws) + 1):
                part = tokens[i:i + len(ws)]
                if not self.forms.same(part[0][2], ws[0]) or not all(self.forms.same(t[2], w) for t, w in zip(part, ws)):
                    continue
                if capital and (not text[part[0][0]].isupper() or len(ws) == 1 and re.match(rf"\s+(?!(?:LLC|Ltd|Inc|JSC|MChJ|ООО|АО)(?!\w))[A-ZА-ЯЁ]{_W}+", text[part[-1][1]:])):
                    continue
                if all(re.fullmatch(r"[\s\"«»“”„',.№#()-]{1,4}", text[a[1]:b[0]]) for a, b in zip(part, part[1:])):
                    hits.append(Named(part[0][0], part[-1][1], eid, text[part[0][0]:part[-1][1]], len(ws) > 1))
        out: list[Named] = []
        for h in sorted(hits, key=lambda h: (-(h.end - h.start), h.start)):
            same = [x for x in out if h.start < x.end and x.start < h.end]
            if not same:
                out.append(h)
            elif (x := same[0]).start == h.start and x.end == h.end and x.id != h.id:
                out[out.index(x)] = Named(x.start, x.end, None, x.text)         # the same words name two
        return sorted(out, key=lambda h: h.start)

    def companies_in(self, text: str) -> list[Named]:
        return self._phrases(text, self.companies, True)

    def places_in(self, text: str) -> list[Named]:
        """Places of the case's list: by a whole name ('на складе'), else by a word only that place has, after a
        word of place ('в офисе на Эркиндик')."""
        out = self._phrases(text, self.places, False)
        for m in _BARE_PLACE.finditer(text):                # 'at school', 'на заводе', 'bankda'
            w = next(g for g in m.groups() if g)
            at = m.start(m.lastindex)
            lid = self.bare.get(norm_name(w)) or next((lid for k, lid in self.bare.items() if k[:3] == norm_name(w)[:3] and self.forms.same((words(w) or [""])[0], k)), None)
            if lid and not any(at < h.end and h.start < at + len(w) for h in out):
                out.append(Named(at, at + len(w), lid, w))
        for h in self._phrases(text, self.cores, True):
            if re.search(_AT_A_PLACE, text[:h.start], re.I) and not any(h.start < x.end and x.start < h.end for x in out):
                out.append(Named(h.start, h.end, h.id, h.text, False))
        for m in _TOKEN.finditer(text):
            if not m.group(0)[0].isupper() or any(m.start() < h.end and h.start < m.end() for h in out):
                continue
            w = (words(m.group(0)) or [""])[0]
            lid = next((lid for k, lid in self.place_words.items() if k[:3] == norm_name(w)[:3] and self.forms.same(w, k)), None)
            if lid and re.search(_AT_A_PLACE, text[:m.start()], re.I) \
                    or lid and re.search(r"(?:da|dan|ga|dagi)$", m.group(0)):
                out.append(Named(m.start(), m.end(), lid, m.group(0), False))
        return sorted(out, key=lambda h: h.start)

    def way_of(self, text: str, p: Named) -> str | None:
        """How the text speaks of a place: 'at', 'to', 'from' or 'near' it. None: the place is what is spoken about ('the
        site was closed') or it describes something else."""
        before, after = text[:p.start], text[p.end:]
        if m := _WAY.search(before):
            word = re.sub(r"\s+", " ", m.group(1).lower())
            return "at" if word == "у" and re.match(r"(?:нотариус|юрист|адвокат|врач|доктор)", p.text, re.I) else _WAY_OF[word]       # 'у нотариуса' is at the notary's
        if self.forms.uzbek:
            if _BESIDE_UZ.match(after):
                return "near"
            ending = p.text if not (m := _INSIDE_UZ.match(after)) else m.group(1)
            return next((way for way, pat in _WAY_UZ if pat.search(ending)), None)
        return None

    def owned_by_other(self, text: str, p: Named, own: set[str]) -> bool:
        """'the head office of Temir Beton', 'the site of another company' are not the ones of the case's list. `own`: the speaker's employer."""
        known = [c for c in self.companies_in(text) if c.id and c.start >= p.end]
        if _ANOTHER.search(text[:p.start]):
            return True
        if (m := _SOMEBODY_ELSES.match(text[p.end:])) and not (known and known[0].start <= p.end + m.end() + 2):
            return True
        for c in self.companies_in(text):
            if c.id and c.id not in own and not any(w in {norm_name(x) for lid, ws in self.places if lid == p.id for x in ws} for w in map(norm_name, words(c.text))):
                if c.start >= p.end and re.fullmatch(r"\s+(?:(?:of|at)\s+(?:the\s+)?|(?:фирм|компани|организаци)\w+\s+)?(?:(?:ООО|ОАО|ЗАО|АО|ЧП|ИП)\s+)?[\"«“„]?", text[p.end:c.start]) \
                        or c.end <= p.start and re.fullmatch(rf"(?:{A}s?|ning)?[\"»”]?(?:\s+(?:{'|'.join(_ORG_ENDS)})\.?{A}?s?)?\s+", text[c.end:p.start], re.I):
                    return True
        return False

    # --- contracts, computers, files ---
    def contracts_in(self, text: str) -> set[str]:
        flat = f" {re.sub(r'[^\w]+', ' ', norm_name(text))} "
        return {eid for number, eid in self.contracts.items() if f" {number} " in flat}

    def contract_with(self, orgs: set[str]) -> str | None:
        """'the Kestrel contract': the one contract of the case this company is a party to."""
        found = {c for c, who in self.parties.items() if who & orgs}
        return next(iter(found)) if len(found) == 1 else None

    def devices_in(self, text: str) -> list[str]:
        low = text.lower()
        return [eid for n, eid in self.devices.items() if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", low)]


__all__ = ["CaseNames", "Clock", "Day", "Named", "OFFICE_HOURS", "Said", "WINDOWS", "clocks", "days", "part_of_day", "sentences", "stretch", "working_hour"]
