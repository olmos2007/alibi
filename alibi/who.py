# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Is a name a person's, a company's or a department's? By its words, its initials and its legal form (D45).

Used by layout.py, to tell what a column holds when its title is an unusual one, and by reading.py."""
from __future__ import annotations

import re

from .names import _initial, company, norm_name, words

# --- who is a person, who is a company ---
_ORG_WORDS = set("""bank fund foundation services service trading trade consulting group company partners logistics export import works supply
    clinic clinics hospital university school institute centre center agency association union ministry committee authority store shop
    market studio print house cards property properties holding holdings industries industry systems solutions motors airlines airways
    hotel insurance construction transport freight textile textiles energy media pharma medical medservice express airport
    museum library theatre theater college academy laboratory council municipality court police factory plant mill farm
    telecom railway railways cooperative federation club team studio workshop archive registry embassy parish
    fond kompaniya tsentr zavod fabrika magazin agentstvo bolnitsa poliklinika shkola universitet ministerstvo gostinitsa strakhovaya
    stroy servis torg trest kombinat khokimiyat hokimiyat fondi banki markazi zavodi fabrikasi dokoni shirkati korkhona birja
    uyushmasi agentligi muzey muzeyi biblioteka kutubkhona kutubkhonasi teatr teatri kolledzh kolledzhi litsey litseyi akademiya
    akademiyasi laboratoriya laboratoriyasi sud sudi politsiya upravlenie departament departamenti pochta pochtasi klinika klinikasi
    garden zoo gallery observatory reserve stadium cinema bureau greenhouse nursery bogi galereya stadion zapovednik byuro
    shifokhona shifokhonasi maktab maktabi vazirligi kooperativ kooperativi tashkilot tashkiloti birlashmasi federatsiya federatsiyasi klub klubi masterskaya arkhiv arkhivi
    gimnaziya detskiy sad bogchasi institut instituti universiteti fermer khozyaystvo khozhaligi""".split())
# a department, a shift or a shared account is not a person
_UNIT_WORDS = set("""department dept office desk team shift guard guards security unit staff reception procurement finance accounting accounts
    warehouse contractor contractors visitor visitors shared various mobile unknown none total payroll cash stock spare pool customer vendor
    branch manager director administrator admin root system guest user test backup operator clerk cashier officer audit legal board
    otdel sluzhba okhrana sklad bukhgalteriya kassa smena direktsiya upravlenie obshchiy rezerv raznye zarplata itogo posetitel podryadchik
    bolim khizmat korovul ombor kassa umumiy navbatchi""".split())
_SHARED_LOGINS = {"admin", "administrator", "root", "system", "guest", "service", "backup", "test", "user", "operator", "kiosk", "sa", "scanner"}
_HONORIFIC = re.compile(r"^(?:mr|mrs|ms|miss|dr|prof|sir|г-н|г-жа|господин|госпожа|гражданин|гражданка|гр|janob|xonim|fuqaro)\b\.?\s+|"
                        r"\s+(?:mr|mrs|ms|dr)\.?$", re.I)
_PATRONYMIC = re.compile(r"(?:ovich|evich|yevich|ovna|evna|yevna|ichna)$")
_PATRONYMIC_WORD = {"ugli", "ogli", "ogly", "oglu", "kizi", "kyzy", "uulu", "uli", "qizi"}
_SURNAME = re.compile(r"(?:ov|ev|yev|in|yn|ski|skiy|sky|tskiy|ova|eva|yeva|ina|yna|skaya|tskaya|enko|chuk|yan|shvili|dze|zade|zoda|baev|baeva|bekov|bekova)$")
_LOGIN = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z][a-z0-9]*)?$", re.I)
_LETTERS = re.compile(r"^[^\W\d_](?:[^\W\d_]|[-'’ʻʼ‘`])*\.?$")
EMPTY = re.compile(r"^(?:[-–—.?*/\s]*|n/?a|none|nil|no|нет|не указан[оаы]?|yo['’ʻʼ]?q|<blank>)$", re.I)

_IBAN = re.compile(r"(?<![A-Z0-9])([A-Z]{2}\d{2}(?: ?[A-Z0-9]{2,4}){2,8})(?![A-Z0-9])")
_LOCAL_ACCOUNT = re.compile(r"(?<![\w.,/-])(\d(?:[ -]?\d){11,27})(?![\w.,/-]?\d)")


_WITH_INITIALS = re.compile(r"([^\W\d_][\w'’ʻʼ-]+)\s+(?:[^\W\d_]\.\s?)?[^\W\d_]\.?|(?:[^\W\d_]\.\s?){1,2}\s*([^\W\d_][\w'’ʻʼ-]+)")


def legal_form(name: str) -> str:
    """The legal form in a name, '' if it has none: the initials of 'Зуева А. Б.' and 'Aliev A.S.' are not AB and AS."""
    form = company(name)[1]
    if form and (m := _WITH_INITIALS.fullmatch(name.strip())):
        surname = m.group(1) or m.group(2)
        if _SURNAME.search(norm_name(surname)) or re.search(r"[А-Яа-яЁё]", surname):
            return ""
    return form


def initials_apart(name: str) -> str:
    """'Саидова М.Р.' -> 'Саидова М. Р.', 'R.Aliev' -> 'R. Aliev'."""
    return re.sub(r"(?<![^\W_]{2})(?<=[^\W\d_]\.)(?=[^\W\d_])", " ", name)


def unmarked(name: str) -> str:
    """A name without the marks around it; the dot of an initial belongs to it: 'Saidova M.R.'"""
    s = name.strip(" ,;:|\t-–—").lstrip(". ")
    return s if re.search(r"(?<![^\W_])[^\W\d_]\.$", s) else s.rstrip(" .")


def is_person_like(name: str) -> bool:
    """Words that can be a person's name: two to five words or initials, no word of a company or a department."""
    name = initials_apart(name)
    ws = name.split()
    if not 1 <= len(ws) <= 5 or not all(_LETTERS.match(w) for w in ws) or legal_form(name):
        return False
    keys = [norm_name(w) for w in ws]
    if any(k in _ORG_WORDS or k in _UNIT_WORDS for k in keys) or len(words(name)) < 2:
        return False
    full = [w for w, k in zip(ws, keys) if len(k) > 1]
    return bool(full) and all(w[0].isupper() or norm_name(w) in _PATRONYMIC_WORD for w in full)


def surely_person(name: str) -> bool:
    """A name that only a person has: a patronymic, an initial with a surname, a surname of this region with a given
    name. For columns that hold companies and people alike."""
    name = initials_apart(name)
    if not is_person_like(name):
        return False
    keys = [norm_name(w) for w in name.split()]
    return any(_PATRONYMIC.search(k) or k in _PATRONYMIC_WORD for k in keys) or any(_initial(w) for w in words(name)) \
        or len(keys) == 2 and any(_SURNAME.search(k) and len(k) > 4 for k in keys)


def split_person(cell: str) -> tuple[str, str | None]:
    """(name, login) a cell gives: 'Aliev Rustam (r.aliev)', 'SAIDOV/TIMUR MR', 'AFG\\t.saidov',
    'YUSUPOVA MALIKA RUSTAMOVNA, appointed 16.03.2026', 'Aliev, Rustam'. ('', None) if it names nobody."""
    s, login = cell.strip().strip('"«»„“”'), None
    if EMPTY.match(s):
        return "", None
    for m in re.finditer(r"[(\[<]([^()\[\]<>]*)[)\]>]", s):
        inner = m.group(1).strip().split("@")[0].split("\\")[-1]
        # 'Aliev Rustam (raliev)'; '(wife)', '(warehouse)' say something else
        if re.fullmatch(r"[a-z][a-z0-9]*[._-][a-z0-9]+", inner) or re.fullmatch(r"[a-z]{3,}\d*", inner) and any(
                len(w) > 2 and norm_name(w)[:4] in norm_name(inner) for w in words(s[:m.start()] + " " + s[m.end():])):
            login = inner.lower()
    s = re.sub(r"[(\[<][^()\[\]<>]*[)\]>]", " ", s).strip()
    if re.fullmatch(r"\S*\\\S+", s):
        s = s.split("\\")[-1]
    if re.fullmatch(r"[\w.+-]+@[\w.-]+", s):
        s = s.split("@")[0]
    s = re.sub(r"^([^\W\d_a-zа-яё]{2,})\s*/\s*(?=[^\W\d_a-zа-яё]{2,}(?:\s|$))", r"\1 ", s)      # a ticket: 'SAIDOV / TIMUR MR'
    parts = [p.strip() for p in re.split(r",|;|\s[-–—]{1,2}\s|\s{2,}|\s/\s", s)]
    if len(parts) > 1 and "," in s and _LETTERS.match(parts[0]) and is_person_like(f"{parts[0]} {parts[1]}") and len(parts[1].split()) <= 2:
        s = f"{parts[0]} {parts[1]}"                    # 'Aliev, Rustam'
    else:
        s = next((p for p in parts if p), "")
    s = re.sub(r"(?<=[^\W\d_])/(?=[^\W\d_])", " ", s)
    for _ in range(2):
        s = _HONORIFIC.sub("", s).strip()
    if s.islower() and _LOGIN.match(s):
        return s, login or s
    return initials_apart(s), login
