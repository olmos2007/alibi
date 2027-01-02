# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Text of scanned pages, by Tesseract on this computer, and the words its reading is not sure of (decision D52).

What a recogniser writes is a reading of the page, not the page: '3' for '8' changes an amount and leaves no trace in the
text. So each page is read twice, as it is and enlarged, and a word is *doubtful* if the two readings differ or the recogniser itself
is unsure. A fact that stands on a doubtful word is held for a person (`doubt_about`), who compares it with the page.

Tesseract is a separate program and optional. Without it a scan is refused with a clear message.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

LANGUAGES = ("eng", "rus")               # those installed of these are used; ALIBI_SCAN_LANGUAGES='eng+uzb_cyrl' names others.
#                                          'uzb' is left out: it writes Latin Uzbek with Cyrillic letters, and 'eng' reads it
#                                          well but for the letter q, for which 'uzb' is asked (`_with_q`)
SURE = 60                                # a word below this confidence (0 to 100) is doubtful; measured, see D52
SECONDS = 120                            # for one reading of one page
MAX_PIXELS = 60_000_000                  # one page: A4 at 600 dpi has 35 million
SMALL, TOO_SMALL = 18, 11                # height of the letters on the scan, in points: below the first a page is read four times, below the
#                                          second no number on it is trusted: '60,000' comes out as '60,600', and surely so
GAP = "[?]"                              # stands in the text where something is printed and no reading found a word
SLOTS = max(1, min(4, os.cpu_count() or 1))                        # recognisers at work at one time
WIDTH = 2480                             # A4 at 300 dpi: what the recogniser was trained on


_AT_WORK = threading.BoundedSemaphore(SLOTS)


class NoRecogniser(RuntimeError):
    pass


@dataclass(frozen=True)
class Word:
    text: str
    left: int
    top: int
    right: int
    bottom: int
    sure: float
    line: tuple[int, int, int]


@dataclass
class Page:
    text: str
    doubts: dict[int, list[str]] = field(default_factory=dict)          # line of the page -> its doubtful words
    marks: list[int] = field(default_factory=list)                      # lines next to a stamp, a signature or a picture
    coarse: bool = False                                                # too small or too faint: no number on it is trusted


# ------------------------------------------------------------------ the recogniser
@lru_cache(maxsize=4)
def _engine(named: str | None) -> tuple[str, str, tuple[str, ...]] | None:
    usual = [named] if named else ["tesseract", *(str(Path(os.environ[v]) / "Tesseract-OCR" / "tesseract.exe") for v in ("ProgramFiles", "LOCALAPPDATA") if os.environ.get(v))]
    path = next((p for p in map(shutil.which, usual) if p), None)
    if not path:
        return None
    try:
        version = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=20, check=True)
        langs = subprocess.run([path, "--list-langs"], capture_output=True, text=True, timeout=20, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    number = re.search(r"\d+\.\d+(?:\.\d+)?", version.stdout + version.stderr)
    return path, number.group(0) if number else "?", tuple(langs.stdout.split()[1:])


def engine() -> tuple[str, str, str] | None:
    """(program, version, languages) or None if there is no recogniser, or ALIBI_SCANS=off."""
    if os.environ.get("ALIBI_SCANS", "").lower() in ("off", "0", "no"):
        return None
    found = _engine(os.environ.get("ALIBI_TESSERACT"))
    if not found:
        return None
    path, version, installed = found
    wanted = tuple(x for x in (os.environ.get("ALIBI_SCAN_LANGUAGES") or "+".join(LANGUAGES)).split("+") if re.fullmatch(r"[A-Za-z_]{3,20}", x))
    langs = [x for x in wanted if x in installed]
    return (path, version, "+".join(langs)) if langs else None


def name() -> str:
    found = engine()
    return f"scan, read by tesseract {found[1]} ({found[2]})" if found else "scan, not read"


def _words(image, program: str, langs: str, scale: float) -> list[Word]:
    """One reading of one page. `scale`: how much larger the picture is than the page the places are given for."""
    data = io.BytesIO()
    image.save(data, "PPM")
    try:
        with _AT_WORK:
            run = subprocess.run([program, "stdin", "stdout", "-l", langs, "--psm", "4", "--dpi", str(round(300 * scale)), "tsv"], input=data.getvalue(),
                                 capture_output=True, timeout=SECONDS, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    except subprocess.TimeoutExpired as e:
        raise NoRecogniser(f"the recogniser needed more than {SECONDS} s for one page") from e
    if run.returncode:
        raise NoRecogniser("the recogniser failed: " + run.stderr.decode(errors="replace").strip()[-200:])
    out = []
    for row in run.stdout.decode("utf-8", errors="replace").splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) == 12 and cells[0] == "5" and cells[11].strip():
            x, y, w, h = (int(c) / scale for c in cells[6:10])
            out.append(Word(one_alphabet(cells[11].strip()), round(x), round(y), round(x + w), round(y + h), float(cells[10]), tuple(map(int, cells[2:5]))))
    return out


_LOOKS = str.maketrans("АВЕЅЗКМНОРСТУХІЈаеорсухіјѕ", "ABES3KMHOPCTYXIJaeopcyxijs")
_LOOKED = {ord(b): a for a, b in zip("АВЕКМНОРСТУХаеорсух", "ABEKMHOPCTYXaeopcyx")}


def one_alphabet(word: str) -> str:
    """With several languages a recogniser writes 'Кarimova' with a Cyrillic К. Letters that look the same are written in the
    alphabet of the other letters of the word; a word with others of both alphabets stays as it is."""
    latin, cyrillic = re.findall(r"[A-Za-z]", word), re.findall(r"[А-Яа-яЁёЎўҚқҒғҲҳЅІЈіјѕ]", word)
    if not latin or not cyrillic:
        return word
    if all(ord(c) in _LOOKS for c in cyrillic) and not all(ord(c) in _LOOKED for c in latin):
        return word.translate(_LOOKS)
    if all(ord(c) in _LOOKED for c in latin) and not all(ord(c) in _LOOKS for c in cyrillic):
        return word.translate(_LOOKED)
    return word


def _letters(text: str) -> tuple[int, int]:
    """Latin and Cyrillic letters that have no double in the other alphabet."""
    return sum(c.isascii() and c.isalpha() and ord(c) not in _LOOKED for c in text), sum("\u0400" <= c <= "\u04ff" and ord(c) not in _LOOKS for c in text)


def _languages_of(words: list[Word], langs: str) -> str:
    """A page in one alphabet is read with the languages of that alphabet only: with both 'SAIDOV T.' may come out in Cyrillic."""
    latin, cyrillic = _letters(" ".join(w.text for w in words))
    have = langs.split("+")
    wanted = [x for x in have if (x in _CYRILLIC) == (cyrillic > latin)]
    return "+".join(wanted) if wanted and latin + cyrillic >= 40 and min(latin, cyrillic) < 0.02 * (latin + cyrillic) else langs


_CYRILLIC = ("rus", "uzb_cyrl", "kaz", "kir", "tgk", "ukr", "bel", "bul", "srp", "mkd", "mon")


_LEGAL = re.compile(r"([(«]?)[0OО]([cсСC]?)[0OО]{2}")             # '0с00 «Тулпар»': ОсОО


def _told_by_others(line: list[str]) -> list[str]:
    """Words made only of letters both alphabets have ('T.', 'AKT') in the alphabet of the rest of the line; '0:' and '0. Karimov'
    at their place are the letter O: an answer, an initial."""
    latin, cyrillic = _letters(" ".join(line))
    to = _LOOKS if latin and not cyrillic else _LOOKED if cyrillic and not latin else None
    out = [w.translate(to) if to and not re.search(r"\d", w) and _letters(w) == (0, 0) else w for w in line]
    letter = "О" if cyrillic > latin else "O"
    for i, w in enumerate(out):
        if (m := _LEGAL.fullmatch(w)) and i + 1 < len(out) and re.match(r"[«\"“”„]", out[i + 1]):
            out[i] = m.group(1) + ("ОсОО" if m.group(2) else "ООО")
        if w == "0:" and i == 0 or w == "0." and i + 1 < len(out) and re.match(r"[^\W\d_][^\W\d_]{2,}", out[i + 1]) and out[i + 1][0].isupper():
            out[i] = letter + w[1]
    return out


# ------------------------------------------------------------------ the picture
def straight(image):
    """The page in grey, turned level: a tilt of one degree moves the end of a line onto the next one."""
    import numpy as np
    from PIL import Image
    grey = image.convert("L")
    small = grey.copy()
    small.thumbnail((900, 900))
    ink = 255 - np.asarray(small, dtype=np.float32)
    ink = Image.fromarray(np.where(ink > ink.mean() + ink.std(), 255, 0).astype("uint8"))

    def rows(angle: float) -> float:
        sums = np.asarray(ink.rotate(angle, resample=Image.NEAREST), dtype=np.float32).sum(axis=1)
        return float(((sums[1:] - sums[:-1]) ** 2).sum())
    best = max((a / 2 for a in range(-10, 11)), key=rows)
    best = max((best + a / 10 for a in range(-4, 5)), key=rows)
    return grey.rotate(best, resample=Image.BICUBIC, fillcolor=int(np.median(np.asarray(grey)))) if abs(best) >= 0.1 else grey


def evenly_lit(grey):
    """The page without a shadow: each point compared with the paper around it. A page of one brightness is left as it is."""
    import numpy as np
    from PIL import Image, ImageFilter
    small = grey.resize((max(grey.width // 16, 8), max(grey.height // 16, 8)), Image.BOX).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(3))
    paper = np.asarray(small, dtype=np.float32)
    low, high = np.percentile(paper, (2, 98))
    if high - low < 30 or low < 40:                             # even, or a dark picture that is no paper at all
        return grey
    around = np.asarray(small.resize(grey.size, Image.BILINEAR), dtype=np.float32)
    return Image.fromarray(np.clip(np.asarray(grey, dtype=np.float32) / np.maximum(around, 1) * 250, 0, 255).astype("uint8"))


def _good(words: list[Word]) -> tuple[float, float]:
    """(letters in words that were read surely, their part of all letters)"""
    good = sum(len(w.text) for w in words if w.sure >= SURE and len(_bare(w.text)) > 2)
    return good, good / max(sum(len(w.text) for w in words), 1)


def _small(page):
    from PIL import Image
    return page.resize((round(page.width / 2), round(page.height / 2)), Image.BOX)


def _stretches(flags, join: float) -> list[tuple[int, int]]:
    """(start, end) of the stretches of True; those closer than `join` are one."""
    import numpy as np
    at = np.flatnonzero(flags)
    if not len(at):
        return []
    cut = np.flatnonzero(np.diff(at) > join)
    return [(int(at[a]), int(at[b]) + 1) for a, b in zip([0, *(cut + 1)], [*cut, len(at) - 1])]


def _ruled(dark, length: int):
    """The points of `dark` that belong to a horizontal line of at least `length` points: the rules of a table."""
    import numpy as np
    if dark.shape[1] <= length:
        return np.zeros_like(dark)
    total = np.cumsum(np.pad(dark, ((0, 0), (1, 0))), axis=1, dtype=np.int32)
    starts = total[:, length:] - total[:, :-length] >= 0.9 * length
    marks = np.zeros((dark.shape[0], dark.shape[1] + 1), dtype=np.int32)
    marks[:, :starts.shape[1]] += starts
    marks[:, length:length + starts.shape[1]] -= starts
    return np.cumsum(marks, axis=1)[:, :-1] > 0


def unread_ink(page, words: list[Word]) -> tuple[list[Word], list[int]]:
    """What is printed on the page and covered by no word: (a GAP of the height of a line for each such place, the heights on the page of larger
    marks: a stamp, a signature, a picture). A recogniser leaves out a word without saying so, and another reading often leaves out the same."""
    import numpy as np
    grey = np.asarray(page.convert("L"))
    dark = grey < min(float(np.median(grey)) - 60, 160)
    tall = _median([w.bottom - w.top for w in words if len(_bare(w.text)) > 2], 40)
    wide = int(4 * tall)
    rules = _ruled(dark, wide) | _ruled(dark.T, wide).T
    dark = dark & ~(rules | np.roll(rules, 1, 0) | np.roll(rules, -1, 0) | np.roll(rules, 1, 1) | np.roll(rules, -1, 1))
    pad, edge = int(tall * 0.25), int(tall * 0.8)
    for w in words:
        dark[max(w.top - pad, 0):w.bottom + pad, max(w.left - pad, 0):w.right + pad] = False
    dark[:edge] = dark[-edge:] = False
    dark[:, :edge] = dark[:, -edge:] = False
    gaps, marks = [], []
    for top, bottom in _stretches(dark.sum(1) >= 3, 0.15 * tall):
        if bottom - top < 0.4 * tall:
            continue
        for left, right in _stretches(dark[top:bottom].sum(0) >= 2, 0.8 * tall):
            rows = dark[top:bottom, left:right].sum(1)
            at = np.flatnonzero(rows >= 2)
            if not len(at) or right - left < 1.2 * tall:
                continue
            low, high = top + int(at[0]), top + int(at[-1]) + 1
            filled = int((rows > 0.25 * rows.max()).sum())                     # a dashed rule has its ink in two or three rows of points
            if high - low < 0.45 * tall or filled < 0.35 * tall or dark[low:high, left:right].mean() < 0.04:
                continue
            if high - low > 2.5 * tall:
                marks.append((low + high) // 2)
            else:
                gaps.append(Word(GAP, left, low, right, high, 0.0, (-1, 0, len(gaps))))
    return gaps, marks


def _only_there(words: list[Word], again: list[Word]) -> list[Word]:
    """Words of another reading at places where this one has none."""
    out: list[Word] = []
    for w in sorted(again, key=lambda w: -w.sure):
        if w.sure >= SURE and _bare(w.text) and not any(
                min(w.bottom, v.bottom) - max(w.top, v.top) > 0.3 * (w.bottom - w.top) and min(w.right, v.right) - max(w.left, v.left) > 0.3 * (w.right - w.left) for v in (*words, *out)):
            out.append(replace(w, line=(-2, 0, len(out))))
    return out


# ------------------------------------------------------------------ words into lines
def _rows(words: list[Word]) -> list[list[Word]]:
    """The words of each printed line from left to right; the recogniser cuts a table into columns, this joins them again."""
    parts: dict[tuple, list[Word]] = {}
    for w in words:
        parts.setdefault(w.line, []).append(w)
    rows: list[list[Word]] = []
    for part in sorted(parts.values(), key=lambda p: _middle(p)):
        low, high = min(w.top for w in part), max(w.bottom for w in part)
        for row in rows[-6:]:
            apart = all(w.right <= v.left or v.right <= w.left for w in part for v in row)
            if apart and abs(_middle(part) - _middle(row)) < 0.45 * min(high - low, max(w.bottom for w in row) - min(w.top for w in row)):
                row += part
                break
        else:
            rows.append(list(part))
    for row in rows:
        row.sort(key=lambda w: w.left)
    return sorted(rows, key=_middle)


def _middle(words: list[Word]) -> float:
    ys = sorted((w.top + w.bottom) / 2 for w in words)
    return ys[len(ys) // 2]


def _median(xs: list[float], other: float) -> float:
    return sorted(xs)[(len(xs) - 1) // 2] if xs else other


def page_text(words: list[Word], doubtful: set[Word], marks: list[int] = ()) -> Page:
    """The lines of a page with the distances between columns kept as spaces, and the doubtful words of each line."""
    rows = _rows(words)
    char = _median([(w.right - w.left) / len(w.text) for w in words if len(w.text) > 3], 20) or 20
    first = min((w.left for w in words), default=0)
    tall = _median([w.bottom - w.top for w in words if len(_bare(w.text)) > 2], 20)
    apart = sorted(d for a, b in zip(rows, rows[1:]) if (d := _middle(b) - _middle(a)) > 1.2 * tall)          # closer ones are specks, not lines
    step = apart[(len(apart) - 1) // 5] if apart else 50              # not the median: a page of short paragraphs has more empty lines than others
    lines, doubts, heights = [], {}, {}
    for i, row in enumerate(rows):
        if i and _middle(row) - _middle(rows[i - 1]) > 1.6 * step:
            lines.append("")
        text, end = "", first
        for w, said in zip(row, _told_by_others([w.text for w in row])):
            gap = (w.left - end) / char
            text += " " * max(2, round((w.left - first) / char) - len(text)) if gap > 1.9 or not text and gap > 0.9 else " " if text else ""
            text, end = text + said, w.right
        lines.append(text.rstrip())
        heights[len(lines)] = _middle(row)
        if unsure := [said for w, said in zip(row, _told_by_others([w.text for w in row])) if w in doubtful and not (_LEGAL.fullmatch(w.text) and said != w.text)]:
            doubts[len(lines)] = _whole_numbers(unsure, lines[-1])
    return Page("\n".join(lines), doubts, sorted({min(heights, key=lambda n: abs(heights[n] - m)) for m in marks}) if heights else [])


_GROUPED = re.compile(r"(?<![\w.,])\d{1,3}(?: \d{3})+(?:[.,]\d{1,2})?(?![\w])")


def _whole_numbers(unsure: list[str], line: str) -> list[str]:
    """'15 000' is one number for a reader and two words for the recogniser: a doubt about a part is a doubt about the number."""
    for number in _GROUPED.findall(line):
        parts = number.split()
        if any(w in parts for w in unsure):
            unsure = [w for w in unsure if w not in parts] + [number]
    return unsure


def _differ(words: list[Word], again: list[Word]) -> set[Word]:
    """Words the second reading does not give at the same place."""
    out = set()
    for w in words:
        there = sorted((v for v in again if min(w.bottom, v.bottom) - max(w.top, v.top) > 0.5 * (w.bottom - w.top) and min(w.right, v.right) - max(w.left, v.left) > 0), key=lambda v: v.left)
        if _bare(w.text) and _bare(w.text) not in _bare("".join(v.text for v in there)):
            out.add(w)
    return out


def _bare(text: str) -> str:
    return re.sub(r"[^\w]", "", text).casefold()


def read_page(image, program: str, langs: str) -> Page:
    """`image`: a PIL picture of one page."""
    from PIL import Image, ImageFilter
    if image.width * image.height > MAX_PIXELS:
        raise NoRecogniser(f"a page of {image.width} x {image.height} points is over the limit of {MAX_PIXELS // 10**6} million")
    page = evenly_lit(straight(image))
    scale = min(WIDTH / min(page.size), 3.0) if min(page.size) < WIDTH * 0.9 else 1.0
    if scale > 1:
        page = page.resize((round(page.width * scale), round(page.height * scale)), Image.LANCZOS)
    first = _words(_small(page), program, langs, 0.5)
    if _good(first)[1] < 0.5:                               # a page laid on its side or upside down
        turned = {k: _words(_small(page.rotate(k, expand=True)), program, langs, 0.5) for k in (90, 180, 270)}
        best = max(turned, key=lambda k: _good(turned[k]))
        if _good(turned[best])[0] > 1.5 * _good(first)[0] + 10:
            page, first = page.rotate(best, expand=True), turned[best]
    langs = _languages_of(first, langs)
    words = _words(page, program, langs, 1.0)
    larger = page.resize((round(page.width * 1.3), round(page.height * 1.3)), Image.BICUBIC)
    own = {k: "+".join(x for x in langs.split("+") if (x in _CYRILLIC) == k) for k in (False, True)}
    if all(own.values()):                                   # two alphabets on one page: each is read alone
        alone = {k: _words(larger, program, v, 1.3) for k, v in own.items()}
        doubtful = {w for w in words if w in _differ([w], alone[_is_cyrillic(w.text)]) or _surer(w, alone[not _is_cyrillic(w.text)])}
        again = [*alone[False], *alone[True]]
    else:
        again = _words(larger, program, langs, 1.3)
        doubtful = _differ(words, again)
    numbers = [w for w in words if len(_digits(w.text)) >= 2]
    tall = _median([w.bottom - w.top for w in words if len(_bare(w.text)) > 2], SMALL * scale) / scale
    if tall < SMALL:
        for picture, size in ((page.filter(ImageFilter.GaussianBlur(2)), 1.0), (page.resize((round(page.width * 0.75), round(page.height * 0.75)), Image.BICUBIC), 0.75)):
            other = _words(picture, program, langs, size)
            doubtful |= {w for w in _differ(words, other) if any(c.isdigit() for c in w.text)}
    more = _only_there(words, again)
    gaps, marks = unread_ink(page, words + more) if words else ([], [])
    words, doubtful = words + more + gaps, doubtful | {*more, *gaps}
    doubtful |= {w for w in words if _bare(w.text) and (w.sure < SURE or _ZERO_OR_O.search(w.text) or _impossible(w.text))} | _years_off(words)
    coarse = bool(numbers) and (tall < TOO_SMALL or len(numbers) >= 8 and sum(w in doubtful for w in numbers) > 0.4 * len(numbers))
    if coarse:
        doubtful |= {w for w in words if any(c.isdigit() for c in w.text)}
    if "uzb" in (_engine(os.environ.get("ALIBI_TESSERACT")) or ("", "", ()))[2] and len(_UZBEK.findall(" ".join(w.text for w in words))) >= 3:
        new = _with_q(words, _words(page, program, "uzb", 1.0))
        words, doubtful = [new.get(w, w) for w in words], {new.get(w, w) for w in doubtful}
    return replace(page_text(words, doubtful, marks), coarse=coarse)


_NOT = ("not", "no", "never", "не", "нет", "ни", "emas", "yo'q", "hech")


def _nearly_not(word: str) -> bool:
    """May this be a misread 'not'? A lost 'not' turns a statement round."""
    w = word.strip(".,;:()«»\"“”").casefold()
    return w in _NOT or len(w) > 2 and any(len(x) == len(w) and sum(a != b for a, b in zip(w, x)) == 1 for x in _NOT)


_DATED = re.compile(r"(?<!\d)(\d\d)([./])(\d\d)\2(\d{4}|\d\d)(?!\d)")
_HOUR = re.compile(r"(?<![\d:.,])(\d\d):(\d\d)(?::(\d\d))?(?![\d:])")


def _impossible(word: str) -> bool:
    """'62/11/2025', '68:14': no day and no hour is written so, whatever the readings agree on."""
    return any(not (1 <= int(m[1]) <= 31 and 1 <= int(m[3]) <= 31 and min(int(m[1]), int(m[3])) <= 12 and (len(m[4]) == 2 or 1900 <= int(m[4]) < 2100)) for m in _DATED.finditer(word)) \
        or any(int(m[1]) > 24 or int(m[2]) > 59 or int(m[3] or 0) > 60 for m in _HOUR.finditer(word))


def _years_off(words: list[Word]) -> set[Word]:
    """'16 March 2626': the number after the name of a month."""
    from .source_values import _MONTH_RE
    return {b for a, b in zip(words, words[1:]) if re.fullmatch(r"\d{4}\W*", b.text) and not 1900 <= int(b.text[:4]) < 2100 and re.fullmatch(_MONTH_RE, a.text.strip(".,"), re.I)}


_ZERO_OR_O = re.compile(r"(?i)\d[oо]|(?<!\w)[oо]\d|0[a-zа-я]0|(?<!\w)[lio|]{1,2}(?:st|nd|rd|th)(?!\w)|\dl|(?<!\w)l\d|\d;\d")           # 'O2APR2026', '0с00', 'the llth', '05;00'
_UZBEK = re.compile(r"(?i)(?<!\w)(?:\w*[og]['’‘ʻ`´]\w+|\w+(?:ning|lari|dagi|ganman|imiz)|uchun|bilan|kuni|soat|yil|yo['’‘ʻ`´][qg])(?!\w)")


def _with_q(words: list[Word], uzbek: list[Word]) -> dict[Word, Word]:
    """'Samargand' -> 'Samarqand': the English model hardly knows a q without u. Only that letter is taken from the Uzbek one."""
    out = {}
    for w in words:
        if "g" in w.text:
            for v in uzbek:
                if min(w.bottom, v.bottom) - max(w.top, v.top) > 0.5 * (w.bottom - w.top) and min(w.right, v.right) - max(w.left, v.left) > 0.6 * (w.right - w.left) \
                        and len(v.text) == len(w.text) and v.text != w.text and all(a == b or (a, b) == ("g", "q") for a, b in zip(w.text, v.text)):
                    out[w] = replace(w, text=v.text)
    return out


def _is_cyrillic(text: str) -> bool:
    return bool(re.search(r"[\u0400-\u04ff]", text))


def _surer(w: Word, other: list[Word]) -> bool:
    """Does the other alphabet read another word at this place, and is it surer of it?"""
    there = [v for v in other if min(w.bottom, v.bottom) - max(w.top, v.top) > 0.5 * (w.bottom - w.top) and min(w.right, v.right) - max(w.left, v.left) > 0.6 * (w.right - w.left)]
    return any(v.sure > max(w.sure, 80) and _bare(v.text) != _bare(w.text) and sum(_letters(v.text)) > 1 for v in there)


# ------------------------------------------------------------------ facts that stand on a doubtful word
def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _forms(value) -> set[str]:
    """The digits of a day, an hour or a number as a paper may print them."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return {str(int(value)), f"{value:.2f}".replace(".", "")}
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)(?:T(\d\d):(\d\d)(?::(\d\d))?)?", str(value or ""))
    if not m:
        return set()
    y, mo, d, h, mi, sec = m.groups()
    return {y + mo + d, d + mo + y, mo + d + y, d + mo + y[2:], d + mo, d + y, str(int(d)) + y, *([h + mi, str(int(h)) + mi, h + mi + (sec or "00")] if h else [])}


def _gave(word: str, values: set[str], same_line: bool) -> bool:
    """May this word of the paper be where one of the numbers was read? On the fact's own line two digits are enough ('11th');
    elsewhere a whole day, hour, sum or account. A year alone is on every line."""
    n = _digits(word)
    if len(n) < (2 if same_line else 3) or re.fullmatch(r"(?:19|20)\d\d", n) and not same_line:
        return False
    return any(v in n or n in v if same_line or len(n) > 5 else n == v or len(v) > 8 and n in v for v in values if len(v) >= (2 if same_line else 3))


def doubted_value(value, doubts: dict[int, list[str]] | None) -> str | None:
    """Why a date or a number of a scan is not taken: a doubtful word of the paper shows it."""
    return next((f"is read from a scan, and the recognition is not sure of '{w}' (line {n})" for n, ws in (doubts or {}).items() for w in ws if _gave(w, _forms(value), False)), None)


def doubt_about(item: dict, doubts: dict[int, list[str]], spans: int = 1, block: range = range(0), names: str = "", here: str = "") -> str | None:
    """Why a fact read from a scan is held: a doubtful word of the paper gave it its day, hour, sum or account, or stands in one
    of its `names`, on its own lines (`here`: their text) or, if the name is not there, in the `block` of lines around it. `spans`: the
    lines of its quote. A doubtful word that has nothing to do with the fact (the address of a computer on the line of a login)
    does not hold it."""
    if not doubts or not item.get("line"):
        return None
    own = range(item["line"], item["line"] + max(spans, 1))
    values = {f for v in (item.get("at"), item.get("end_at"), item.get("amount"), *(item.get("props") or {}).values()) for f in _forms(v)}
    values |= {_digits(str(item.get(k) or "")) for k in ("from_account", "to_account", "contract", "from", "to")}
    parts, beside = {_bare(x) for x in names.split()} - {""}, {_bare(x) for x in here.split()}

    def named(w: str) -> bool:
        b = _bare(w)
        return b in parts or len(b) > 3 and any(len(x) > 3 and (b in x or x in b) for x in parts)
    if n := next((n for n in own if GAP in doubts.get(n, ())), None):
        return f"read from a scan, and something printed on line {n} was not read ({GAP}): compare it with the page"
    found = [(n, w) for n, ws in sorted(doubts.items(), key=lambda x: (x[0] not in own, x[0])) for w in ws
             if _gave(w, values, n in own) or n in own and _nearly_not(w) or (n in own or n in block and _bare(w) not in beside) and named(w)]
    if not found:
        return None
    return "read from a scan, and the recognition is not sure of " + ", ".join(f"'{w}' (line {n})" for n, w in found[:3]) + ": compare it with the page"


def read_pages(images: list) -> list[Page]:
    found = engine()
    if not found:
        raise NoRecogniser("no recogniser")
    with ThreadPoolExecutor(max(1, min(4, os.cpu_count() or 1, len(images) or 1))) as pool:
        return list(pool.map(lambda im: read_page(im, found[0], found[2]), images))
