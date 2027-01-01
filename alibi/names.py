# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""One name in several spellings (D41): alphabets, accents, romanisations, legal forms.

Two levels, because a wrong merge blames one person for another's acts:

    merged     the letters are the same name: 'Жасур Ёқубов' = 'Jasur Yoqubov', 'Дмитрий' = 'Dmitry',
               'Müller' = 'Mueller', 'L.L.C.' = 'LLC'. One of the two spellings shows the original
               letter, and every letter of the other is a usual way to write it.
    proposed   the spellings are close and the documents do not settle it: 'Dmitry' ~ 'Dmitriy' (both
               Latin), 'Кадырова' ~ 'Қодирова', 'R. Aliev' ~ 'Rustam Aliev', a firm with and without its
               legal form. Nothing is merged; `alibi check` lists the pairs for a person to decide.

No name lists and no model: letters only. Rules that need a full name ask for a given name and a surname."""
from __future__ import annotations

import functools
import re
import unicodedata

# Russian / Uzbek Cyrillic -> Latin, so 'Алиев' and 'Aliev' compare equal. Simple, not a standard.
_CYR = dict(zip("абвгдезийклмнопрстуфыэўқғҳ", "abvgdeziyklmnoprstufyeoqgh")) | {
    "ё": "yo", "ж": "zh", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ю": "yu", "я": "ya",
    "ъ": "", "ь": ""}
# Latin letters that are not a base letter with an accent, so Unicode does not take them apart
_LATIN = {"ł": "l", "đ": "d", "ð": "d", "ø": "o", "ı": "i", "ħ": "h", "æ": "ae", "œ": "oe", "þ": "th"}
_APOSTROPHES = "[ʻʼ‘’'`ʹ′]"

# How an original letter is usually written in Latin, besides the form above. Compared with norm_name()
# output, where x is already kh and q is already k; so 'кс' written x arrives as kh.
_WRITTEN = {
    "в": "v|w", "г": "g|gh", "е": "e|ye|ie", "ё": "yo|e|ye|io", "ж": "zh|j", "и": "i|y", "й": "y|i", "у": "u|ou",
    "ф": "f|ph", "х": "kh|h", "ц": "ts|tz|c", "щ": "shch|sch", "ы": "y|i", "ю": "yu|iu|u", "я": "ya|ia",
    "ў": "o|u", "ғ": "g|gh", "ҳ": "h|kh",
    "ü": "u|ue", "ö": "o|oe", "ä": "a|ae", "å": "a|aa", "ø": "o|oe", "æ": "ae|a", "ß": "ss|s", "ñ": "n|ny"}
_GROUPS = {"кс": "ks|kh", "дж": "dzh|dj|j", "ий": "y|iy|ii|i|yi", "ый": "y|iy|yy|i|yi", "ия": "iya|iia|ia", "ья": "ya|ia|iya",
           "ье": "ye|ie|e|iye", "ьё": "yo|ye|e|io"}
# digraphs that stand for one letter, so 'Sh. Hakimov' is an initial and a surname
_INITIALS = {"sh", "ch", "zh", "kh", "ts", "yu", "ya", "yo", "ye"}
# honorifics and job titles are not part of a name: 'Dilnoza opa', 'CFO' must not block a merge
_NOT_NAME = {"opa", "aka", "xonim", "khonim", "hon", "mr", "mrs", "ms", "dr", "cfo", "ceo", "cto", "coo", "cio",
             "director", "head", "manager", "chief", "officer", "accountant", "deputy"}
# legal forms: spelling after norm_name -> one form. Different forms stay different companies.
_FORMS = {"llc": "llc", "ooo": "ooo", "mchj": "mchj", "mchzh": "mchj", "ltd": "ltd", "limited": "ltd", "inc": "inc",
          "incorporated": "inc", "corp": "corp", "corporation": "corp", "plc": "plc", "llp": "llp", "lp": "lp",
          "gmbh": "gmbh", "ag": "ag", "sa": "sa", "sarl": "sarl", "srl": "srl", "spa": "spa", "bv": "bv", "nv": "nv",
          "oy": "oy", "ab": "ab", "as": "as", "jsc": "jsc", "ojsc": "ojsc", "cjsc": "cjsc", "pjsc": "pjsc", "ao": "ao", "oao": "oao",
          "zao": "zao", "pao": "pao", "aj": "aj", "azh": "aj", "fze": "fze", "fzco": "fzco", "dmcc": "dmcc",
          "osoo": "osoo", "too": "too", "ip": "ip"}
_CYRILLIC = re.compile(r"[\u0400-\u04ff]")


def norm_name(s: str) -> str:
    """Comparable form of a name in any script: case-folded, Cyrillic transliterated, accents and
    punctuation removed. ASCII names give the same result as before."""
    s = unicodedata.normalize("NFKC", str(s)).casefold()
    s = "".join(_CYR.get(ch, _LATIN.get(ch, ch)) for ch in s)
    # Uzbek Latin writes x / q where Russian-style romanisation writes kh / k:
    # 'Xo'jayev' ~ 'Khodjaev'-style spellings, 'Qodirov' ~ 'Kodirov' ~ 'Қодиров'
    s = s.replace("x", "kh").replace("q", "k")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = re.sub(_APOSTROPHES, "", s)    # Uzbek Latin o‘ / g‘ and apostrophes inside a name
    s = s.replace(".", " ").replace("_", " ")
    s = re.sub(r"[^\w\s]|_", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def name_tokens(s: str) -> list[str]:
    return [t for t in norm_name(s).split() if t not in _NOT_NAME]


def words_and_dots(text: str) -> list[tuple[str, bool]]:
    """The words of a text as written (case-folded, accents and alphabet kept), without titles; True for one
    with a dot after it, as an initial has."""
    s = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", str(text)).lower())
    s = re.sub(_APOSTROPHES, "", "".join(c for c in s if not unicodedata.combining(c)))
    return [(m.group(0), s[m.end():m.end() + 1] == ".") for m in re.finditer(r"[^\W_]+", s)
            if norm_name(m.group(0)) and norm_name(m.group(0)) not in _NOT_NAME]


def words(name: str) -> list[str]:
    return [w for w, _ in words_and_dots(name)]


@functools.lru_cache(maxsize=20_000)
def _pattern(word: str) -> re.Pattern | None:
    """The usual Latin spellings of a word that has letters outside ASCII, or None for an ASCII word."""
    if word.isascii():
        return None
    out, i = [], 0
    while i < len(word):
        two = word[i:i + 2]
        if two in _GROUPS:
            out.append(f"(?:{_GROUPS[two]})")
            i += 2
            continue
        ch = word[i]
        out.append(f"(?:{_WRITTEN[ch]})" if ch in _WRITTEN else re.escape(norm_name(ch)))
        i += 1
    return re.compile("".join(out))


@functools.lru_cache(maxsize=50_000)
def same_word(a: str, b: str) -> bool:
    """Are two words (as words() gives them) one word in two spellings? Two Cyrillic words may differ
    only in ё/е; two plain Latin words must be equal, because neither shows the original letters."""
    na, nb = norm_name(a), norm_name(b)
    if na == nb:
        return True
    if _CYRILLIC.search(a) and _CYRILLIC.search(b):
        return a.replace("ё", "е") == b.replace("ё", "е")
    return any(p is not None and p.fullmatch(n) is not None for p, n in ((_pattern(a), nb), (_pattern(b), na)))


def _initial(w: str) -> bool:
    return len(w) == 1 or w in _INITIALS


def _initial_of(short: str, word: str) -> bool:
    """'Ж.' or 'J.' for 'Жасур', 'Sh.' for 'Shohruh'."""
    p, n, ini = _pattern(short), norm_name(word), norm_name(short)
    if not word.isascii() and word[0] in _WRITTEN:
        return norm_name(short) == norm_name(word[0]) or ini in _WRITTEN[word[0]].split("|")
    return n.startswith(ini) or (p is not None and p.match(n) is not None)


def names_compatible(a: str, b: str) -> bool:
    """Could two spellings name the same person? 'R. Aliev' ~ 'Rustam Aliev', 'Aliev' ~ 'Rustam Aliev',
    but 'Anvar Aliev' !~ 'Rustam Aliev'. Word order is ignored ('Aliev Rustam'); honorifics and job
    titles are ignored ('Dilnoza opa' ~ 'Dilnoza Karimova'); a bare title says nothing either way."""
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return True
    short, long_ = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    return all(any(same_word(t, x) or (_initial(t) and _initial_of(t, x)) or (_initial(x) and _initial_of(x, t))
                   for x in long_) for t in short)


def full_words(name: str) -> list[str]:
    return [w for w in words(name) if len(norm_name(w)) >= 3]


def same_full_name(a: str, b: str) -> bool:
    """The same given name and surname, in any order, with or without a patronymic on one side:
    'Yusupova Malika Rustamovna' = 'Malika Yusupova'. Initials and a surname alone are not enough."""
    small, large = sorted((words(a), words(b)), key=len)
    if len(full_words(a)) < 2 or len(full_words(b)) < 2 or len([w for w in small if len(norm_name(w)) >= 3]) < 2:
        return False
    left = list(large)
    for w in small:
        hit = next((x for x in left if same_word(w, x)), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


def skeleton(word: str) -> str:
    """Consonants only, one letter per sound: equal for every pair same_word() accepts, so it can index them."""
    s = norm_name(word)
    for old, new in (("shch", "s"), ("sch", "s"), ("sh", "s"), ("ch", "c"), ("tz", "c"), ("ts", "c"), ("dzh", "j"), ("dj", "j"),
                     ("zh", "j"), ("ks", "h"), ("kh", "h"), ("gh", "g"), ("ph", "f"), ("ny", "n"), ("w", "v")):
        s = s.replace(old, new)
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouy]", "", s))


def company(name: str) -> tuple[list[str], str]:
    """(words of the name, legal form or ''): 'ООО «Кестрел»' -> (['кестрел'], 'ooo')."""
    s = re.sub(r"\b((?:\w[.,]\s?){1,4}\w)(?=$|[\W_])", lambda m: re.sub(r"\W", "", m.group(1)),
               unicodedata.normalize("NFKC", str(name)).lower())
    ws, form = words(s), ""
    for end in (-1, 0):
        if len(ws) > 1 and norm_name(ws[end]) in _FORMS:
            form = _FORMS[norm_name(ws.pop(end))]
            break
    return ws, form


def same_company(a: str, b: str, *, form: bool = True) -> bool:
    """The same words in the same order and, unless form=False, the same legal form."""
    (wa, fa), (wb, fb) = company(a), company(b)
    return bool(wa) and len(wa) == len(wb) and (fa == fb or not form) and all(map(same_word, wa, wb))


def company_key(name: str) -> str:
    return " ".join(map(skeleton, company(name)[0]))


# --- proposals: close, not settled by the letters ---
def _loose(word: str) -> str:
    """One key for spellings that come from different romanisations or from Russian and Uzbek usage."""
    s = norm_name(word)
    s = "ya" + s[2:] if s.startswith("yo") else s          # Ёқубов ~ Якубов
    for old, new in (("shch", "s"), ("sch", "s"), ("sh", "s"), ("ch", "c"), ("tz", "c"), ("ts", "c"), ("dzh", "j"), ("dj", "j"), ("zh", "j"),
                     ("ks", "h"), ("kh", "h"), ("gh", "g"), ("ph", "f"), ("w", "v"), ("ue", "u"), ("oe", "o"), ("ae", "a"),
                     ("yo", "e"), ("ye", "e")):
        s = s.replace(old, new)
    s = re.sub(r"[ou]", "a", re.sub(r"[iy]+", "i", s))
    return re.sub(r"([^\W\d])\1+", r"\1", s)            # double letters, not the 11 of 'Shop 11'


def close_people(a: str, b: str) -> bool:
    """Could two people of the case be one? Same words under a loose key, or an initial and the surname."""
    wa, wb = words(a), words(b)
    if len(wa) < 2 or len(wb) < 2:
        return False                      # a bare surname fits every relative
    small, large = sorted((wa, wb), key=len)
    left, full = list(large), 0
    for w in sorted(small, key=_initial):
        hit = next((x for x in left if not _initial(w) and not _initial(x) and _loose(w) == _loose(x)), None)
        full += hit is not None
        hit = hit or next((x for x in left if (_initial(w) and _initial_of(w, x)) or (_initial(x) and _initial_of(x, w))), None)
        if hit is None:
            return False
        left.remove(hit)
    return full >= 1


def close_companies(a: str, b: str) -> bool:
    """The same name with another or no legal form, or in another spelling."""
    (wa, fa), (wb, fb) = company(a), company(b)
    return bool(wa) and len(wa) == len(wb) and all(_loose(x) == _loose(y) for x, y in zip(wa, wb))


def _person_keys(name: str) -> tuple[set, set]:
    """Under which keys close_people() can find a name: (pairs of full words, a full word with the first
    letter of another). The second kind matters only when one of the two names has an initial."""
    ws = words(name)
    full = [_loose(w) for w in ws if not _initial(w)]
    pairs = {tuple(sorted((full[i], full[j]))) for i in range(len(full)) for j in range(i + 1, len(full))}
    first = {(_loose(w), _loose(x)[:1]) for i, w in enumerate(ws) for j, x in enumerate(ws) if i != j and not _initial(w)}
    return pairs, first


def possible_same(entities: list[dict], related: set[frozenset] = frozenset(), limit: int = 200) -> list[tuple[str, str]]:
    """Pairs of ids of one kind whose names are close and that were not merged. `entities` are {id, names};
    `related` are pairs a document ties to each other (relatives), so they are two people."""
    whole, by_letter = {}, {}             # key -> [(id, name)]; key -> ([with an initial], [without])
    for e in entities:
        for n in dict.fromkeys(e["names"]):
            if e["id"].startswith("person:"):
                pairs, first = _person_keys(n)
                for k in pairs:
                    whole.setdefault(k, []).append((e["id"], n))
                short = any(_initial(w) for w in words(n))
                for k in first:
                    by_letter.setdefault(k, ([], []))[0 if short else 1].append((e["id"], n))
            elif company(n)[0]:
                whole.setdefault(("org", *map(_loose, company(n)[0])), []).append((e["id"], n))
    seen, out = set(), []

    def compare(x, y, close):
        pair = (min(x[0], y[0]), max(x[0], y[0]))
        if pair[0] != pair[1] and pair not in seen and frozenset(pair) not in related and close(x[1], y[1]):
            seen.add(pair)
            out.append(pair)
        return len(out) >= limit

    for key, members in sorted(whole.items()):
        close = close_companies if key[0] == "org" and members[0][0].startswith("org:") else close_people
        for i, x in enumerate(members):
            if any(compare(x, y, close) for y in members[i + 1:]):
                return sorted(out)
    for _, (short, long_) in sorted(by_letter.items()):
        for i, x in enumerate(short):
            if any(compare(x, y, close_people) for y in short[i + 1:] + long_):
                return sorted(out)
    return sorted(out)
