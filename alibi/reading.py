# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""What one document says, collected by code: people, companies, accounts, places and times (D45).

`Reading` gathers facts in the format extract.normalise() checks, so a fact read by code passes the same
admission as one read by a model. Names stay as the document writes them: 'KARIMOVA D.' becomes a person of
its own here, and linking.py decides over the whole case who that is.

Nothing is guessed. A row whose meaning is clear but that lacks something (a door log without a date, a payment
without the other account) is held for a person with the reason; a row that no template knows is left unread."""
from __future__ import annotations

import re
from datetime import datetime

from .extract import account_id, cell_number, money_values
from .inflect import DocWords
from .layout import RULER, DocLayout, title_key
from .names import _FORMS, _initial, company, norm_name, words
from .settings import offset_at, zones_of_places
from .source_values import HEADER_LINES, PLACE_LINES, currencies_in, dated, dates_in, declared_zones, line_currencies, zones_in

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
    shifokhona shifokhonasi maktab maktabi vazirligi kooperativ federatsiya federatsiyasi klub klubi masterskaya arkhiv arkhivi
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

_ISO = re.compile(r"(?<!\d)(20\d{2}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)(?:[.,]\d+)?\s?(Z\b|[+-]\d{2}:?\d{2}(?!\d))?")
_BASIC = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})?(Z\b)?")
_TIME = re.compile(r"(?<![\d.:/-])([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?:[.,]\d+)?(?![\d:])(?:\s*([ap])\.?\s?m\b\.?)?", re.I)
_TIME_DOT = re.compile(r"^\s*([01]?\d|2[0-3])\.([0-5]\d)(?:\.([0-5]\d))?\s*$")
# the name of a paper, not of an organisation
_PAPER = re.compile(r"(?<!\w)(?:statements?|registers?|reports?|journal|ledger|lists?|log|extract|agreement|contract|notes?|records?|minutes|memo|letter|export|schedule|"
                    r"выписк\w*|реестр\w*|журнал\w*|спис\w*|протокол\w*|отч[её]т\w*|договор\w*|письмо|справк\w*|"
                    r"ko['’ʻʼ‘]chirma\w*|ro['’ʻʼ‘]yxat\w*|jurnal\w*|hisobot\w*|shartnoma\w*|bayonnoma\w*|xat)(?!\w)", re.I)
# a date that is about the paper, not about what it records
_PRINTED = re.compile(r"\b(?:print(?:ed)?|generated|exported?|issued|created|produced|report(?:ed)? (?:on|run)|valid|page|as of|snapshot|"
                      r"распечатан\w*|сформирован\w*|выгру\w*|выдан\w*|напечатан\w*|состояни\w*|chop etil\w*|yuklab olin\w*|berilgan)\b", re.I)


# a legal form written out, in place of which the name gets its usual letters
_LONG_FORMS = (
    (r"limited liability company", "LLC"), (r"(?:public |private )?limited company", "Ltd"), (r"(?:open |closed |public )?joint[ -]stock company", "JSC"), (r"free zone establishment", "FZE"),
    (r"обществ\w+ с ограниченной ответственностью", "ООО"), (r"товариществ\w+ с ограниченной ответственностью", "ТОО"), (r"индивидуальн\w+ предпринимател\w+", "ИП"),
    (r"(?:публичн\w+ |открыт\w+ |закрыт\w+ )?акционерн\w+ обществ\w+", "АО"),
    (r"mas['’ʻʼ‘]?uliyati cheklangan jamiyat\w*", "MChJ"), (r"масъулияти чекланган жамият\w*", "МЧЖ"), (r"aksiyadorlik jamiyat\w*", "AJ"), (r"акциядорлик жамият\w*", "АЖ"),
)
_LONG_FORMS = tuple((re.compile(rf"(?<!\w)(?:{k})(?!\w)", re.I), v) for k, v in _LONG_FORMS)
# the letters of a form that are also an ordinary word: 'Sports School No. 4 as of 1 September'
_WORDLIKE = {"as", "sa", "ab", "ag", "oy", "ip", "ao", "aj", "lp", "nv", "bv", "spa", "too", "inc", "corp"}


# the markings the rules know, in the other languages
_MARKINGS = ((r"^(?:strictly )?confidential$|конфиденциал|maxfiy", "CONFIDENTIAL"), (r"^(?:top )?secret$|^(?:совершенно )?секретно|^sir$", "SECRET"),
             (r"^restricted$|служебного пользования|^дсп$|xizmat doirasida", "RESTRICTED"))


def short_form(text: str) -> str:
    """'Общество с ограниченной ответственностью «Тулпар»' -> 'ООО «Тулпар»'."""
    for pat, short in _LONG_FORMS:
        text = pat.sub(short, text)
    return text


def title_case(name: str) -> str:
    """'KARIMOVA DILNOZA' -> 'Karimova Dilnoza'; a name in mixed case stays as written."""
    def one(w):
        return w if not w.isupper() or len(w.strip(".")) < 2 else "-".join(p.capitalize() for p in w.split("-"))
    return " ".join(map(one, name.split()))


_WITH_INITIALS = re.compile(r"([^\W\d_][\w'’ʻʼ-]+)\s+(?:[^\W\d_]\.\s?){1,2}|(?:[^\W\d_]\.\s?){1,2}\s*([^\W\d_][\w'’ʻʼ-]+)")


def legal_form(name: str) -> str:
    """The legal form in a name, '' if it has none: the initials of 'Зуева А. Б.' and 'Aliev A.S.' are not AB and AS."""
    form = company(name)[1]
    if form and (m := _WITH_INITIALS.fullmatch(name.strip())):
        surname = m.group(1) or m.group(2)
        if _SURNAME.search(norm_name(surname)) or re.search(r"[А-Яа-яЁё]", surname):
            return ""
    return form


def is_person_like(name: str) -> bool:
    """Words that can be a person's name: two to five words or initials, no word of a company or a department."""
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
    return re.sub(r"(?<=\w\.)(?=\w{2})", " ", s), login    # 'R.Aliev' -> 'R. Aliev'


def account_in(text: str) -> str | None:
    """The one account number a text prints, as written; None if it prints none or several."""
    found = {}
    for m in _IBAN.finditer(text):
        n = re.sub(r"(?: [A-Z]+)+$", "", m.group(1))       # 'KG27 0901 ... 0016 USD': the currency is not part of it
        if sum(c.isdigit() for c in n) >= 8:
            found[account_id(n)] = n
    if not found:
        for m in _LOCAL_ACCOUNT.finditer(text):
            if 12 <= len(re.sub(r"\D", "", m.group(1))) <= 28 and not _ISO.search(m.group(1)) and not dated(m.group(1)):
                found[account_id(m.group(1))] = m.group(1)
    return next(iter(found.values())) if len(found) == 1 else None


def amount_in(cell: str) -> float | None:
    """The amount a cell holds, without its sign: '48,000.00', '29 400,00', '12350', 'USD 1,200'."""
    s = re.sub(r"^[-–+(]\s*|\s*\)$", "", cell.strip())
    s = re.sub(r"^\s*(?:[A-Z]{3}|US\$|[$€£₸₽])\s*|\s*(?:[A-Z]{3}|[$€£₸₽]|сум|so['’ʻʼ]?m|долл\w*\.?|руб\w*\.?)\s*$", "", s).strip()
    v = cell_number(s)
    if v is None:
        vals = money_values(cell)
        v = vals[0] if len(set(vals)) == 1 else None
    return v


class Reading:
    """The facts of one document and the lines they were read from."""

    def __init__(self, doc_id: str, text: str, zone: str, places: dict | None, locations: list[dict]):
        self.doc_id, self.text, self.lines = doc_id, text, text.splitlines()
        self.zone, self.places = zone, zones_of_places(locations, places or {})
        self.layout, self.forms = DocLayout(self.lines), DocWords(text)
        self.entities: dict[str, dict] = {}
        self.relations: dict[tuple, dict] = {}
        self.events: list[dict] = []
        self.held: list[dict] = []
        self.read: set[int] = set()             # lines (from 1) whose facts are taken, or that hold only layout
        self.doc_type, self.title, self.kinds = "other", "", []
        self.locations = [(l["id"], _place_names([l["name"], *(l.get("aliases") or [])]), l.get("city") or "") for l in locations]
        self._declared = None
        self.day_line = 0                       # where day_of_document() found the day

    # --- entities ---
    def _entity(self, eid: str, label: str, name: str, aliases=(), /, **props) -> str:
        e = self.entities.setdefault(eid, {"id": eid, "type": label, "name": name, "aliases": [], "props": {}})
        for a in aliases:
            if a and a != e["name"] and a not in e["aliases"]:
                e["aliases"].append(a)
        for k, v in props.items():
            if v not in (None, ""):
                e["props"].setdefault(k, v)
        return eid

    def person(self, cell: str, **props) -> str | None:
        """The person a cell names, or None: a department, a shared account or an empty cell is nobody."""
        name, login = split_person(cell)
        login = props.pop("login", None) or login
        shared = norm_name(name) in _SHARED_LOGINS
        if not name or shared or (login and login in _SHARED_LOGINS):
            return None
        if login and norm_name(name) == norm_name(login):           # 'r.aliev', 'raliev'
            if not re.search(r"[._-]", login) and (len(login) < 5 or norm_name(login) in _UNIT_WORDS | _ORG_WORDS):
                return None
            return self._entity("person:" + "_".join(norm_name(login).replace("-", " ").split()), "Person", login, login=login, **props)
        if not is_person_like(name):
            return None
        eid = "person:" + "_".join(norm_name(name).split())
        other = (self.entities.get(eid) or {"props": {}})["props"].get("login")
        if login and other and login != other:              # two rows with one name and different logins: namesakes
            eid += "~" + norm_name(login).replace(" ", "_")
        return self._entity(eid, "Person", title_case(name), [login] if login else [], login=login, **props)

    def sender(self, cell: str) -> str | None:
        """Who writes in a chat: also by one name ('Nigora'), which linking.py may find in the case."""
        if who := self.person(cell):
            return who
        name = split_person(cell)[0]
        if re.fullmatch(r"[^\W\d_][^\W\d_'’ʻʼ‘-]{2,}", name) and name[0].isupper() and not norm_name(name) in _UNIT_WORDS | _ORG_WORDS | _SHARED_LOGINS:
            return self._entity("person:" + norm_name(name).replace(" ", "_"), "Person", title_case(name))
        return None

    def people(self, cell: str) -> list[str]:
        """Everyone a cell names: 'D. Karimova; J. Usmonov', 'R. Aliev and T. Saidov'."""
        parts = re.split(r"\s*[;\n]\s*|\s+(?:and|и|va)\s+|\s*&\s*|\s*\+\s*", cell)
        if len(parts) == 1 and "," in cell:
            bits = [p.strip() for p in cell.split(",")]
            parts = bits if all(is_person_like(split_person(b)[0]) or _LOGIN.match(b) for b in bits) else parts
        return list(dict.fromkeys(p for p in map(self.person, parts) if p))

    def org(self, cell: str, **props) -> str | None:
        """The company a cell names, with its second spelling and its code in the records as aliases:
        'V-20431 KESTREL SUPPLY LLC', 'ОсОО «Тулпар» (Tulpar LLC)'."""
        s, aliases = short_form(cell.strip()), []
        if EMPTY.match(s):
            return None
        if m := re.match(r"^([A-Z]{1,4}-?\d{2,}(?:-\d+)*)\s+(?=\S*[^\W\d_]{2})", s):
            aliases.append(m.group(1))
            s = s[m.end():]
        elif re.fullmatch(r"[A-Z]{1,4}-?\d{2,}(?:-\d+)*", s):
            return self._entity("org:" + re.sub(r"\W+", "_", s.lower()), "Organization", s, **props)
        for m in re.finditer(r"\(([^()]+)\)", s):
            inner = m.group(1).strip()
            if company(inner)[1] or re.fullmatch(r"[\"«“]?[A-ZА-Я]{2,8}[\"»”]?", inner):
                aliases.append(inner if inner.count('"') == 2 else inner.strip('"«»“”'))
        s = re.sub(r"\([^()]*\)", " ", s)
        s = re.sub(r"\b(?:iban|acc(?:oun)?t|a/c|сч[её]т|hisob(?:\s+raqami)?|reg(?:\.|istration)?\s*(?:no|number)?)\b.*$", "", s, flags=re.I)
        s = _LOCAL_ACCOUNT.sub("  ", _IBAN.sub("  ", s)).strip()
        head, _, rest = s.partition(",")
        if rest and not company(head)[1] and company(s)[1] and len(s) < 80:
            head = s                                                # 'Kestrel Supply, LLC'
        name = re.sub(r"\s+", " ", re.split(r"\s{2,}|;|\s[-–—]{1,2}\s", head.strip())[0]).strip(" .\t")
        if name.count('"') % 2:
            name = name.strip('"')
        ws, form = company(name)
        if not ws or len(norm_name(" ".join(ws))) < 3 or not re.search(r"[^\W\d_]{2}", name):
            return None
        key = "_".join(norm_name(" ".join(ws)).split()) + (f"_{form}" if form else "")
        return self._entity("org:" + key, "Organization", name, aliases, **props)

    def party(self, cell: str) -> str | None:
        """Whoever a column of payees or counterparties names: a person only if the name is surely a person's."""
        cell = _LOCAL_ACCOUNT.sub("  ", _IBAN.sub("  ", cell)).strip()
        name, _ = split_person(re.split(r",|\s{2,}", cell)[0])
        if legal_form(name) or not surely_person(name):
            return self.org(cell) if name and not (set(norm_name(name).split()) & _UNIT_WORDS and not company(name)[1]) else None
        return self.person(name)

    def account(self, text: str, **props) -> str | None:
        n = account_in(text)
        return self._entity(account_id(n), "Account", n, number=n, **props) if n else None

    def contract(self, number: str, **props) -> str | None:
        number = number.strip(" .,;:")
        key = re.sub(r"[^\w/-]", "", norm_name(number.replace("/", "-")).replace(" ", "-"))
        return self._entity("contract:" + number.lower().replace(" ", ""), "Contract", number, number=number, **props) if re.search(r"\d", key) else None

    def file(self, path: str, label: str | None = None) -> str | None:
        name = re.split(r"[\\/]", path.strip().strip('"«»'))[-1]
        if not re.search(r"\.\w{1,5}$", name):
            return None
        label = None if not label or EMPTY.match(label) else next((v for k, v in _MARKINGS if re.search(k, label, re.I)), label.upper())
        return self._entity("file:" + re.sub(r"\s+", "_", name.lower()), "File", name, path=path.strip(), classification=label)

    def device(self, *, hostname: str | None = None, serial: str | None = None, model: str | None = None, kind: str | None = None,
               tag: str | None = None) -> str | None:
        key = hostname or serial or tag
        if not key:
            return None
        name = hostname or (f"{model} ({serial})" if model and serial else model or serial or tag)
        return self._entity("device:" + re.sub(r"\s+", "_", key.lower()), "Device", name, [x for x in (serial, tag, model if hostname else None) if x and x != name],
                            kind=kind, serial=serial, hostname=hostname)

    # --- places ---
    def place(self, text: str) -> str | None:
        """The place of the case's list a text names, by the longest of its names; None if two fit equally."""
        doc, best = norm_name(text), {}
        padded = f" {doc} "
        forms = DocWords(text)
        for lid, names, _ in self.locations:
            for n in names:
                k = norm_name(n)
                if len(k) >= 3 and (f" {k} " in padded or forms.has_phrase(n)):
                    best[lid] = max(best.get(lid, 0), len(k))
        top = [lid for lid, n in best.items() if n == max(best.values())]
        return top[0] if len(top) == 1 else None

    def head(self, before: int | None = None) -> list[tuple[int, str]]:
        """The lines above the first table or record, or above line `before`, at most 12, without rulers."""
        end = before or min([t.head or t.rows[0].line for t in self.layout.tables] + [len(self.lines) + 1])
        return [(n, ln) for n, ln in enumerate(self.lines[:end - 1], 1) if ln.strip() and not RULER.fullmatch(ln)][:12]

    def doc_place(self, before: int | None = None) -> str | None:
        """The place a log or a register belongs to: its 'Site' field, else the first header line that names one."""
        for rec in self.layout.records:
            if (p := rec.get("location")) and (before is None or p.line < before) and (lid := self.place(p.value)):
                return lid
        return next((lid for _, ln in self.head(before) if (lid := self.place(ln))), None)

    def doc_org(self, before: int | None = None) -> str | None:
        """The one company the header names ('AURELIS FREIGHT GROUP LLC -- STAFF LIST'), or, if none has a legal form,
        the organisation its first line begins with ('NORTH VALLEY SCHOOLS FUND - REGISTER OF GIFTS')."""
        found = {eid: name for _, ln in self.head(before) for name in companies_in(ln) if (eid := self.org(name))}
        if not found:
            for _, ln in self.head(before)[:3]:         # 'Employee list of Sports School No. 4 as of 1 September 2026'
                if m := re.search(rf"{_PAPER.pattern}\s+(?:of|for|at)\s+(?:the\s+)?(\S.{{3,70}}?)\s*(?=(?:,|\(|;)|\s[-–—]\s|\s(?:as of|as at|for|on|from|in)\s|\s{{2,}}|$)", ln, re.I):
                    if set(norm_name(m.group(1)).split()) & _ORG_WORDS and (eid := self.org(m.group(1))):
                        return eid
                if m := re.match(r"^\W*(\S.{3,70}?)\s+(?:xodimlari|hodimlari|ishchilari|xodimlar|hodimlar)(?:ning)?\s+ro['’ʻʼ‘]?yxati", ln, re.I):
                    if set(norm_name(m.group(1)).split()) & _ORG_WORDS and (eid := self.org(m.group(1))):
                        return eid
            for _, ln in self.head(before)[:2]:
                name, *rest = [p for p in re.split(r"\s[-–—]{1,2}\s|\s{3,}|\||:", ln.strip(" =#*")) if p.strip()]
                keys = norm_name(name).split()
                if rest and 2 <= len(keys) <= 8 and set(keys) & _ORG_WORDS and not _PAPER.search(name) and (eid := self.org(name)):
                    return eid
        return next(iter(found)) if len(found) == 1 else None

    # --- time ---
    @property
    def declared(self) -> set[str]:
        if self._declared is None:
            self._declared = declared_zones(self.lines, self.places, None)
        return self._declared

    def offset(self, text: str, when: str, zone: str | None = None) -> str | None:
        """The UTC offset of a local time: the one written with it, else the one the header declares, else that of
        `zone` (the place the time belongs to), else the case's. None if the document declares several and the text
        says which to none."""
        own = zones_in(text, self.places, when)
        if len(own) == 1:
            return next(iter(own))
        declared = self.declared if len(self.declared) < 2 else declared_zones(self.lines, self.places, when)
        if len(declared) == 1:
            return next(iter(declared))
        return None if own or declared else offset_at(zone or self.zone, when)

    def zones(self, text: str) -> list[str]:
        """Time zones of the places of the case a text names, in the order it names them."""
        doc = f" {norm_name(text)} "
        at = sorted((i, -len(k), zone) for name, zone in self.places.items() if len(k := norm_name(name)) >= 3 and (i := doc.find(f" {k} ")) >= 0)
        return [zone for _, _, zone in at]

    def zone_named(self, text: str) -> str | None:
        """The time zone of the places a text names, as an offset or a region; None if it names none or several."""
        return next(iter(found)) if len(found := set(self.zones(text))) == 1 else None

    @property
    def local_zone(self) -> str | None:
        """The time zone of the place this document belongs to: a hotel, a door and a reception desk write the time of
        their own clock. By the first line at the top that names a place of the case (source_values.place_zones)."""
        return next((self.zone_named(ln) for ln in [x for x in self.lines[:HEADER_LINES] if x.strip()][:PLACE_LINES] if self.zones(ln)), None)

    def stamp(self, text: str, near: str = "", day: str | None = None, zone: str | None = None) -> tuple[str, int] | None:
        """(ISO time, precision in minutes) of a date and time a text gives: '12.03.2026 15:31', '2 April 2026, 17:40',
        '2026-06-09T13:52:10Z'. Only a date: precision 720. `day`: the date when the text has only a time;
        `near`: text that may say the time zone; `zone`: the one of the place, if neither says it."""
        if m := _ISO.search(text):
            clock = m.group(2) if len(m.group(2)) == 8 else m.group(2) + ":00"
            when = f"{m.group(1)}T{clock}"
            z = m.group(3)
            off = "+00:00" if z == "Z" else f"{z[:3]}:{z[-2:]}" if z else self.offset(text + "\n" + near, when, zone)
            return (when + off, 0) if off and _valid(when) else None
        if m := _BASIC.search(text):
            when = f"{m.group(1)}-{m.group(2)}-{m.group(3)}T{m.group(4)}:{m.group(5)}:{m.group(6) or '00'}"
            off = "+00:00" if m.group(7) else self.offset(text + "\n" + near, when, zone)
            return (when + off, 0) if off and _valid(when) else None
        dates = sorted(d for d in dated(text) if d[2] and d[3])
        clock = _clock("".join(c if not any(a <= i < b for a, b, *_ in dates) else "\0" for i, c in enumerate(text)), alone=not dates)
        if dates:                                       # the date nearest before the time, else the first one
            first = _TIME.search(text)
            _, _, y, mo, d = next((x for x in reversed(dates) if first and x[1] <= first.start()), dates[0])
            day = f"{y:04d}-{mo:02d}-{d:02d}"
        if day is None:
            return None
        if clock is None:
            return (day, 720) if dates else None
        when = f"{day}T{clock}"
        off = self.offset(text + "\n" + near, when, zone)
        return (when + off, 0) if off else None

    def day_of_document(self, before: int | None = None) -> str | None:
        """The one day a log is about: its 'Date' field, else the only date of the header that is not the day it was
        printed, else the date in the file name."""
        for rec in self.layout.records:
            p = next((p for p in rec.pairs if p.field == "date" and (before is None or p.line < before)), None)
            if p and len(days := {d for d in dates_in(p.value) if d[0] and d[1]}) == 1:
                self.day_line = p.line
                return "%04d-%02d-%02d" % next(iter(days))
        days = set()
        for n, ln in self.head(before):
            for part in re.split(r"\s{3,}|\|", ln):
                if not _PRINTED.search(part) and (found := {d for d in dates_in(part) if d[0] and d[1]}):
                    days |= found
                    self.day_line = n
        if not days:
            days = {d for d in dates_in(self.doc_id.replace("_", " ")) if d[0] and d[1]}
        return "%04d-%02d-%02d" % next(iter(days)) if len(days) == 1 else None

    def currency(self, line: int, *texts: str) -> str | None:
        """The one currency of an amount: written with it or in its column title, else the one the document gives."""
        for t in texts:
            if len(own := currencies_in(t)) == 1:
                return next(iter(own))
        found = line_currencies(self.lines, line - 1)
        return next(iter(found)) if len(found) == 1 else None

    # --- facts ---
    def quote(self, line: int) -> str:
        return self.lines[line - 1].strip()

    def relation(self, rel: str, a: str | None, b: str | None, line: int, /, **props) -> None:
        if a and b and a != b:
            self.relations.setdefault((rel, a, b), {"type": rel, "from": a, "to": b, "quote": self.quote(line), "line": line,
                                                     "props": {k: v for k, v in props.items() if v not in (None, "")}})

    def event(self, kind: str, line: int, at: tuple[str, int] | None, parts: list[tuple[str | None, str]] = (), **fields) -> dict | None:
        if at is None:
            return None
        seen, who = set(), []
        for eid, role in parts:
            if eid and (eid, role) not in seen:
                seen.add((eid, role))
                who.append({"id": eid, "role": role})
        ev = {"kind": kind, "at": at[0], "precision_min": at[1], "basis": "record", "participants": who, "summary": "",
              "line": line, "quote": self.quote(line), **{k: v for k, v in fields.items() if v not in (None, "", [])}}
        self.events.append(ev)
        return ev

    def hold(self, kind: str, line: int, reason: str) -> None:
        self.held.append({"kind": kind, "line": line, "quote": self.quote(line), "reason": reason})

    def done(self, *numbers) -> None:
        for n in numbers:
            self.read.update(n if isinstance(n, (set, list, tuple, range)) else [n])

    def is_a(self, kind: str) -> None:
        if self.doc_type == "other":
            self.doc_type = kind
        if kind not in self.kinds:
            self.kinds.append(kind)

    def unread(self) -> list[tuple[int, str]]:
        """Lines with words that no template took."""
        return [(n, ln) for n, ln in enumerate(self.lines, 1) if n not in self.read and not RULER.fullmatch(ln) and re.search(r"[^\W\d_]{2}", ln)]

    def raw(self) -> dict:
        title = self.title or next((re.sub(r"^[\s=#*|-]+|[\s=#*|-]+$", "", ln) for ln in self.lines if re.search(r"[^\W\d_]{3}", ln)), self.doc_id)
        return {"doc_type": self.doc_type, "title": re.split(r"\s{3,}|\s\|\s", title)[0][:120], "entities": list(self.entities.values()),
                "relations": list(self.relations.values()), "events": self.events, "held": self.held}


def _place_names(names: list[str]) -> list[str]:
    """The names a document may use for a place of the list: as given, without what stands in brackets, and each part
    of 'Notary office of T. Mamytov, 31 Datka Street' that has at least two words."""
    out = []
    for n in filter(None, names):
        short = re.sub(r"\s*\([^()]*\)", "", n).strip()
        out += [n, short, *(p.strip() for p in short.split(",") if len(p.split()) >= 2)]
    return list(dict.fromkeys(out))


def _valid(when: str) -> bool:
    try:
        datetime.fromisoformat(when)
        return True
    except ValueError:
        return False


def _clock(text: str, alone: bool = False) -> str | None:
    m = _TIME.search(text) or (_TIME_DOT.match(text) if alone else None)
    if not m:
        return None
    h, mi, s = int(m.group(1)), m.group(2), m.group(3) or "00"
    half = m.group(4).lower() if m.re is _TIME and m.group(4) else None
    if half and h <= 12:
        h = h % 12 + (12 if half == "p" else 0)
    return f"{h:02d}:{mi}:{s}"


_FORM_WORD = "|".join(sorted({f for f in _FORMS} | {"ооо", "осоо", "оао", "зао", "пао", "ао", "тоо", "ип", "мчж", "аж", "mchj", "fz-llc", "l.l.c", "ltd", "limited"}, key=len, reverse=True))
_NAME_WORD = r"(?:[A-ZА-ЯЁЎҚҒҲ0-9][\w'’ʻʼ&.-]*|&|and|of|the|и)"
_QUOTED_COMPANY = re.compile(rf"(?<!\w)(?:{_FORM_WORD})\.?\s*[«\"“„]([^»\"”“\n]{{2,60}})[»\"”“]", re.I)
_AFTER = re.compile(rf"(?<!\w)((?:{_NAME_WORD}\s+){{1,6}},?\s*(?i:{_FORM_WORD}))(?!\w)")


def companies_in(text: str) -> list[str]:
    """Company names with a legal form that a text names: 'Tulpar Medservice LLC', 'ОсОО «Тулпар»', '"Kestrel" MChJ'."""
    text = short_form(text)
    out = [(m.start(), m.group(0)) for m in _QUOTED_COMPANY.finditer(text)]
    out += [(m.start(), m.group(0)) for m in re.finditer(rf"[«\"“„]([^»\"”“\n]{{2,60}})[»\"”“]\s*(?:{_FORM_WORD})(?!\w)", text, re.I)]
    for m in _AFTER.finditer(text):
        form = re.search(r"[\w.-]+$", m.group(1)).group(0)
        if norm_name(form).replace(" ", "") in _WORDLIKE and not (form.isupper() or form[0].isupper() and form.rstrip(".").lower() in ("inc", "corp", "spa")):
            continue
        name = re.sub(r"^(?:(?:The|A|An|Between|And|By|From|To|For|With|Of|In|At|Buyer|Supplier|Client|Vendor)\s+)+", "", m.group(1))
        if len(name.split()) > 1:
            out.append((m.end() - len(name), name))
    return [n for _, n in sorted(dict(out).items())]


__all__ = ["Reading", "account_in", "amount_in", "companies_in", "is_person_like", "split_person", "surely_person", "title_key"]
