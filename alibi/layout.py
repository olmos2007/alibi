# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""The layout of a document, read by code: tables and records written as 'Name: value' lines (D44).

Records are printed by programs: a bank statement, a door log, a list of approvals. Their layout says what
each value is, so reading it needs no model. This module finds the layout and names the fields; it does not
decide what happened (record_reader.py does) and it never fills in a value that is not there.

- tables: columns cut by '|', ';', tabs or commas, or aligned with spaces. A row may go on over the next
  lines (an account under the name of its holder);
- records: lines 'Payee ........ X', 'Account holder : Y', 'Guest   Z', grouped between blank lines. A name
  that comes again starts a new record;
- field_of(): what a column title or a field name means, in English, Russian and Uzbek."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field

MAX_COLUMNS = 40
RULER = re.compile(r"[\s\-+=|:_*─━═]*")


# --- what a title means ---
# canonical name -> the titles it has, as regular expressions on title_key() of the text
_FIELDS = {
    "datetime": r"timestamp|time ?stamp|date ?time|date and time|ts(?: utc)?|event time|logged at|when|created(?: at)?|"
                r"(?:session |log ?in |connection )?start(?:ed)?(?: at| time)?|log ?in time|connected(?: at)?|logged (?:in|on)(?: at)?|"
                r"дата и время|время события|начало(?: сеанса| сессии)?|время входа|sana va vaqt|sana vaqt|boshlanishi|boshlangan(?: vaqti)?",
    "ended": r"(?:session |log ?out |connection )?end(?:ed)?(?: at| time)?|log ?out time|disconnected(?: at)?|logged (?:out|off)(?: at)?|"
             r"окончание(?: сеанса| сессии)?|конец(?: сеанса)?|время выхода|tugashi|tugagan(?: vaqti)?",
    "date": r"date|day|(?:posting|value|booking|transaction|entry) date|дата(?: операции| проводки| события)?|день|sana|kun|operatsiya sanasi",
    "time": r"time|hour|время|час|vaqt|vaqti|soat",
    "approved_at": r"approved (?:at|on)|approval (?:time|date)|date approved|(?:дата|время) (?:утверждения|согласования|одобрения)|"
                   r"tasdiqlangan (?:sana|vaqt)|tasdiqlash (?:sanasi|vaqti)",
    "posted_at": r"posted (?:at|on)|(?:дата|время) проведения",
    "approver": r"approved by|approver|authori[sz]ed by|released by|утвердил[аи]?|утверждено|согласовал[аи]?|согласовано|одобрил[аи]?|"
                r"tasdiqladi|tasdiqlagan|tasdiqlovchi",
    "requester": r"requested by|requester|entered by|prepared by|initiated by|submitted by|raised by|created by|"
                 r"вн[её]с(?:ла)?|подготовил[аи]?|создал[аи]?|инициатор|запросил[аи]?|заявитель|kiritdi|kiritgan|tayyorladi|tayyorlagan|so rovchi|so radi",
    "poster": r"posted by|booked by|poster|пров[её]л|провела|o tkazgan|o tkazdi",
    "payee": r"payee|vendor|supplier|beneficiary|paid to|recipient|получатель(?: платежа)?|поставщик|oluvchi|yetkazib beruvchi|ta minotchi",
    "payer": r"payer|paid by|remitter|ordering customer|плательщик|отправитель|to lovchi|yuboruvchi",
    "payer_account": r"(?:payer|remitter|debit|from|sender)(?: s)? (?:account|iban)(?: no| number)?|account (?:of )?(?:the )?payer|сч[её]т (?:плательщика|отправителя)|to lovchi(?:ning)? hisob\w*(?: raqami)?",
    "counterparty": r"counterparty(?: and account| name)?|counter party|party|customer|покупатель|xaridor|контрагент(?: и сч[её]т)?|корреспондент|kontragent|qarshi tomon",
    "other_account": r"(?:counterparty|beneficiary|payee|recipient|credit|to)(?: s)? (?:account|iban)(?: no| number)?|account (?:of )?(?:the )?(?:payee|beneficiary)|"
                     r"сч[её]т (?:контрагента|получателя|корреспондента)|(?:kontragent|oluvchi)(?:ning)? hisob\w*(?: raqami)?",
    "account": r"account(?: (?:no|number))?|iban|acct|bank account|сч[её]т|(?:номер|№) сч[её]та|р с|hisob(?: raqami)?|hisobvaraq",
    "account_holder": r"account (?:holder|owner|name)|client|customer name|владелец сч[её]та|клиент|hisob egasi|mijoz",
    "debit": r"debit|withdrawals?|paid out|money out|дебет|расход|списан[оия]+|chiqim|debet",
    "credit": r"credit|deposits?|paid in|money in|кредит|приход|поступлени[ея]|зачислено|kirim|kredit",
    "amount": r"(?:net |gross |total )?amount|sum|value|сумма(?: платежа| операции)?|summa(?:si)?|miqdor(?:i)?",
    "currency": r"currency|ccy|cur|валюта(?: сч[её]та)?|valyuta",
    "reference": r"ref(?:erence)?(?: no)?|(?:seq|no|nr|id|№|n|номер|raqam|run id|je no|invoice|doc no|number|entry|row|п п|t r)",
    "card": r"card(?: no| id)?|badge(?: no| id)?|pass(?: no)?|(?:№ )?карт[аы]|пропуск|karta(?: raqami)?|ruxsatnoma",
    "person": r"(?:card |badge |pass )?holder|name|full ?name|person|employee(?: name)?|staff|visitor|driver|guest(?: name)?|passenger(?: name)?|"
              r"participant|фио|ф и о|фамилия(?: имя отчество)?|имя|сотрудник|работник|владелец карты|посетитель|водитель|гость|пассажир|"
              r"xodim|f i sh|f i o|ism(?:i)?|ismi sharifi|karta egasi|tashrif buyuruvchi|haydovchi|mehmon|yo lovchi",
    "user": r"user(?: ?name| id)?|log ?in|account name|operator|пользователь|уч[её]тная запись|логин|оператор|foydalanuvchi",
    "appeared": r"appeared in person|signed in person|applicant|явил(?:ся|ась|ись) лично|явивш[а-я]+ся|shaxsan kelgan|ariza beruvchi",
    "reader": r"reader|door|gate|turnstile|terminal|access point|checkpoint|entrance|считыватель|дверь|турникет|ворота|проходная|точка прохода|"
              r"eshik|turniket|darvoza|o quvchi qurilma",
    "direction": r"dir(?:ection)?|in ?/? ?out|movement|направление|вход ?/? ?выход|событие прохода|yo nalish|kirish ?/? ?chiqish|harakat",
    "action": r"action|event(?: type)?|operation|activity|act|действие|событие|операция|нотариальное действие|amal|hodisa",
    "device": r"host(?: ?name)?|workstation|computer|machine|device|asset|model(?: / hostname)?|model hostname|"
              r"устройство|рабочая станция|компьютер|оборудование|qurilma|kompyuter|jihoz",
    "device_type": r"type|device type|тип(?: устройства)?|turi",
    "serial": r"serial(?: (?:no|number))?|s n|серийный (?:номер|№)|seriya raqami",
    "assigned": r"assigned to|issued to|custodian|handed to|кому выдан[оаы]?|выдан[оаы]?(?: кому)?|закреплен[оаы]? за|получил[аи]?|ответственный|"
                r"kimga berilgan|berilgan|mas ul",
    "issued": r"issued(?: on)?|issue date|date of issue|handed out|дата выдачи|berilgan sana",
    "file": r"file(?: ?name)?|path|object|документ|файл|путь|fayl",
    "label": r"label|classification|sensitivity|гриф|классификация|maxfiylik",
    "title": r"title|position|job(?: title)?|post|role|должность|lavozim(?:i)?",
    "limit": r"(?:payment )?(?:approval |authori[sz]ation |signing )?limit(?: per payment| single payment)?|"
             r"лимит(?: (?:утверждения|согласования|подписи))?(?: платежей| платежа)?|(?:tasdiqlash |to lov )?limiti?",
    "kin": r"next of kin|emergency contact(?: \d)?|relative|spouse|близк(?:ий|ие) родственник(?:и)?|контактное лицо|родственник|yaqin qarindosh(?:i)?",
    "relation": r"relation(?:ship)?(?: \d)?|kinship|степень родства|родство|кем приходится|qarindoshlik(?: darajasi)?|kimi bo ladi",
    "location": r"location|geo ?ip|geo(?:location)?|site|place|premises|address|местонахождение|место(?:положение)?|адрес|объект|joy(?:i)?|manzil(?:i)?|obyekt",
    "vendor_id": r"vendor (?:id|no|code)|код поставщика",
    "registered_on": r"(?:date of )?(?:state )?registration(?: date)?|date of (?:state )?registration|incorporated(?: on)?|date of incorporation|"
                     r"registered on|дата (?:государственной )?регистрации|зарегистрирован[оа]?|ro yxatga olingan(?: sana(?:si)?)?|"
                     r"(?:davlat )?ro yxatidan o tgan(?: sana(?:si)?)?",
    "company": r"company(?: name)?|name of (?:the )?(?:company|(?:legal )?entity|organi[sz]ation|business)|legal name|(?:legal )?entity(?: name)?|employer|"
               r"наименование(?: организации| юридического лица)?|(?:полное|сокращ[её]нное) наименование|организация|работодатель|место работы|"
               r"компания|(?:to liq |korxona )?nomi|korxona|tashkilot(?: nomi)?|kompaniya|ish joyi|ish beruvchi",
    "reg_no": r"registration (?:number|no)|reg(?:istration)? (?:number|no)|(?:company|identification|tax|business)(?: id(?:entification)?)? (?:number|no|code)|tax id|tin|"
              r"licen[cs]e (?:no|number)|регистрационный номер|(?:идентификационный|налоговый) (?:номер|код)|инн|бин|огрн|окпо|stir|ro yxat raqami",
    "director": r"director(?:\(s\)| s)?|directors|managing director|general director|manager|ceo|генеральный директор|директор|руководитель|"
                r"rahbar(?:i)?|direktor(?:i)?|bosh direktor",
    "owner": r"(?:sole )?(?:founder|shareholder|participant)(?:\(s\)| s)?|founders|shareholders|(?:sole |beneficial )?owner(?:s|\(s\))?|member|(?:единственный )?учредител[ьи]|"
             r"(?:единственный )?участник(?:и)?|собственник(?:и)?|акционер(?:ы)?|владелец|(?:yagona )?ta sischi(?:si|lar|lari)?|muassis|egasi",
    "secretary": r"secretary|секретарь|kotib",
    "bank": r"bank|банк",
    "checkin": r"arriv(?:al|ed)|check(?:ed)?[ -]?in|date of arrival|заезд|прибытие|заселение|kelgan(?: vaqti| sanasi)?|joylashgan",
    "checkout": r"depart(?:ure|ed)|check(?:ed)?[ -]?out|date of departure|выезд|выбытие|ketgan(?: vaqti| sanasi)?|chiqib ketgan",
    "flight": r"flight(?: no| number)?|рейс|reys",
    "period": r"period|range|период|davr",
    "zone": r"time ?zone|log time zone|clock|times(?: shown)?|tz|часовой пояс|время|vaqt mintaqasi",
    "declarant": r"declarant|declared by|заявитель декларации|декларант|deklarant",
    "organisation": r"organi[sz]ation|company or organi[sz]ation|interest in|организация интереса",
    "text": r"details|description|purpose|text|remarks?|comment|note|narrative|memo|subject|назначение(?: платежа)?|описание|примечание|"
            r"комментарий|содержание|maqsad|izoh|tavsif",
    "returned": r"returned(?: on)?|return(?: date)?|date returned|возврат|возвращ[её]н[оа]?|дата возврата|qaytarilgan(?: sana)?|qaytarish sanasi",
    "status": r"status|state|состояние|статус|holat(?:i)?",
}
_FIELDS = {k: re.compile(v) for k, v in _FIELDS.items()}
# 'in' and 'out' name columns only next to each other (money in / money out of a statement)
_IN_OUT = {"in": "credit", "out": "debit"}


def title_key(s: str) -> str:
    """A title without case, punctuation and units: 'Approval limit, single payment (USD)' -> 'approval limit
    single payment usd'."""
    s = s.casefold().replace("ʻ", " ").replace("‘", " ").replace("’", " ").replace("'", " ").replace("`", " ")
    return re.sub(r"[^\w№/]+|_", " ", s).strip()


def field_of(title: str) -> str | None:
    """The canonical name of a column title or a field name, None if it is not a known one."""
    key = title_key(title)
    if not key or len(key) > 60:
        return None
    for name, pat in _FIELDS.items():
        if pat.fullmatch(key):
            return name
    # a currency or a unit after the title: 'amount usd', 'posted at (UZT)', 'Сумма, USD'
    short = re.sub(r"\s+(?:usd|eur|gbp|uzs|kzt|kgs|aed|try|rub|chf|utc|uzt|gst|msk|local|в валюте|so m|som)$", "", key)
    if short != key:
        return field_of(short)
    return None


# --- tables ---
@dataclass
class Row:
    line: int                                   # from 1
    cells: list[str]
    more: list[tuple[int, int, str]] = field(default_factory=list)     # (line, column, text) on the lines below

    def lines(self) -> list[int]:
        return [self.line] + [n for n, _, _ in self.more]


@dataclass
class Table:
    kind: str                                   # 'pipe', 'delimited', 'aligned'
    head: int                                   # line of the titles, 0 if there are none
    titles: list[str]
    rows: list[Row]
    fields: list[str | None] = field(default_factory=list)

    def __post_init__(self):
        if not self.fields:
            self.fields = name_columns(self.titles)

    def column(self, *names: str) -> int | None:
        """The first column with one of these meanings, in the order of the names."""
        return next((self.fields.index(n) for n in names if n in self.fields), None)

    def value(self, row: Row, *names: str) -> str:
        """The cell of that column with its continuation lines."""
        i = self.column(*names)
        return self.cell(row, i) if i is not None else ""

    @staticmethod
    def cell(row: Row, i: int) -> str:
        parts = [row.cells[i] if i < len(row.cells) else ""] + [t for _, c, t in row.more if c == i]
        return " ".join(p for p in parts if p).strip()


def name_columns(titles: list[str]) -> list[str | None]:
    """The meaning of each column. Of two columns with one meaning the first keeps it, the second gets a
    number ('kin', 'kin_2'), so a value is never read from the wrong one unnoticed."""
    keys = [title_key(t) for t in titles]
    out, seen = [], {}
    for k, t in zip(keys, titles):
        name = _IN_OUT[k] if k in _IN_OUT and {"in", "out"} <= set(keys) else field_of(t)
        if name:
            seen[name] = seen.get(name, 0) + 1
            name = name if seen[name] == 1 else f"{name}_{seen[name]}"
        out.append(name)
    return out


def _tokens(line: str) -> list[tuple[int, int, str]]:
    """Texts of a line separated by two or more spaces (or a tab): (start, end, text)."""
    line = line.expandtabs(8)
    return [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"\S+(?: \S+)*", line)]


def _assign(tokens: list[tuple[int, int, str]], cols: list[tuple[int, int]]) -> list[int]:
    """A column for each token, left to right, each column once, with the least distance: amounts are
    right-aligned under their title, names are left-aligned, and a long name can run under the next title."""
    n, m = len(tokens), len(cols)
    far = float("inf")

    def cost(t, c):
        gap = max(0, max(t[0], c[0]) - min(t[1], c[1]))
        return (gap * 10 + 5 if gap else 0) + min(abs(t[0] - c[0]), abs(t[1] - c[1])) / 10

    best = [[far] * (m + 1) for _ in range(n + 1)]
    take = [[False] * (m + 1) for _ in range(n + 1)]
    best[0] = [0.0] * (m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            skip, use = best[i][j - 1], best[i - 1][j - 1] + cost(tokens[i - 1], cols[j - 1])
            best[i][j], take[i][j] = (use, True) if use < skip else (skip, False)
    out, i, j = [0] * n, n, m
    while i and j:
        if take[i][j]:
            out[i - 1], i = j - 1, i - 1
        j -= 1
    return out


_STAMP = re.compile(r"^\W{0,2}(?:\d{1,4}[./-]\d{1,2}(?:[./-]\d{1,4})?|\d{1,2}[- ]?[^\W\d_]{3,9}\.?[- ]?\d{2,4}|\d{1,2}:\d{2})")


def _looks_like_titles(cells: list[str], known: int) -> bool:
    """Titles: short texts without dates and amounts, at least `known` of them with a known meaning."""
    filled = [c for c in cells if c.strip()]
    if len(filled) < 2 or len(filled) > MAX_COLUMNS or any(len(c) > 60 for c in filled):
        return False
    if any(_STAMP.match(c) or re.search(r"\d{3}", c) for c in filled):
        return False
    fields = [f for f in name_columns(filled) if f]
    return len(set(fields)) >= known


def _aligned_table(lines: list[str], i: int) -> tuple[Table, int] | None:
    heads = _tokens(lines[i])
    titles = [t for _, _, t in heads]
    if not _looks_like_titles(titles, 2):
        return None
    cols = [(s, e) for s, e, _ in heads]
    fields = name_columns(titles)
    stamped = next((k for k, f in enumerate(fields) if f in ("date", "datetime", "time")), None)
    rows: list[Row] = []
    j, last = i + 1, i
    while j < len(lines):
        raw = lines[j]
        if not raw.strip():
            # one blank line may separate the titles from the rows or groups of rows; text after it ends the table
            k = j + 1
            if k < len(lines) and len(_tokens(lines[k])) >= max(2, len(cols) // 2) and _fits(lines[k], cols, stamped):
                j = k
                continue
            break
        if RULER.fullmatch(raw):
            if rows:
                break
            j += 1
            continue
        tokens = _tokens(raw)
        if rows and tokens[0][0] > cols[0][1] + 1 and not _fits(raw, cols, stamped):
            # indented under the row above: a continuation of its cells
            where = _nearest(tokens, cols)
            if where is None:
                break
            rows[-1].more += [(j + 1, c, t) for c, (_, _, t) in zip(where, tokens)]
        elif _fits(raw, cols, stamped):
            cells = [""] * len(cols)
            if len(tokens) > len(cols):
                extra = tokens[len(cols) - 1:]
                tokens = tokens[:len(cols) - 1] + [(extra[0][0], extra[-1][1], " ".join(t for _, _, t in extra))]
            for c, (_, _, t) in zip(_assign(tokens, cols), tokens):
                cells[c] = t
            rows.append(Row(j + 1, cells))
        else:
            break
        last = j
        j += 1
    return (Table("aligned", i + 1, titles, rows, fields), last) if rows else None


def _nearest(tokens, cols) -> list[int] | None:
    """Columns of a continuation line: each text under the title it starts at or overlaps most."""
    out = []
    for s, e, _ in tokens:
        under = [k for k, (cs, ce) in enumerate(cols) if s < ce and e > cs]
        k = min(under or range(len(cols)), key=lambda c: abs(cols[c][0] - s))
        if not under and abs(cols[k][0] - s) > 12:
            return None
        out.append(k)
    return out


def _fits(raw: str, cols, stamped: int | None) -> bool:
    """Is this line a row of the table? With a date or time column, the cell there must be one."""
    tokens = _tokens(raw)
    if not tokens or tokens[0][0] > cols[0][1] + 1:
        return False
    if stamped is None:
        return len(tokens) >= max(2, (len(cols) + 1) // 2)
    if len(tokens) < 2:
        return False
    where = _assign(tokens[:len(cols)], cols)
    at = next((t for c, (_, _, t) in zip(where, tokens) if c == stamped), "")
    return bool(_STAMP.match(at))


def _split(line: str, delimiter: str) -> list[str] | None:
    if delimiter == "|":
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else [c.strip() for c in line.split("|")]
        return cells
    try:
        return [c.strip() for c in next(csv.reader([line], delimiter=delimiter, strict=True))]
    except (csv.Error, StopIteration):
        return None


def _delimited_table(lines: list[str], i: int) -> tuple[Table, int] | None:
    for delimiter, least in (("|", 2), (";", 2), ("\t", 2), (",", 3)):
        if lines[i].count(delimiter) < least - 1:
            continue
        start = re.sub(r"^\s*#+\s*(?:fields?|columns?|поля|столбцы)\s*:\s*", "", lines[i], flags=re.I)
        cells = _split(start, delimiter)
        if not cells or len(cells) < least or len(cells) > MAX_COLUMNS:
            continue
        titled = _looks_like_titles(cells, 2) and not (delimiter == "," and len([f for f in name_columns(cells) if f]) < 3)
        if not titled and delimiter != "|":
            continue
        rows, j, last = [], i + 1 if titled else i, i
        while j < len(lines):
            raw = lines[j]
            if not raw.strip():
                if rows or not titled:
                    break
                j += 1
                continue
            if RULER.fullmatch(raw) and not raw.strip(" |"):
                break
            if RULER.fullmatch(raw):
                j += 1
                continue
            got = _split(raw, delimiter)
            if got is None or raw.count(delimiter) < least - 1 or (titled and len(got) != len(cells)) \
                    or (not titled and len(got) != len(cells)):
                break
            rows.append(Row(j + 1, got))
            last = j
            j += 1
        if titled and rows:
            return Table("pipe" if delimiter == "|" else "delimited", i + 1, cells, rows), last
        if not titled and len(rows) >= 2 and sum(bool(_STAMP.match(r.cells[0])) for r in rows) == len(rows):
            return Table("pipe", 0, [""] * len(cells), rows, [None] * len(cells)), last
    return None


_LOGIN_CELL = re.compile(r"(?:[A-Za-z][\w-]*\\)?[a-z][a-z0-9]*[._-]?[a-z0-9]+")


def name_by_content(t: Table, kinds: dict[str, "callable"]) -> Table:
    """An untitled table with its columns named by what their cells hold: `kinds`: name -> test of a cell."""
    fields: list[str | None] = []
    for i in range(len(t.titles)):
        cells = [c for r in t.rows if (c := t.cell(r, i)) and not re.fullmatch(r"[-–—.\s]*", c)]
        name = next((k for k, test in kinds.items() if k not in fields and cells and sum(bool(test(c)) for c in cells) * 3 >= 2 * len(cells)), None)
        fields.append(name)
    return Table(t.kind, t.head, t.titles, t.rows, fields)


def tables(lines: list[str]) -> list[Table]:
    """Every table of the document, in order. A line belongs to one table at most."""
    out, i = [], 0
    while i < len(lines):
        found = None
        if lines[i].strip() and not RULER.fullmatch(lines[i]):
            found = _delimited_table(lines, i) or _aligned_table(lines, i)
        if found:
            out.append(found[0])
            i = found[1] + 1
        else:
            i += 1
    return out


# --- records of 'Name: value' lines ---
@dataclass
class Pair:
    line: int                                   # from 1
    key: str
    value: str
    field: str | None
    last: int = 0                               # the last line of the value, if it goes on


@dataclass
class Record:
    first: int                                  # lines from 1, both included; the title belongs to the record
    last: int
    title: str
    pairs: list[Pair]

    def get(self, *names: str) -> Pair | None:
        return next((p for n in names for p in self.pairs if p.field == n), None)

    def all(self, *names: str) -> list[Pair]:
        return [p for p in self.pairs if p.field in names]


_KEY = r"[^\W\d_](?:[^:|=.;()]|(?<=\w)\.(?=\s+[\w.])){0,44}?\.?"      # 'Licence No.', 'Reg. number'
# between name and value: dots, ' . ', '=' or a colon that is not part of a time, an offset or a path
_PAIR = re.compile(rf"^\s*({_KEY}(?:\([^)]*\))?)\s*(?:\.{{2,}}\s*:?|\s\.\s|(?<!\d):(?![\\/])|(?<=\d):(?=\s)|=(?!=))\s*(\S.*)$")
# 'EB: question' is a dialogue, not a field: one or two capitals, or the words for question and answer
_SPEAKER = re.compile(r"^(?:[A-ZА-ЯЁ]{1,2}|q|a|question|answer|в|о|вопрос|ответ|savol|javob|s|j)$", re.I)


def pairs_in(line: str, n: int) -> list[Pair]:
    """The fields a line states: 'Account : X   Currency: USD' has two, 'Client     X' one (known names only
    when nothing but spaces stands between the name and the value)."""
    if "|" in line or re.match(r"^\s*[#*]{0,3}\s*\d{1,4}[./:-]\d", line):
        return []
    line = re.sub(r"^(\s*)\d{1,2}[.)]\s+(?=[^\W\d_])", r"\1", line)       # '4. Sole founder: ...' of a numbered extract
    tokens = [t for _, _, t in _tokens(line)]
    out, i = [], 0
    while i < len(tokens):
        m = _PAIR.match(tokens[i])
        if m is None and i + 1 < len(tokens):
            m = _PAIR.match(tokens[i] + " " + tokens[i + 1]) if re.match(r"^(?:\.{2,}|[:=.])(?:\s|$)", tokens[i + 1]) \
                or re.search(r"(?:\.{2,}|[:=])$", tokens[i]) else None
            if m:
                i += 1
        if m:
            key, value = m.group(1).strip(), m.group(2).strip()
            if not _SPEAKER.match(key) and len(key.split()) <= 6:
                out.append(Pair(n, key, value, field_of(key), n))
        elif field_of(tokens[i]) and i + 1 < len(tokens) and not field_of(tokens[i + 1]):
            out.append(Pair(n, tokens[i], tokens[i + 1], field_of(tokens[i]), n))
            i += 1
        elif out:
            out[-1].value += "  " + tokens[i]
        i += 1
    for p in out:
        if re.fullmatch(r"[:=.\s]*", p.value):          # 'Approved by  :' is an empty field
            p.value = ""
    return out


def records(lines: list[str], skip: set[int] = frozenset()) -> list[Record]:
    """Groups of 'Name: value' lines. `skip`: lines (from 1) that belong to a table."""
    out: list[Record] = []
    cur: Record | None = None
    title = (0, "")
    indent = 0

    def close():
        nonlocal cur
        if cur and len(cur.pairs) >= 2:
            out.append(cur)
        cur = None

    for n, raw in enumerate(lines, 1):
        if not raw.strip() or n in skip or RULER.fullmatch(raw):
            close()
            title = (0, "")
            continue
        found = pairs_in(raw, n)
        if found:
            keys = {title_key(p.key) for p in cur.pairs} if cur else set()
            if cur and any(title_key(p.key) in keys and p.field not in ("owner", "director") for p in found):
                close()
            if cur is None:
                cur = Record(title[0] or n, n, title[1], [])
            cur.pairs += found
            cur.last, title = n, (0, "")
            indent = len(raw) - len(raw.lstrip())
        elif cur and len(raw) - len(raw.lstrip()) > indent + 3:
            last = cur.pairs[-1]                    # an indented line under a field continues its value
            last.value, last.last, cur.last = last.value + " " + raw.strip(), n, n
        elif cur:
            close()                                 # a line of text: the title of the next record, or prose
            title = (n, raw.strip())
        else:
            title = (n, raw.strip())
    close()
    return out


class DocLayout:
    """The layout of one document, found on first use."""

    def __init__(self, lines: list[str]):
        self.lines, self._tables, self._records, self._rows, self._at = lines, None, None, None, None

    @property
    def tables(self) -> list[Table]:
        if self._tables is None:
            self._tables = tables(self.lines)
        return self._tables

    @property
    def rows(self) -> dict[int, tuple[Table, Row]]:
        """line (from 1) -> the table and the row it belongs to."""
        if self._rows is None:
            self._rows = {n: (t, r) for t in self.tables for r in t.rows for n in r.lines()}
        return self._rows

    @property
    def records(self) -> list[Record]:
        if self._records is None:
            self._records = records(self.lines, set(self.rows) | {t.head for t in self.tables})
        return self._records

    def record_at(self, line: int) -> Record | None:
        """The record of 'Name: value' lines a line (from 1) belongs to."""
        if self._at is None:
            self._at = {n: r for r in reversed(self.records) for n in range(r.first, r.last + 1)}
        return self._at.get(line)
