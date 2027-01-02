# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Does the quoted text speak of this kind of event at all, and does it not deny it? (D38)

A quote can be real and the date right while the event is not: 'She did not approve JE-2026-0977' was
admitted as an approval, a remark about an invoice as a signature. Only kinds with their own unmistakable
words are checked, in English, Russian and Uzbek; any other kind, and a text in another language, is not
judged here. The check can only hold a fact back for review, never admit one."""
from __future__ import annotations

import re

_WORDS = {
    "APPROVAL": r"(?:co-?)?approv\w*|authori[sz]\w*|sign(?:ed)?[- ]off|согласова\w*|утвержд\w*|утверди\w*|одобр\w*|tasdiq\w*|ma[ʻʼ‘’'`]?qulla\w*",
    "SIGNATURE": r"(?:counter-?|co-?)?sign(?:s|ed|ing|ature|atures|atory|atories)?|execut(?:ed|ion)|подпис\w*|imzo\w*",
}
_WORDS = {k: re.compile(rf"\b(?:{v})\b", re.I) for k, v in _WORDS.items()}
_NEGATION = re.compile(r"\b(?:not|never|nobody|no\s+one|without|didn[’']?t|hasn[’']?t|hadn[’']?t|wasn[’']?t|weren[’']?t|isn[’']?t|не|никогда|без)"
                       r"(?:\s+[\w'’]+){0,2}\s*$", re.I)
_SCRIPTS = re.compile(r"[A-Za-zА-Яа-яЁё]")
NEAR = 3                    # lines around the quote; a table names the kind in its header instead
HEAD = 12


def kind_objection(ev: dict, lines: list[str]) -> str | None:
    """Why the quoted text does not support the kind of the event, or None."""
    words, line = _WORDS.get(ev["kind"]), ev.get("line")
    if words is None or not line:
        return None
    quote = " ".join((ev.get("quote") or "").split())
    if not _SCRIPTS.search(quote):
        return None
    hits = list(words.finditer(quote))
    if hits:
        denied = [h for h in hits if _NEGATION.search(quote[:h.start()])]
        return f"the quoted text denies it ('{quote[max(0, denied[0].start() - 24):denied[0].end()].strip()}')" \
            if len(denied) == len(hits) else None
    near = "\n".join(lines[max(0, line - 1 - NEAR):line + NEAR])
    head = "\n".join(lines[:HEAD])
    if words.search(near) or words.search(head):
        return None
    return f"neither the quoted text nor the lines around it speak of {'an approval' if ev['kind'] == 'APPROVAL' else 'a signature'}"


# --- relations ---
_TIES = {
    "OWNS": r"own(?:s|ed|er|ers|ing|ership)?|co-?own\w*|share(?:s|holder|holders|holding)?|founder\w*|proprietor\w*|beneficial|stake|equity|"
            r"учредител\w*|владе\w*|собственник\w*|акци\w*|дол[яиюей]\w*|ta['ʻʼ‘’]?sischi\w*|egasi|ulush\w*",
    "DIRECTOR_OF": r"director(?!y|ies)\w*|manager|managing|ceo|cfo|chief|president|chair\w*|head|secretary|"
                   r"директор\w*|руководител\w*|управляющ\w*|председател\w*|direktor\w*|rahbar\w*|raisi?",
    "RELATED_TO": r"relat\w*|kin|in-law|wife|husband|spouse|married|marriage|sister|brother|mother|father|parent\w*|son|daughter|child\w*|"
                  r"cousin|uncle|aunt|nephew|niece|grand\w+|family|friend\w*|tie[sd]?|connection\w*|"
                  r"жен[аыоу]\w*|муж\w*|супруг\w*|сестр\w*|брат\w*|мат[ьи]|матер\w*|отец|отц\w*|сын\w*|доч\w*|двоюродн\w*|дяд\w*|т[её]т\w*|"
                  r"племянни\w*|родств\w*|свояч\w*|золовк\w*|шурин\w*|зят\w*|невест\w*|друг\w*|"
                  r"xotini?|eri|opasi|singlisi|akasi|ukasi|onasi|otasi|o['ʻʼ‘’]g['ʻʼ‘’]li|qizi|qarindosh\w*|do['ʻʼ‘’]st\w*",
}
_TIES = {k: re.compile(rf"(?<!\w)(?:{v})(?!\w)", re.I) for k, v in _TIES.items()}
_WORKS_FOR = re.compile(r"(?<!\w)(?:employ\w*|staff|position|works?|hired|сотрудник\w*|должност\w*|работа\w*|принят\w*|xodim\w*|lavozim\w*|ishlaydi|ishga)(?!\w)", re.I)
_MET = re.compile(r"(?<!\w)(?:to (?:see|visit)|visit(?:s|ed|ing|ors?)?|host|met|meeting|к кому|посети\w*|посещ\w*|встреч\w*|встрет\w*|kimga|tashrif\w*|uchrash\w*)(?!\w)", re.I)
_PERCENT = re.compile(r"\d\s*%")
_NO_TIE = re.compile(_NEGATION.pattern.replace(r"(?:not|", r"(?:not|no|нет|"), re.I)


def orient(kind: str, source: str, target: str) -> tuple[str, str, str | None]:
    """(from, to, objection). The schema says which end is the person: a relation written the other way
    round is turned, one that fits neither way is not a relation of this kind."""
    from .schema import RELATION_TYPES, label_for_id
    left, right = RELATION_TYPES[kind]
    a, b = label_for_id(source), label_for_id(target)
    if a is None or b is None or (a in left and b in right):
        return source, target, None
    if b in left and a in right:
        return target, source, None
    return source, target, f"{kind} links {' or '.join(left)} to {' or '.join(right)}, not {a} to {b}"


def relation_objection(kind: str, quote: str, lines: list[str], line: int) -> str | None:
    """Why the quoted text does not support an ownership, a directorship or a personal tie, or None.
    A false one makes an innocent approval a conflict of interest (R6) or a denial a lie (R9)."""
    words = _TIES.get(kind)
    quote = " ".join((quote or "").split())
    if words is None or not _SCRIPTS.search(quote):
        return None
    hits = list(words.finditer(quote))
    if hits:
        denied = [h for h in hits if _NO_TIE.search(quote[:h.start()])]
        return f"the quoted text denies it ('{quote[max(0, denied[0].start() - 24):denied[0].end()].strip()}')" \
            if len(denied) == len(hits) else None
    if kind == "OWNS" and _PERCENT.search(quote):
        return None
    # a list or a table names the tie once, on the line itself, just above it, or in the header
    near = "\n".join(lines[max(0, line - 1 - NEAR):line + 1]) + "\n" + "\n".join(lines[:HEAD])
    if any(not _NO_TIE.search(near[:h.start()].rsplit("\n", 1)[-1]) for h in words.finditer(near)):
        return None
    what = {"OWNS": "ownership", "DIRECTOR_OF": "a director or manager", "RELATED_TO": "a personal or family tie"}[kind]
    return f"neither the quoted text nor the lines above it speak of {what}"


def speaks_of_a_fact(text: str) -> bool:
    """A word for an owner, a director, a relative, an employee, an approval, a signature or a visit: a line with it and
    somebody's name may hold a fact."""
    return any(words.search(text) for words in (*_TIES.values(), _WORKS_FOR, _MET, *_WORDS.values()))
