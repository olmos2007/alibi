# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Records read by code, not by a model (D45): door logs, statements of account, approvals, journals, system and
VPN logs, staff and equipment lists, company registers, hotel and flight records, visitor books, declarations of
interest, chats, calendars, contracts.

A record is printed by a program or written into a form, so its layout says what each value is. A template takes
a table or a block of fields only if the columns it needs are there (layout.py names them in English, Russian
and Uzbek); what no template takes is listed for a person (unread.py). A row that is clearly of
a kind but lacks something the rules need is held with the reason, not completed.

Each template is a function (table or reading) -> taken or not. They return facts as the document writes them;
who 'KARIMOVA D.' is, linking.py decides over the whole case."""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, timedelta

from .airports import airport_zones
from .extract import limit_value
from .inflect import from_genitive
from .layout import RULER, Pair, Record, Table, field_of, holds, movement, name_by_content, pairs_in, title_key
from .money_checks import acct_key, statement_header
from .names import company, norm_name
from .reading import EMPTY, Reading, account_in, amount_in, companies_in, is_person_like, short_form, split_person, surely_person
from .source_values import currencies_in, dated, dates_in, zones_in
from .spoken import clocks
from .who import unmarked

_INSIDE = re.compile(r"(?<!\w)(?:internal|interior|inner|office door|room|lab|floor|fl\d+|кабинет\w*|этаж\w*|внутренн\w*|серверн\w*|комнат\w*|ichki|xona\w*|qavat\w*)(?!\w)", re.I)
_MAIN = re.compile(r"(?<!\w)(?:main|building|public|front|street|gate|turnstile|entrance hall|lobby|only way|site entry|главн\w*|здани\w*|проходн\w*|турникет\w*|"
                   r"ворот\w*|asosiy|bino\w*|darvoza\w*|turniket\w*)(?!\w)", re.I)
_DENIED = re.compile(r"(?<!\w)(?:denied|refused|rejected|declined|invalid|failed|failure|отказ\w*|отклон[её]н\w*|неудач\w*|rad etil\w*)(?!\w)", re.I)
_NOT_DONE = re.compile(r"(?<!\w)(?:pending|draft|awaiting|cancel\w*|void(?:ed)?|withdrawn|on hold|not approved|в работе|ожида\w*|чернов\w*|отмен\w*|аннулир\w*|"
                       r"kutilmoqda|bekor qilin\w*)(?!\w)", re.I)
_REBOOKED = re.compile(r"(?<!\w)(?:revers(?:al|ed)|storno|suspense|orig(?:inal|\.)? value date|returned|refund|chargeback|correction|сторно|возврат платежа|"
                       r"невыяснен\w*|исправлен\w*|qaytaril\w*)(?!\w)", re.I)
_SHARE = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.,]\d+)?)\s*(?:%|percent|проц\w*|foiz)", re.I)
_KIN = re.compile(r"(?<!\w)(?:wife|husband|spouse|partner|brother|sister|son|daughter|mother|father|parent|cousin|uncle|aunt|nephew|niece|grand\w+|\w+-in-law|relative|"
                  r"жена|муж|супруг\w*|брат|сестра|сын|дочь|мать|отец|т[её]ща|тесть|свекровь|св[её]кор|зять|невестка|шурин|деверь|золовка|свояк|своячениц\w*|"
                  r"племянни\w*|дядя|т[её]тя|двоюродн\w*|внук|внучка|дед|бабушка|родственни\w*|"
                  r"rafiqasi|xotini|turmush o['’ʻʼ‘]rtog['’ʻʼ‘]i|eri|akasi|ukasi|opasi|singlisi|o['’ʻʼ‘]g['’ʻʼ‘]li|qizi|onasi|otasi|qaynisi|qayn\w+|kuyovi|kelini|"
                  r"jiyani|amakisi|tog['’ʻʼ‘]asi|xolasi|ammasi|qarindoshi|pochchasi|yangasi|bojasi)(?!\w)", re.I)
_IN_PERSON = re.compile(r"(?<!\w)(?:in person|personally|лично|shaxsan)(?!\w)", re.I)
DEVICE_KINDS = (("usb", r"usb|flash|thumb|memory stick|накопител\w*|флеш\w*|fleshka|fleshka\w*"), ("laptop", r"laptop|notebook|ноутбук\w*|noutbuk\w*"),
                ("workstation", r"workstation|desktop|computer|pc|рабоч\w+ станци\w+|компьютер\w*|ishchi stansiya\w*|kompyuter\w*"),
                ("phone", r"phone|smartphone|телефон\w*|смартфон\w*|telefon\w*"), ("disk", r"(?:external|portable) (?:disk|drive)|внешн\w+ диск\w*"))
HOSTNAME = re.compile(r"(?<![\w-])([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)(?![\w-])")
_WORDS = re.compile(r"[^\W\d_]{3}")


def device_kind(text: str) -> str | None:
    return next((k for k, pat in DEVICE_KINDS if re.search(rf"(?<!\w)(?:{pat})(?!\w)", text, re.I)), None)


def row_time(f: Reading, t: Table, r, *names: str, day: str | None = None, zone: str | None = None):
    """When a row happened: from the named columns, else its date and time columns, else its time on `day`.
    `zone`: that of the place the table belongs to, if neither the row nor the document says one."""
    def near(name):                             # 'Time (UTC+05:00)' says the zone once for the whole column
        return t.titles[t.column(name)] + " " + f.lines[r.line - 1]

    for n in names:
        if (v := t.value(r, n)) and (at := f.stamp(v, near(n), zone=zone)):
            return at
    if v := t.value(r, "datetime"):
        if at := f.stamp(v, near("datetime"), zone=zone):
            return at
    if d := t.value(r, "date"):
        at = f.stamp(d, near("date"), zone=zone)
        if at and at[1] and (clock := t.value(r, "time", "came", "checkin")):
            return f.stamp(clock, f.lines[r.line - 1], day=at[0][:10], zone=zone) or at
        return at
    if v := t.value(r, "time"):
        return f.stamp(v, near("time"), day=day, zone=zone)
    return None


def _took(f: Reading, t: Table, kind: str) -> bool:
    """The table is read. A row that gave no fact and was not held stays unread: a person sees it if it may hold one
    (unread.py)."""
    f.is_a(kind)
    gave = {x["line"] for x in [*f.events, *f.held, *f.relations.values()]}
    f.done(t.head or t.rows[0].line, [n for r in t.rows if gave & set(r.lines()) for n in r.lines()], next((n for n, ln in enumerate(f.lines, 1) if ln.strip()), 1))
    _dated(f)
    return True


def _dated(f: Reading) -> None:
    """The line that gives the day of the whole document is read, unless it also gives a time of day."""
    if f.day_line and not clocks(f.lines[f.day_line - 1]):
        f.done(f.day_line)


# --- doors ---
def _legend(f: Reading, codes: set[str], skip: set[int]) -> dict[str, str]:
    """What the document says about its readers: 'K5-A = entry reader, K5-B = exit reader',
    'MAIN-TURNSTILE-1/2 = building entrance/exit'."""
    out = {}
    for n, ln in enumerate(f.lines, 1):
        if n in skip:
            continue
        full = re.sub(r"(\S*?)(\d+)/(\d+)(?![\d/])", lambda m: f"{m.group(1)}{m.group(2)} {m.group(1)}{m.group(3)}", ln)
        places = sorted((m.start(), m.end(), c) for c in codes for m in re.finditer(rf"(?<![\w-]){re.escape(c)}(?![\w-])", full))
        for i, (_, end, code) in enumerate(places):
            j = i + 1                       # 'X-1 X-2 = entrance': what follows the last of the codes is said of all
            while j < len(places) and re.fullmatch(r"[\s,/&]*(?:and|и|va)?[\s,/&]*", full[places[j - 1][1]:places[j][0]]):
                j += 1
            said = full[places[j - 1][1]:places[j][0] if j < len(places) else len(full)]
            if re.match(r"\s*(?:=|:|\(|[-–—]\s|is\b|это\b)", said) and code not in out:
                out[code] = said.strip(" =:-–—,;")
                f.done(n)
    return out


# 'Вход в систему', 'File opened': what a computer records, not a door
_COMPUTER = re.compile(r"(?<!\w)(?:log[ _-]?(?:on|in|off|out)\w*|logged|usb|files?|workstation|computer|session|system|removable|4624|4634|4647|4663|6416|компьютер\w*|систем\w+|сеанс\w*|файл\w*|"
                       r"уч[её]тн\w+ запис\w+|съ[её]мн\w*|kompyuter\w*|tizim\w*|fayl\w*|seans\w*)(?!\w)", re.I)


def _heading(f: Reading, line: int) -> str | None:
    """The one person the lines right above a table or a group of rows name: 'Employee: Rahimov Sanjar'."""
    found = None
    for n in range(line - 1, max(0, line - 5), -1):
        ln = f.lines[n - 1]
        if n in f.layout.rows or _CLOCKED.match(ln):
            break
        named = next((p.value for p in pairs_in(ln, n) if p.field in ("person", "user", "card")), ln if not re.search(r"\d", ln) else "")
        if named and (surely_person(split_person(named)[0]) or named is not ln and is_person_like(split_person(named)[0])):
            found = f.person(named)
            f.done(n)
            break
    return found


_CLOCKED = re.compile(r"^\s*\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?(?:\s*[-–—]\s*|\s+)(?!\d{1,2}:\d{2})(\S.*)$")


def clocked_lines(f: Reading) -> list[tuple[int, str, str]]:
    """(line, date and time, the rest) of the lines that begin with a time of day alone. Their day stands in a line
    above them, or is the one day of the document."""
    out, day, of_all = [], None, None
    for n, ln in enumerate(f.lines, 1):
        if n in f.read or n in f.layout.rows or not ln.strip():
            continue
        if m := _CLOCKED.match(ln):
            of_all = of_all or day or f.day_of_document()
            if day or of_all:
                out.append((n, f"{day or of_all} {m.group(1)}", m.group(2)))
        elif not clocks(ln) and (at := f.stamp(ln)) and len(dates_in(ln)) == 1:
            day = at[0][:10]
    return out


def _moving(t: Table, skip: set) -> int | None:
    """The column whose cells say in or out under an unusual title: 'Устройство' with 'Турникет 1 (вход)'."""
    for i in range(len(t.titles)):
        cells = [c for r in t.rows if (c := t.cell(r, i))]
        if i not in skip and len(cells) * 2 > len(t.rows) and not any(_COMPUTER.search(c) for c in cells) and sum(movement(c) is not None for c in cells) * 3 >= 2 * len(cells):
            return i
    return None


def door_log(t: Table, f: Reading) -> bool:
    who, reader, direction = t.column("person", "user"), t.column("reader"), t.column("direction", "action")
    if t.column("time", "datetime", "date") is None or t.column("amount", "payee", "checkin", "flight") is not None:
        return False
    if direction is None and (reader is None or not any(movement(t.cell(r, reader).replace("-", " ").replace("_", " ")) for r in t.rows)):
        other = _moving(t, {i for i in (who, t.column("time"), t.column("datetime"), t.column("date"), reader) if i is not None})
        direction = other if other is not None and (reader is not None or _DOORS.search(" ".join([*(ln for _, ln in f.head(t.head)), *t.titles, *(t.cell(r, other) for r in t.rows[:3]), f.doc_id.replace("_", " ")]))) else direction
    above = None
    if who is None and (reader is not None or direction is not None and {movement(t.cell(r, direction)) for r in t.rows} - {None}):
        above = _heading(f, t.head or t.rows[0].line)
    if who is None and above is None:
        return False
    moves = {movement(t.cell(r, direction)) for r in t.rows} - {None} if direction is not None else set()
    if reader is None and (not moves or any(_COMPUTER.search(t.cell(r, direction)) for r in t.rows)):
        return False
    rows = {n for r in t.rows for n in r.lines()}
    said = _legend(f, {t.cell(r, reader) for r in t.rows if t.cell(r, reader)}, rows) if reader is not None else {}
    day, place, zone = f.day_of_document(t.head), f.doc_place(t.head), f.local_zone
    for r in t.rows:
        code = t.cell(r, reader) if reader is not None else ""
        full = said.get(code, "")
        about = re.sub(r"\([^()]*\)", " ", full) if _WORDS.search(re.sub(r"\([^()]*\)", " ", full)) else full
        inside = bool(_INSIDE.search(about or code)) and not _MAIN.search(about or code)
        move = (movement(t.cell(r, direction)) if direction is not None else None) or movement(about) or movement(code.replace("-", " ").replace("_", " "))
        person, at = f.person(t.cell(r, who)) if who is not None else above, row_time(f, t, r, day=day, zone=zone)
        kind = "BADGE_DOOR" if inside else {"in": "BADGE_IN", "out": "BADGE_OUT"}.get(move, "BADGE_IN")
        if any(_DENIED.search(c) for c in r.cells):
            f.hold(kind, r.line, "the reader refused the card: this does not show that the person went in or out")
        elif person is None:
            f.hold(kind, r.line, "the row names no person")
        elif at is None or at[1]:
            f.hold(kind, r.line, "the document gives no single date for this row" if at is None else "the row has no time")
        elif move is None and not inside:
            f.hold(kind, r.line, "the log does not say whether this is an entry or an exit")
        else:
            f.event(kind, r.line, at, [(person, "holder")], location=f.place(t.value(r, "location")) or place)
    return _took(f, t, "access_log")


_TIME_IN = re.compile(r"(?:(?:time|first|clock|came|date) )?(?:in|entry|arriv(?:al|ed))(?: time)?|(?:время )?(?:входа?|прихода?|прибытия?)|(?:kirish|kelish)(?: vaqti)?|kirgan|kelgan")
_TIME_OUT = re.compile(r"(?:(?:time|last|clock|date) )?(?:out|exit|left|leav(?:e|ing)|depart(?:ure|ed))(?: time)?|(?:время )?(?:выхода?|ухода?|убытия?)|(?:chiqish|ketish)(?: vaqti)?|chiqqan|ketgan")


# whom a visitor came to see; by title_key(), so without marks
_TO_SEE = re.compile(r"(?:here |came |wishes )?to (?:see|visit|whom)|(?:for )?whom|host(?: name| employee)?|visiting|(?:person|employee|staff member) (?:visited|to (?:see|visit))|"
                     r"к кому(?: прибыл\w*| идет)?|кого посещает|(?:принимающ\w+|посещаем\w+)(?: лицо| сотрудник)?|kimga|kimning oldiga|kim(?:ni|ga) (?:kelgan|kirgan|ko rgani)")


def _seen(f: Reading, t: Table, r, *taken) -> list[tuple[str | None, str]]:
    """The person a visitors' book says the visitor came to. That they met it does not prove, so the host is mentioned, not present."""
    i = next((i for i, x in enumerate(t.titles) if i not in taken and _TO_SEE.fullmatch(title_key(x))), None)
    return [(f.person(t.cell(r, i)), "mentioned")] if i is not None else []


_FIRST_LAST = re.compile(r"(?<!\w)(?:first|last|перв\w*|последн\w*|birinchi|oxirgi)(?!\w)", re.I)


def timesheet(t: Table, f: Reading) -> bool:
    """One row per stay: 'Employee | In | Out'. From a turnstile it is a door log, from a reception desk a visitors' book.
    A row per day ('First in | Last out') does not say that the person stayed inside all the time between."""
    who = t.column("person", "user", "appeared")
    keys = [title_key(x) for x in t.titles]
    a, b = t.column("came"), t.column("went")
    a = a if a is not None else next((i for i, k in enumerate(keys) if _TIME_IN.fullmatch(k)), None)
    b = b if b is not None else next((i for i, k in enumerate(keys) if _TIME_OUT.fullmatch(k)), None)
    if who is None or a is None or b is None or not any(re.search(r"\d{1,2}[:.]\d{2}", t.cell(r, i)) for r in t.rows for i in (a, b)) \
            or _HOTEL.search(" ".join(ln for _, ln in f.head(t.head))) or t.column("flight") is not None:
        return False
    desk = bool(_VISITORS.search(" ".join([*(ln for _, ln in f.head(t.head)), *t.titles])))
    place, own_day, zone = f.doc_place(t.head), f.day_of_document(t.head), f.local_zone
    stays = []
    for r in t.rows:
        person, near = f.person(t.cell(r, who)), f.lines[r.line - 1]
        day = f.stamp(t.value(r, "date"), near) if t.value(r, "date") else None
        stays.append((r, person, near, day[0][:10] if day else own_day))
    each = [(person, day) for _, person, _, day in stays if person]
    bounds = bool(_FIRST_LAST.search(keys[a]) or _FIRST_LAST.search(keys[b])) or len(set(each)) == len(each) > 1
    for r, person, near, day in stays:
        for i, kind in ((a, "ARRIVAL" if desk else "BADGE_IN"), (b, "DEPARTURE" if desk else "BADGE_OUT")):
            cell = t.cell(r, i)
            if EMPTY.match(cell):
                continue
            at = f.stamp(cell, near, day=day, zone=zone)
            if person is None or at is None or at[1]:
                f.hold(kind, r.line, "the row names no person" if person is None else "the document gives no single date for this row")
            else:
                org = next((o for c in r.cells for x in companies_in(c) if (o := f.org(x))), None) if desk else None    # whom the visitor represents
                f.event(kind, r.line, at, [(person, "actor" if desk else "holder"), (org, "party"), *(_seen(f, t, r, who, a, b) if desk else [])], location=f.place(t.value(r, "location")) or place,
                        day_bounds=True if bounds and not desk else None)
    return _took(f, t, "access_log")


# a record printed line by line: the date and the time first, then what happened
_STAMPED = re.compile(r"^\s*\[?((?:[^\W\d_]{2,12}\.?,?\s+)?(?:20\d{2}[-./]\d{2}[-./]\d{2}|\d{1,2}[./-]\d{1,2}[./-](?:20)?\d{2}|\d{1,2}[ -]?[^\W\d_]{3,9}\.?[ -]?20\d{2})[T ,]+"
                      r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?\s?(?:Z\b|[+-]\d{2}:?\d{2})?)\]?[\s,;|–—-]+(\S.*)$")
_DOORS = re.compile(r"(?<!\w)(?:access control|access (?:log|events?|records?)|doors?|badges?|turnstiles?|card readers?|entry log|entries and exits|"
                    r"(?:guards?|duty|gate|gatehouse|checkpoint) (?:book|post|register|log|journal|records?|report)|(?:entry|entrance) (?:book|register|journal|records?)|кпп|(?:журнал|книга) (?:входа|прохода|въезда)|скуд|вахт\w*|(?:пост|журнал) охраны|navbatchi\w*|qorovul\w*|проход\w*|турникет\w*|пропуск\w*|контрол\w+ доступа|входа? и выхода?|kirish[- ]chiqish\w*|kirish nazorati|turniket\w*|ruxsatnoma\w*)(?!\w)", re.I)
# the words of a door record that are not part of a name
_DOOR_WORD = re.compile(r"(?<!\w)(?:access|granted|permitted|allowed|denied|refused|valid|invalid|ok|in|out|entry|exit|enter(?:ed|s)?|left|leaves?|passed|card(?:holder)?|badge|pass|no|id|nr|door|gate|reader|"
                        r"turnstile|main|north|south|east|west|side|staff|front|back|rear|lobby|building|floor|entrance|holder|name|user|employee|event|time|at|by|via|through|from|to|"
                        r"вход|выход|выш[её]л|вышла|проход|доступ|разреш[её]н\w*|запрещ[её]н\w*|отказ\w*|карта|пропуск|дверь|турникет|считыватель|главн\w+|служебн\w+|сотрудник|через|"
                        r"came|went|arrived|departed|приш[её]л|пришла|уш[её]л|ушла|вош[её]л|вошла|вошли|прибыл[аи]?|убыл[аи]?|keldi|ketdi|kirdi|chiqdi|kirish|chiqish|eshik|karta|xodim|orqali|ruxsat|rad|etildi)(?!\w)|[\d#:;,|=/()\[\]№]+|\s{2,}", re.I)


# 'May 22 21:14:07 2026 user ...', 'May 22 21:14:07 gw1 ...': the year may stand only in the heading
_SYSLOG = re.compile(r"^\s*\[?(?:[^\W\d_]{3},?\s+)?([^\W\d_]{3,9})\.?\s+(\d{1,2}),?(?:\s+(20\d{2}),?)?\s+(\d{1,2}:\d{2}(?::\d{2})?)(?:[.,]\d+)?(?:\s+([A-Z]{3,4}|[+-]\d{2}:?\d{2}))?(?:\s+(20\d{2}))?"
                     r"\]?[\s,;|–—-]+(\S.*)$")


def stamped_lines(f: Reading) -> list[tuple[int, str, str]]:
    """(line, date and time, the rest) of every line not read yet that begins with a full date and time, also of a table
    that has no titles and that no template knew."""
    out, years = [], None
    titled = {n for t in f.layout.tables if t.head for n in (t.head, *(n for r in t.rows for n in r.lines()))}
    for n, ln in enumerate(f.lines, 1):
        if n in f.read or n in titled:
            continue
        if m := _STAMPED.match(ln):
            out.append((n, m.group(1), m.group(2)))
        elif (m := _SYSLOG.match(ln)) and dates_in(f"{m.group(2)} {m.group(1)}"):
            if years is None:
                years = {d[0] for _, x in f.head(n) for d in dates_in(x) if d[0]} | {d[0] for d in dates_in(f.doc_id.replace("_", " ")) if d[0]}
            if year := m.group(3) or m.group(6) or (str(next(iter(years))) if len(years) == 1 else None):
                out.append((n, f"{m.group(2)} {m.group(1)} {year} {m.group(4)}{' ' + m.group(5) if m.group(5) else ''}", m.group(7)))
    return out


def door_lines(f: Reading) -> bool:
    """A door log printed as lines: '2026-02-03 08:11:05  GRANTED  IN  UMAROV BOTIR  card 118  door NORTH'."""
    rows = stamped_lines(f) or clocked_lines(f)
    if len(rows) < 2 or not _DOORS.search(" ".join([*(ln for _, ln in f.head(rows[0][0])), rows[0][2], f.doc_id.replace("_", " ")])):
        return False
    found = []
    for n, when, rest in rows:
        names = [p for p in _DOOR_WORD.split(rest) if p and is_person_like(split_person(unmarked(p))[0])]
        people = {who for p in names if (who := f.person(unmarked(p)))}
        found.append((n, when, rest, people))
    if sum(len(p) == 1 and (movement(rest) is not None or bool(_DENIED.search(rest))) for _, _, rest, p in found) * 2 < len(found):
        return False
    place, zone = f.doc_place(rows[0][0]), f.local_zone
    for n, when, rest, people in found:
        move, at = movement(rest), f.stamp(when, f.lines[n - 1], zone=zone)
        if move is None and not people and not _DENIED.search(rest):
            continue                                    # '23:40 rounds, all quiet'
        inside = bool(_INSIDE.search(rest)) and not _MAIN.search(rest)
        kind = "BADGE_DOOR" if inside else {"in": "BADGE_IN", "out": "BADGE_OUT"}.get(move, "BADGE_IN")
        why = ("the reader refused the card: this does not show that the person went in or out" if _DENIED.search(rest) else
               "the line names no single person" if len(people) != 1 else "the document gives no single date for this line" if at is None or at[1] else
               "the log does not say whether this is an entry or an exit" if move is None and not inside else "")
        if why:
            f.hold(kind, n, why)
        else:
            f.event(kind, n, at, [(next(iter(people)), "holder")], location=f.place(rest) or place)
        f.done(n)
    f.is_a("access_log")
    return True


def door_groups(f: Reading) -> bool:
    """A door log grouped by person: a heading with the name, under it '10:12  Вход  КПП-1'. The day is that of the
    document, or stands in a line of its own."""
    rows, headings, day, who = [], [], None, None
    for n, ln in enumerate(f.lines, 1):
        if n in f.read or n in f.layout.rows or not ln.strip():
            continue
        if (m := _CLOCKED.match(ln)) and not _COMPUTER.search(ln):
            if movement(m.group(2)):
                rows.append((n, m.group(1), m.group(2), who, day))
        elif holds(re.sub(r"^\s*[^\W\d_]+\s*:\s*", "", ln)) == "date":
            day = at[0][:10] if (at := f.stamp(ln)) else None
        else:
            named = next((p.value for p in pairs_in(ln, n) if p.field in ("person", "user")), ln if not re.search(r"\d", ln) else "")
            if surely_person(split_person(named)[0]) or named and named is not ln and is_person_like(split_person(named)[0]):
                who = named
                headings.append(n)
    if len(rows) < 2 or sum(who is not None for *_, who, _ in rows) * 2 < len(rows) or not _DOORS.search(" ".join([*(ln for _, ln in f.head(rows[0][0])), rows[0][2], f.doc_id.replace("_", " ")])):
        return False
    of_all, place, zone = f.day_of_document(), f.doc_place(), f.local_zone
    for n, clock, rest, who, day in rows:
        person, at = f.person(who) if who else None, f.stamp(clock, day=day or of_all, zone=zone)
        inside = bool(_INSIDE.search(rest)) and not _MAIN.search(rest)
        kind = "BADGE_DOOR" if inside else {"in": "BADGE_IN", "out": "BADGE_OUT"}[movement(rest)]
        if _DENIED.search(rest) or person is None or at is None:
            f.hold(kind, n, "the reader refused the card: this does not show that the person went in or out" if _DENIED.search(rest) else
                   "no heading above names the person" if person is None else "the document gives no single date for this line")
        else:
            f.event(kind, n, at, [(person, "holder")], location=f.place(rest) or place)
        f.done(n)
    f.done(headings)
    _dated(f)
    f.is_a("access_log")
    return True


def pass_record(rec: Record, f: Reading) -> bool:
    """A visitor's slip or a card of one stay: the name, the day, 'Time in', 'Time out'."""
    who, came, went, day = rec.get("person", "surname"), rec.get("came"), rec.get("went"), rec.get("date", "issued")
    came = came or next((p for p in rec.all("datetime", "checkin") if movement(p.key) == "in"), None)
    went = went or next((p for p in rec.all("ended", "checkout") if movement(p.key) == "out"), None)
    if who is None or came is None and went is None or rec.get("flight", "amount", "user") is not None or _HOTEL.search(f.text):
        return False
    person, on = f.person(who.value), f.stamp(day.value)[0][:10] if day and f.stamp(day.value) else f.day_of_document()
    slip = bool(re.search(r"(?<!\w)(?:visitors?|guest|pass|slip|посетител\w*|пропуск\w*|гост[ья]|tashrif\w*|mehmon\w*|ruxsatnoma\w*)(?!\w)", " ".join([ln for ln in f.lines if ln.strip()][:3]) + " " + who.key, re.I))
    place = f.place(at.value) if (at := rec.get("location")) else None
    host = next((p for p in rec.pairs if slip and _TO_SEE.fullmatch(title_key(p.key))), None)
    org = next((p for p in rec.pairs if slip and p.field in ("company", "organisation") and companies_in(p.value)), None)
    more = [(f.org(org.value), "party")] if org else []
    more += [(f.person(host.value), "mentioned")] if host else []
    for p, kind in ((came, "ARRIVAL" if slip else "BADGE_IN"), (went, "DEPARTURE" if slip else "BADGE_OUT")):
        if p is None or EMPTY.match(p.value):
            continue
        at = f.stamp(p.value, day=on, zone=f.local_zone)
        if person is None or at is None or at[1]:
            f.hold(kind, p.line, "the slip names no person" if person is None else "the slip gives no single date")
        else:
            f.event(kind, p.line, at, [(person, "actor" if slip else "holder"), *more], location=place or f.doc_place())
        f.done(p.line)
    f.done(who.line, [p.line for p in (day, host, org) if p])
    f.is_a("access_log")
    return True


# --- money ---
def own_account(f: Reading, before: int) -> tuple[str | None, str | None, list[int]]:
    """(account id, holder id, the lines that say so) a statement is about, from its header: of several statements in one
    document, from what stands between this table and the one above it."""
    key, holder = statement_header(f.lines, before - 1, f.layout)
    line, number, head = 0, None, f.head(before)
    block, above = f.layout.above(before)
    if above is not None:
        near = [(n, f.lines[n - 1]) for n in block if f.lines[n - 1].strip() and not RULER.fullmatch(f.lines[n - 1])][-12:]
        if any(account_in(ln) for _, ln in near):
            head = near
        elif key and above.head:
            return own_account(f, above.head)           # the same statement goes on
    for n, ln in head:
        for part in [ln, *(p.value for p in pairs_in(ln, n))]:
            got = account_in(part)
            if got and (not key or acct_key(got) == key):
                line, number = line or n, number or got
    if number is None:
        return None, None, []
    acct = f.account(number)
    who = None
    if holder:
        who = f.party(holder, True)
    else:
        named = {e: c for _, ln in head for c in companies_in(ln) if (e := f.org(c))}
        if not named:                           # 'To'lovlar tarixi: Lapin Igor': the one person the header names
            pieces = [p.strip() for _, ln in head for p in re.split(r"[:|,]|\s{2,}|\s[-–—]\s", ln)]
            named = {e: x for x in dict.fromkeys(p for p in pieces if surely_person(p)) if (e := f.person(x))}
        who, holder = next(iter(named.items())) if len(named) == 1 else (None, "")
    if who:
        f.relation("HOLDS", who, acct, line)
    return acct, who, [line] + [n for n, ln in head if who and holder and holder in ln][:1]


_MOVED = r"(?:(?:transfer|payment|credit|debit|incoming|outgoing|received|paid|sent|deposit|перевод|платеж|плат[её]ж|оплата|поступление|зачисление|списание|o['’ʻʼ‘]tkazma|to['’ʻʼ‘]lov)\s+){0,2}"
_FROM = re.compile(rf"^\s*{_MOVED}(?:from|payer|от|из|отправитель|kimdan|yuboruvchi)\b[\s:]*", re.I)
_TO = re.compile(rf"^\s*{_MOVED}(?:to|payee|beneficiary|кому|в пользу|получатель|kimga|oluvchi)\b[\s:]*", re.I)
_DEBIT = re.compile(r"(?<!\w)(?:debit|dr|withdrawal|outgoing|paid|sent|списани[ея]|расход|дебет|отправлен\w*|chiqim|o['’ʻʼ‘]tkazildi)(?!\w)", re.I)
_CREDIT = re.compile(r"(?<!\w)(?:credit|cr|deposit|incoming|received|поступлени[ея]|приход|кредит|зачислен\w*|kirim|tushum|qabul qilindi)(?!\w)", re.I)


# the one or two letters of a 'D/C' column, seen from the account the statement is about
_OUT_MARK, _IN_MARK = {"d", "dr", "db", "dt", "дт", "д", "out", "debit", "дебет", "расход", "chiqim", "debet"}, {"c", "cr", "ct", "kt", "k", "кт", "к", "in", "credit", "кредит", "приход", "kirim", "kredit"}


def _side(f: Reading, t: Table, r) -> tuple[str | None, float | None, str]:
    """('debit' or 'credit', amount, the cell it stands in) of a statement row."""
    d, c = t.value(r, "debit"), t.value(r, "credit")
    for side, cell in (("debit", d), ("credit", c)):
        other = c if side == "debit" else d
        if cell and amount_in(cell) and (EMPTY.match(other) or not amount_in(other)):
            return side, amount_in(cell), cell
    cell = t.value(r, "amount")
    if not cell:                                # no titles: the one cell that is an amount and nothing else
        plain = [x for x in r.cells if re.fullmatch(r"[-+–]?\s*(?:[A-Z]{3}\s*)?\d[\d ,.'\u00a0\u202f]*(?:\s*[A-Z]{3})?", x.strip()) and amount_in(x) and not dates_in(x)]
        cell = plain[0] if len(plain) == 1 else ""
    amount = amount_in(cell) if cell else None
    if amount is None:
        return None, None, cell
    if (said := title_key(t.value(r, "side"))) in _OUT_MARK or said in _IN_MARK:
        return ("debit" if said in _OUT_MARK else "credit"), amount, cell
    words = [x for x in r.cells if x != cell and not account_in(x)] + [t.value(r, "direction", "action", "side")]
    out, in_ = any(_DEBIT.search(x) for x in words), any(_CREDIT.search(x) for x in words)
    if out == in_:
        out, in_ = any(_TO.match(x) for x in r.cells), any(_FROM.match(x) for x in r.cells)
    if out != in_:
        return ("debit" if out else "credit"), amount, cell
    signs = {bool(re.match(r"\s*[-–(]", t.value(x, "amount"))) for x in t.rows if t.value(x, "amount")}
    if len(signs) == 2:                         # the column has both signs, so the sign means something
        return ("debit" if re.match(r"\s*[-–(]", cell) else "credit"), amount, cell
    return None, amount, cell


def statement(t: Table, f: Reading) -> bool:
    titled = t.head > 0
    if titled and (t.column("debit", "credit", "amount") is None or t.column("date", "datetime") is None or t.column("approver", "poster", "payer") is not None):
        return False
    if not titled and not all(any(amount_in(c) and not dates_in(c) for c in r.cells) and account_in(" | ".join(r.cells)) for r in t.rows):
        return False
    first = t.head or t.rows[0].line
    acct, holder, header = own_account(f, first)
    if acct is None:
        return False
    title = t.titles[t.column("amount")] if t.column("amount") is not None else ""
    own = "\n".join(f.lines[n - 1] for n in f.layout.above(first)[0])       # of several statements each names its currency above its table
    for r in t.rows:
        side, amount, cell = _side(f, t, r)
        at = row_time(f, t, r) if titled else f.stamp(next((c for c in r.cells if dates_in(c)), ""), f.lines[r.line - 1])
        whole = " | ".join([*r.cells, *(x for _, _, x in r.more)])
        if amount is None and not re.search(r"\d{3}", cell or whole):
            continue
        printed = t.value(r, "other_account") or t.value(r, "counterparty", "payee") or next((c for c in r.cells if account_in(c)), "")
        number = account_in(printed) or account_in(whole)
        name = t.value(r, "counterparty", "payee", "account_holder", "person") or next((c for c in r.cells if account_in(c)), "")
        other = f.account(number) if number and acct_key(number) != acct_key(acct) else None
        who = f.party(_TO.sub("", _FROM.sub("", name)), other is not None) if name else None
        if who is None:                         # 'FROM KARVON LOGISTIK LLC' as the first line of the narrative
            told = [x for x in [*r.cells, *(x for _, _, x in r.more)] if _TO.match(x) or _FROM.match(x)]
            who = f.party(_TO.sub("", _FROM.sub("", told[0])), other is not None) if len(told) == 1 else None
        if at is None or amount is None or side is None:
            f.hold("PAYMENT", r.line, "the row gives no " + ("date" if at is None else "single amount" if amount is None else "side: paid in or paid out"))
            continue
        if m := _REBOOKED.search(whole):
            f.hold("PAYMENT", r.line, f"not an ordinary transfer: the row says '{m.group(0)}'")
            continue
        if other is None:
            f.hold("PAYMENT", r.line, "the row prints no account of the other side")
            continue
        if who:
            f.relation("HOLDS", who, other, next((n for n in r.lines() if account_in(f.lines[n - 1])), r.line))
        paid = side == "debit"
        f.event("PAYMENT", r.line, at, [(holder if paid else who, "payer"), (who if paid else holder, "payee")], amount=amount,
                currency=f.currency(r.line, cell, title, own), from_account=acct if paid else other, to_account=other if paid else acct, _text=whole)
    f.done(header)
    return _took(f, t, "bank_statement")


_ENTRY = re.compile(r"^\s*(\d{1,4}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2}[ -]?[^\W\d_]{3,9}\.?[ -]?20\d{2})(?:\s+(\d{1,2}:\d{2}(?::\d{2})?))?\s+(\S.*)$")
_MONEY = re.compile(r"(?<![\w.,/-])[-+–]?\s?(?:[A-Z]{3}\s)?\d{1,3}(?:[ ,.'\u00a0\u202f]\d{3})*[.,]\d{2}(?![\w/-]|[.,]\d)|(?<![\w.,/-])\d{1,3}(?:[ ,.'\u00a0\u202f]\d{3})+(?![\w/-]|[.,]\d)")
_TOTALS = re.compile(r"(?<!\w)(?:balance|total|turnover|brought forward|остат\w*|итого|всего|сальдо|оборот\w*|qoldiq\w*|jami)(?!\w)", re.I)


def statement_blocks(f: Reading) -> bool:
    """A statement printed as entries: a line with the date and the amount, under it the other side and its account."""
    starts = [(n, m) for n, ln in enumerate(f.lines, 1) if n not in f.read and n not in f.layout.rows and (m := _ENTRY.match(ln))
              and not _TOTALS.search(ln) and not account_in(ln) and _MONEY.search(m.group(3))]
    if not starts:
        return False
    acct, holder, header = own_account(f, starts[0][0])
    blocks = []
    for i, (n, m) in enumerate(starts):
        end = n
        while end < len(f.lines) and f.lines[end].strip() and not _ENTRY.match(f.lines[end]) and not _TOTALS.search(f.lines[end]) and not RULER.fullmatch(f.lines[end]):
            end += 1
        blocks.append((n, m, range(n, end + 1), [p for k in range(n + 1, end + 1) for p in pairs_in(f.lines[k - 1], k)]))
    if acct is None or not any(p.field in _PARTY_FIELDS | _ACCOUNT_FIELDS for _, _, _, pairs in blocks for p in pairs):
        return False
    for n, m, block, pairs in blocks:
        money = [x.group(0) for x in _MONEY.finditer(m.group(3))]
        party, number = next((p for p in pairs if p.field in _PARTY_FIELDS), None), next((p for p in pairs if p.field in _ACCOUNT_FIELDS and account_in(p.value)), None)
        words = m.group(3)
        mark = next((title_key(w) for w in re.findall(r"(?<!\S)(?:D|C|DR|CR|Дт|Кт)(?!\S)", words)), "")
        out, in_ = bool(_DEBIT.search(words)) or mark in _OUT_MARK, bool(_CREDIT.search(words)) or mark in _IN_MARK
        if out == in_ and party:                # no word on the line: whom the bank names as the other side
            out, in_ = party.field == "payee", party.field == "payer"
        if out == in_ and len(money) == 1 and re.match(r"[-+–]", money[0]):
            out, in_ = money[0][0] != "+", money[0][0] == "+"
        at, whole = f.stamp(m.group(1) + " " + (m.group(2) or ""), f.lines[n - 1]), "\n".join(f.lines[k - 1] for k in block)
        other = f.account(number.value) if number else f.account(party.value) if party else None
        who = f.party(party.value, other is not None) if party else None
        why = ("the entry gives no date" if at is None else "the entry gives several amounts" if len(money) != 1 else "the entry does not say whether it was paid in or paid out" if out == in_ else
               f"not an ordinary transfer: the entry says '{x.group(0)}'" if (x := _REBOOKED.search(whole)) else
               f"not carried out: {x.group(0)}" if (x := _NOT_DONE.search(whole) or _DENIED.search(whole)) else "the entry prints no account of the other side" if other is None or other == acct else "")
        f.done(block)
        if why:
            f.hold("PAYMENT", n, why)
            continue
        if who:
            f.relation("HOLDS", who, other, number.line if number else party.line)
        f.event("PAYMENT", n, at, [(holder if out else who, "payer"), (who if out else holder, "payee")], amount=amount_in(money[0]), currency=f.currency(n, money[0], words),
                from_account=acct if out else other, to_account=other if out else acct, _text=whole)
    f.done(header)
    f.is_a("bank_statement")
    return True


_PARTY_FIELDS = {"payee", "payer", "counterparty", "account_holder", "company", "person"}
_ACCOUNT_FIELDS = {"account", "other_account", "payer_account"}


def transfers(t: Table, f: Reading) -> bool:
    """A list of transfers between named parties: payer, payee, amount."""
    if t.column("payer") is None or t.column("payee") is None or t.column("amount") is None or t.column("date", "datetime") is None:
        return False
    title = t.titles[t.column("amount")]
    for r in t.rows:
        a, b = t.value(r, "payer"), t.value(r, "payee")
        at, amount = row_time(f, t, r), amount_in(t.value(r, "amount"))
        if at is None or amount is None or _NOT_DONE.search(t.value(r, "status")) or _DENIED.search(t.value(r, "status")):
            f.hold("PAYMENT", r.line, "the row gives no date or amount" if at is None or amount is None else f"not carried out: {t.value(r, 'status')}")
            continue
        src, dst = f.account(a) or f.account(t.value(r, "account")), f.account(b) or f.account(t.value(r, "other_account"))
        pa, pb = f.party(a, src is not None), f.party(b, dst is not None)
        if src:
            f.relation("HOLDS", pa, src, r.line)
        if dst:
            f.relation("HOLDS", pb, dst, r.line)
        f.event("PAYMENT", r.line, at, [(pa, "payer"), (pb, "payee")], amount=amount, currency=f.currency(r.line, t.value(r, "amount"), title, t.value(r, "currency")),
                from_account=src, to_account=dst, _text=" | ".join(r.cells))
    return _took(f, t, "bank_statement")


def _payee(f: Reading, cell: str, line: int) -> tuple[str | None, str | None]:
    """(company or person, account) of a payee cell: 'Tulpar LLC, account KG44 ...'."""
    acct = f.account(cell)
    who = f.party(cell, acct is not None)
    if who and acct:
        f.relation("HOLDS", who, acct, line)
    return who, acct


def _payee_accounts(f: Reading) -> dict[str, tuple[str, int]]:
    """'Payee account for V-20431: UZ71 ...' under a list of approvals: the code or name -> (account, line)."""
    out = {}
    for n, ln in enumerate(f.lines, 1):
        if m := re.match(r"^\s*(?:payee|vendor|supplier|beneficiary)\s+account\s+(?:for|of)\s+(.+?)\s*[:=]\s*(\S.*)$|"
                         r"^\s*сч[её]т\s+(?:получателя|поставщика)\s+(.+?)\s*[:=]\s*(\S.*)$", ln, re.I):
            name, rest = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            if account_in(rest):
                out[norm_name(name)] = (account_in(rest), n)
                f.done(n)
    return out


def approvals(t: Table, f: Reading) -> bool:
    who, amount_col = t.column("approver"), t.column("amount")
    if who is None or amount_col is None or t.column("payee", "counterparty", "company") is None:
        return False
    posted = t.column("poster") is not None
    accounts = {} if posted else _payee_accounts(f)
    if t.column("approved_at") is None and t.column("datetime") is not None and re.match(r"(?:created|entered|raised|requested)", title_key(t.titles[t.column("datetime")])):
        late = "the table says when the payment was requested, not when it was approved"
    else:
        late = ""
    for r in t.rows:
        kind = "JOURNAL_ENTRY" if posted else "APPROVAL"
        cell = t.cell(r, who)
        amount, at = amount_in(t.cell(r, amount_col)), (row_time(f, t, r, "posted_at") if posted else f.stamp(cell, f.lines[r.line - 1]) or row_time(f, t, r, "approved_at"))
        status = t.value(r, "status")
        payee_cell = t.value(r, "payee", "counterparty", "company")
        payee, acct = _payee(f, payee_cell, r.line)
        given = f.people(cell)
        if EMPTY.match(cell) and not posted:
            f.hold(kind, r.line, "no approver is named: not approved, or not when the list was printed")
            continue
        why = (f"not carried out: {status}" if _NOT_DONE.search(status) or _DENIED.search(status) else "the row names no approver" if not given and not posted else
               "the row gives no amount" if amount is None else late or ("the row gives no date of the approval" if at is None else ""))
        if why:
            f.hold(kind, r.line, why)
            continue
        for name, (number, n) in accounts.items():
            if acct is None and name in norm_name(payee_cell):
                acct = f.account(number)
                f.relation("HOLDS", payee, acct, n)
        number = account_in(t.value(r, "other_account", "account"))
        if acct is None and number:
            acct = f.account(number)
            f.relation("HOLDS", payee, acct, r.line)
        fields = dict(amount=amount, currency=f.currency(r.line, t.cell(r, amount_col), t.titles[amount_col], t.value(r, "currency")), _text=" | ".join(r.cells))
        if posted:
            ref = t.value(r, "reference")
            f.event(kind, r.line, at, [*((p, "poster") for p in f.people(t.value(r, "poster"))), *((p, "approver") for p in given), (payee, "party")],
                    topic=f"revenue:{ref.lower()}" if ref else None, **fields)
        else:
            f.event(kind, r.line, at, [*((p, "approver") for p in given), *((p, "requester") for p in f.people(t.value(r, "requester"))), (payee, "payee")],
                    to_account=acct, **fields)
    return _took(f, t, "other" if posted else "system_log")


def approval_columns(t: Table, f: Reading) -> bool:
    """Each approver has a column of their own: '1st approval (B. Qodirov)' over the times of the approvals."""
    amount, payee = t.column("amount"), t.column("payee", "counterparty", "company")
    own = {i: name for i, title in enumerate(t.titles) if _AGREED.search(title)
           and (name := next((p.strip() for p in re.split(r"[(),:]|\s[-–—]\s", title) if not _AGREED.search(p) and re.search(r"[^\W\d_]{3}", p) and is_person_like(split_person(p)[0])), None))}
    if amount is None or payee is None or not own:
        return False
    for r in t.rows:
        value, (org, acct), near = amount_in(t.cell(r, amount)), _payee(f, t.cell(r, payee), r.line), f.lines[r.line - 1]
        given = [(name, at) for i, name in own.items() if not EMPTY.match(c := t.cell(r, i)) and not _DENIED.search(c) and (at := f.stamp(c, near))]
        if value is None or not given:
            f.hold("APPROVAL", r.line, "the row gives no single amount" if value is None else "no column gives the date of an approval")
        for name, at in given if value is not None else []:
            f.event("APPROVAL", r.line, at, [(f.person(name), "approver"), (org, "payee")], amount=value, currency=f.currency(r.line, t.cell(r, amount), t.titles[amount], t.value(r, "currency")),
                    to_account=acct, _text=" | ".join(r.cells))
    return _took(f, t, "system_log")


_AGREED = re.compile(r"(?<!\w)(?<!not )(?<!не )(?:approv(?:ed|es|al)|agreed|authori[sz]ed|signed off|released|согласован\w*|согласовал\w*|утвержд[её]н\w*|утвердил\w*|одобрен\w*|одобрил\w*|акцептован\w*|"
                     r"tasdiqlan\w*|tasdiqladi|kelishil\w*|ma['’ʻʼ‘]qullan\w*)(?!\w)", re.I)
_ASKED = re.compile(r"(?<!\w)(?:creat(?:ed|ion)|request(?:ed)?|submitted|raised|prepared|entered|initiated|создан\w*|создал\w*|подготовил\w*|внес\w*|вн[её]с\w*|запросил\w*|yaratil\w*|yaratdi|tayyorladi|kiritdi)(?!\w)", re.I)


def _the_payment(f: Reading, before: int) -> tuple[Pair, Pair] | None:
    """(amount, payee) of the one payment the lines above `before` describe."""
    amounts = [p for p in f.layout.amounts_above(before) if amount_in(p.value)]
    payees = [p for p in f.layout.pairs if p.line < before and p.field in ("payee", "counterparty", "company")]
    return (amounts[0], payees[0]) if len({amount_in(p.value) for p in amounts}) == 1 and payees else None


def _approved(f: Reading, payment: tuple[Pair, Pair], rows: list[tuple[int, str, str, object, str]], asked: list[str]) -> None:
    """One approval of the same payment for each row: (line, name, what was decided, time, the row)."""
    amount, payee = payment
    org, acct = _payee(f, payee.value, payee.line)
    for line, name, decided, at, whole in rows:
        given = f.people(name)
        why = (f"not carried out: {decided.strip()}" if _NOT_DONE.search(decided) or _DENIED.search(decided) or not _AGREED.search(decided) else
               "the row names no approver" if not given else "the row gives no date of the approval" if at is None else "")
        if why:
            f.hold("APPROVAL", line, why)
        else:
            f.event("APPROVAL", line, at, [*((p, "approver") for p in given), *((p, "requester") for p in asked), (org, "payee")], amount=amount_in(amount.value),
                    currency=f.currency(amount.line, amount.value, amount.key), to_account=acct, _text=f"{amount.value} {payee.value} {whole}")
    f.done(amount.line, payee.line)
    f.is_a("system_log")


def approval_sheet(t: Table, f: Reading) -> bool:
    """A sheet of approval for one payment: the amount and the payee above, then 'Position | Name | Date | Decision'."""
    who, decision = t.column("person", "user", "approver"), t.column("status", "action")
    if who is None or decision is None or t.column("date", "datetime", "approved_at") is None or t.column("amount", "payee", "reader") is not None \
            or not any(_AGREED.search(t.cell(r, decision)) for r in t.rows) or (payment := _the_payment(f, t.head or t.rows[0].line)) is None:
        return False
    _approved(f, payment, [(r.line, t.cell(r, who), t.cell(r, decision), row_time(f, t, r, "approved_at"), " | ".join(r.cells)) for r in t.rows if not _ASKED.search(t.cell(r, decision))],
              [p for r in t.rows if _ASKED.search(t.cell(r, decision)) for p in f.people(t.cell(r, who))])
    f.done([r.line for r in t.rows if _ASKED.search(t.cell(r, decision)) and f.people(t.cell(r, who))])      # the requester of each approval
    return _took(f, t, "system_log")


def approval_lines(f: Reading) -> bool:
    """The history of one request: '11.06.2026 10:40  Approved by V. Tsoy', with the amount and the payee above it."""
    rows = [(n, when, rest) for n, when, rest in stamped_lines(f) if _AGREED.search(rest) or _ASKED.search(rest)]
    if not any(_AGREED.search(rest) for *_, rest in rows) or (payment := _the_payment(f, rows[0][0])) is None:
        return False

    def name(rest):
        left = re.sub(r"(?<!\w)(?:by|who|user|кем|пользователь|сотрудник)(?!\w)|[:–—]|\s-\s", "  ", _ASKED.sub("  ", _AGREED.sub("  ", re.sub(r"\([^()]*\)", "  ", rest))))
        return next((unmarked(p) for p in re.split(r"\s{2,}|,", left) if is_person_like(split_person(unmarked(p))[0]) or _LOGIN_IN.fullmatch(unmarked(p))), "")

    agreed = [(n, name(rest), rest, f.stamp(when, f.lines[n - 1]), rest) for n, when, rest in rows if _AGREED.search(rest)]
    _approved(f, payment, agreed, [p for n, _, rest in rows if not _AGREED.search(rest) for p in f.people(name(rest))])
    f.done([n for n, *_ in rows])
    return True


def journal(t: Table, f: Reading) -> bool:
    """Entries of a ledger with who posted them, and no approver."""
    who, money = t.column("poster", "user"), t.column("amount", "debit", "credit")
    if who is None or money is None or t.column("date", "datetime", "posted_at") is None or t.column("approver", "payer", "balance") is not None \
            or t.column("poster") is None and not re.search(r"(?<!\w)(?:journal|ledger|postings?|проводк\w*|журнал операций|главн\w+ книг\w*|jurnal\w*|provodka\w*)(?!\w)", " ".join(ln for _, ln in f.head(t.head)), re.I):
        return False
    for r in t.rows:
        # with a column for the amount, 'Debit 3110 | Credit 1210' are the accounts of the ledger
        filled = [(i, v) for i, n in enumerate(t.fields) if n in (("amount",) if "amount" in t.fields else ("debit", "credit")) and (v := amount_in(t.cell(r, i)))]
        at, people = row_time(f, t, r, "posted_at"), f.people(t.cell(r, who))
        if at is None or len({v for _, v in filled}) != 1:
            f.hold("JOURNAL_ENTRY", r.line, "the row gives no date" if at is None else "the row gives no single amount")
            continue
        party = t.value(r, "payee", "counterparty", "company")
        org = f.org(party) if party else next((o for c in r.cells for x in companies_in(c) if (o := f.org(x))), None)
        ref = t.value(r, "reference")
        f.event("JOURNAL_ENTRY", r.line, at, [*((p, "poster") for p in people), (org, "party")], amount=filled[0][1], topic=f"revenue:{ref.lower()}" if ref else None,
                currency=f.currency(r.line, t.cell(r, filled[0][0]), t.titles[filled[0][0]], t.value(r, "currency")), summary=t.value(r, "text")[:120], _text=" | ".join(r.cells))
    return _took(f, t, "other")


def approval_record(rec: Record, f: Reading) -> bool:
    who, payee = rec.get("approver"), rec.get("payee", "counterparty", "company")
    amount = rec.get("amount", "debit")
    if who is None or payee is None or amount is None:
        return False
    value, status = amount_in(amount.value), rec.get("status")
    at = f.stamp(who.value, f.lines[who.line - 1]) or next((f.stamp(p.value) for p in rec.all("approved_at", "datetime")), None)
    given, asked = f.people(re.split(r",\s*(?=\d)|\s{2,}", who.value)[0]), rec.get("requester")
    org, acct = _payee(f, payee.value, payee.line)
    other = rec.get("other_account", "account")
    if acct is None and other and (acct := f.account(other.value)):
        f.relation("HOLDS", org, acct, other.line)
    f.done(range(rec.first, rec.last + 1))
    f.is_a("system_log")
    if EMPTY.match(who.value):
        f.hold("APPROVAL", who.line, "no approver is named: not approved, or not when the record was printed")
        return True
    why = (f"not carried out: {status.value}" if status and (_NOT_DONE.search(status.value) or _DENIED.search(status.value)) else
           "the record names no approver" if not given else "the record gives no single amount" if value is None else
           "the record gives no date of the approval" if at is None else "")
    if why:
        f.hold("APPROVAL", who.line, why)
        return True
    f.event("APPROVAL", who.line, at, [*((p, "approver") for p in given),
                                       *((p, "requester") for p in (f.people(re.split(r",\s*(?=\d)|\s{2,}", asked.value)[0]) if asked else [])), (org, "payee")],
            amount=value, currency=f.currency(amount.line, amount.value), to_account=acct, _text=" | ".join(p.value for p in rec.pairs))
    return True


# --- vendor master, system logs ---
_CREATE = re.compile(r"(?<!\w)(?:create[ds]?|insert(?:ed)?|add(?:ed)?|new|создан\w*|созда(?:л[аи]?|ть)|добавлен\w*|добавил\w*|yarat(?:il\w*|di)|qo['’ʻʼ‘]sh(?:il\w*|di))(?!\w)", re.I)
_CHANGE = re.compile(r"(?<!\w)(?:updated?|change[ds]?|edit(?:ed)?|modif\w+|изменен\w*|измен[её]н\w*|изменил\w*|обнов(?:лен|ил)\w*|o['’ʻʼ‘]zgartir(?:il\w*|di)|yangila(?:n\w*|di))(?!\w)", re.I)


def vendor_changes(t: Table, f: Reading) -> bool:
    if t.column("user", "person") is None or t.column("action") is None or t.column("payee", "company") is None or t.column("amount") is not None:
        return False
    codes: dict[str, str] = {}
    about = [i for i, x in enumerate(t.fields) if x in (None, "text", "changed", "new")]
    for r in t.rows:
        act, code, text = t.value(r, "action"), t.value(r, "payee", "company"), " ".join(t.cell(r, i) for i in about)
        kind = "VENDOR_CREATED" if _CREATE.search(act) else "VENDOR_UPDATED" if _CHANGE.search(act) else None
        if kind is None:
            continue
        org = None
        if re.fullmatch(r"[A-Z]{1,4}-?\d+(?:-\d+)*", code):
            names = companies_in(text)
            if kind == "VENDOR_CREATED" and names:
                org = codes[code] = f.org(f"{code} {names[0]}")
            org = org or codes.get(code) or f.org(code)
        else:
            org = f.org(code)
        if acct := f.account(text):
            f.relation("HOLDS", org, acct, r.line)
        if kind == "VENDOR_CREATED" and org and (m := re.search(r"reg(?:\.|istration)?\s*(?:no|number|№)\.?\s*[:=]?\s*([\w-]*\d[\w-]*)", text, re.I)):
            f.entities[org]["props"].setdefault("reg_no", m.group(1))
        f.event(kind, r.line, row_time(f, t, r), [(f.person(t.value(r, "user", "person")), "actor"), (org, "party")], summary=f"{code}: {text}"[:160])
    return _took(f, t, "system_log")


def vendor_lines(f: Reading) -> bool:
    """Changes of suppliers' cards as lines: '30.10.2026 17:31  u.ergashev  создал поставщика ООО «Тансик Таом»'."""
    rows = [(n, when, rest, names[0]) for n, when, rest in stamped_lines(f) if (_CREATE.search(rest) or _CHANGE.search(rest)) and len(names := companies_in(rest)) == 1
            and _SUPPLIER.search(rest + " " + " ".join(ln for _, ln in f.head(n)))]
    for n, when, rest, name in rows:
        logins = list(dict.fromkeys(_LOGIN_IN.findall(rest)))
        people = logins if len(logins) == 1 else [p for p in re.split(r"\s{2,}|[,;|]|\s[-–—]\s|:\s", rest.replace(name, "  ")) if surely_person(split_person(unmarked(p))[0])]
        org = f.org(name)
        if acct := f.account(rest):
            f.relation("HOLDS", org, acct, n)
        f.event("VENDOR_UPDATED" if _CHANGE.search(rest) else "VENDOR_CREATED", n, f.stamp(when, f.lines[n - 1]), [(f.person(unmarked(people[0])) if len(people) == 1 else None, "actor"), (org, "party")],
                summary=rest.strip()[:160])
        f.done(n)
    if rows:
        f.is_a("system_log")
    return bool(rows)


def vendor_form(rec: Record, f: Reading) -> bool:
    """A request to change the details of a supplier: 'Counterparty', 'Old account', 'New account', 'Changed by'."""
    new, old, party = rec.get("new_account"), rec.get("old_account"), rec.get("payee", "counterparty", "company")
    if new is None or party is None or (acct := f.account(new.value)) is None or (org := f.org(party.value)) is None:
        return False
    who, when = rec.get("user", "person", "requester"), rec.get("datetime", "date", "approved_at")
    f.relation("HOLDS", org, acct, new.line)
    if old and (was := f.account(old.value)):
        f.relation("HOLDS", org, was, old.line)
    at = f.stamp(when.value, f.lines[when.line - 1]) if when else None
    status = rec.get("status")
    if at is None or status and (_NOT_DONE.search(status.value) or _DENIED.search(status.value)):
        f.hold("VENDOR_UPDATED", new.line, "the form gives no date of the change" if at is None else f"not carried out: {status.value}")
    else:
        f.event("VENDOR_UPDATED", when.line, at, [(f.person(who.value) if who else None, "actor"), (org, "party")], summary=f"account: {new.value}"[:160])
    f.done(range(rec.first, rec.last + 1))
    f.is_a("system_log")
    return True


_SUPPLIER = re.compile(r"(?<!\w)(?:vendors?|suppliers?|counterpart(?:y|ies)|payees?|creditors?|поставщик\w*|контрагент\w*|получател\w*|yetkazib beruvchi\w*|kontragent\w*|ta['’ʻʼ‘]?minotchi\w*)(?!\w)", re.I)


def vendor_history(t: Table, f: Reading) -> bool:
    """What was changed on a supplier's card: 'Changed by | Field | Old value | New value'."""
    head = f.head(t.head)
    if t.column("user", "person") is None or t.column("changed") is None or t.column("new", "text") is None or t.column("date", "datetime") is None or t.column("amount") is not None \
            or not _SUPPLIER.search(" ".join([*(ln for _, ln in head), *t.titles, f.doc_id.replace("_", " ")])):
        return False
    pairs = [p for n, ln in head for p in pairs_in(ln, n) if p.field in ("payee", "company", "counterparty")]
    one = f.org(pairs[0].value) if pairs else next(iter(found)) if len(found := {o for _, ln in head for x in companies_in(ln) if (o := f.org(x))}) == 1 else None
    for r in t.rows:
        field, new, old = t.value(r, "changed"), t.value(r, "new", "text"), t.value(r, "old")
        cell = t.value(r, "payee", "company", "counterparty")
        org = f.org(cell) if cell else one
        created = bool(_CREATE.search(f"{field} {t.value(r, 'action')}")) and account_in(new) is None
        if org is None and created:
            org = f.org(new)
        if org is None:
            f.hold("VENDOR_UPDATED", r.line, "the list does not say whose card was changed")
            continue
        if acct := f.account(new):
            f.relation("HOLDS", org, acct, r.line)
        if re.search(r"(?:reg\w*|tax|инн|рег\w*|stir)\W", field + " ", re.I) and re.fullmatch(r"(?=.*\d)[\d\s-]{5,}", new):
            f.entities[org]["props"].setdefault("reg_no", new.strip())
        f.event("VENDOR_CREATED" if created else "VENDOR_UPDATED", r.line, row_time(f, t, r), [(f.person(t.value(r, "user", "person")), "actor"), (org, "party")],
                summary=f"{field}: {old} -> {new}"[:160] if old and not EMPTY.match(old) else f"{field}: {new}"[:160])
    return _took(f, t, "system_log")


_LOG = (  # (kind, words of the record), the first that fits; a failed or remote logon places nobody
    ("-", r"fail\w*|denied|refused|locked out|4625|неудач\w*|отказ\w*|запрещ\w*|xato|rad etildi"),
    ("VPN_LOGOUT", r"(?:vpn|session|tunnel|сесси\w+|seans\w*)[\w _-]*(?:end|ended|stop|stopped|close[d]?|disconnect\w*|down|заверш\w*|законч\w*|tugadi|yopildi)|disconnected"),
    ("VPN_LOGIN", r"(?:vpn|session|tunnel|сесси\w+|seans\w*)[\w _-]*(?:start|started|begin|open(?:ed)?|connect\w*|up|начал\w*|открыт\w*|boshlandi|ochildi)"),
    ("LOGOFF", r"4634|4647|log[ _-]?o(?:ff|ut)\w*|sign(?:ed)?[ _-]?o(?:ff|ut)|выход из (?:системы|учётной записи)|завершение сеанса|tizimdan chiqish|chiqish"),
    ("LOGIN", r"4624|log[ _-]?(?:on|in)\w*|logged (?:on|in)|sign(?:ed)?[ _-]?(?:on|in)|вход в (?:систему|учётную запись)|начало сеанса|tizimga kirish|kirish"),
    ("USB_REMOVE", r"usb[ _-]?(?:detach|remov|eject|unplug|disconnect)\w*|(?:ejected|removed|unplugged|unmounted|извлеч\w*|отключ\w*|chiqarildi|uzildi)"),
    ("FILE_COPY", r"(?:writ\w*|cop(?:y|ied)|save[d]?|запис\w*|копир\w*|скопир\w*|yozildi|ko['’ʻʼ‘]chiril\w*)"),
    ("USB_MOUNT", r"6416|usb|removable|(?:external|new) (?:device|drive)|mass storage|съ[её]мн\w*|накопител\w*|внешн\w+ (?:устройств\w*|диск\w*)|(?:tashqi )?qurilma ulandi|ulandi"),
    ("FILE_ACCESS", r"(?:file|object|document|файл\w*|документ\w*|fayl\w*)[\w _-]*(?:open\w*|read|access\w*|view\w*|открыт\w*|чтени\w*|просмотр\w*|ochil\w*|o['’ʻʼ‘]qil\w*)|"
                    r"(?:open\w*|read|view\w*|print(?:ed)?|download\w*|открыт\w*|просмотр\w*|чтени\w*|прочит\w*|печать|распечат\w*|скач\w*|ochildi|o['’ʻʼ‘]qildi|yuklab olindi)"),
)
_LOG = tuple((k, re.compile(rf"(?<![^\W_])(?:{v})(?![^\W_])", re.I)) for k, v in _LOG)
_REMOTE = re.compile(r"(?<!\w)(?:rdp|remote|remoteinteractive|ssh|logon ?type\s*[=:]\s*(?:3|10)(?!\d)|network logon|удал[её]нн\w*|masofaviy)(?!\w)", re.I)
_KV = re.compile(r"([A-Za-z_][\w.-]*)\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s\"']+)")
_FILE = re.compile(r"(?:(?:[A-Za-z]:|\\\\|/)[^\s\"|<>*?]*|(?<![\w./\\])[\w][\w .()-]*?)\.(?:xlsx?|docx?|pdf|pptx?|csv|txt|zip|rar|7z|db|sql|mdb|jpe?g|png|dwg|msg|eml|xml|json)(?![\w])", re.I)
_USER_KEYS = ("user", "account", "login", "username", "uid", "suser", "subject", "пользователь", "foydalanuvchi")
_SERIAL = re.compile(r"(?<!\w)(?i:serial|s/n|sn|media|сер(?:ийный|\.)?(?: номер)?|зав(?:одской|\.)?(?: номер)?|seriya)\s*(?i:no\.?|number|№|raqami)?\s*[=:]?\s*\"?((?=[A-Z-]*\d)[A-Z0-9][A-Z0-9-]{4,})")


# the log of a VPN gateway says only 'connected from 203.0.113.7', 'logged out'
_VPN = re.compile(r"(?<![^\W_])(?:vpn|remote access|удал[её]нн\w+ доступ\w*|masofaviy kirish)(?![^\W_])", re.I)
_TUNNEL = re.compile(r"(?<![^\W_])(?:vpn|tunnel|remote)(?![^\W_])", re.I)
_JOINED = re.compile(r"(?<![^\W_])(?:connect(?:ed)?|подключ\w*|соединен\w*|установлен\w*|ulandi)(?![^\W_])", re.I)
_PARTED = re.compile(r"(?<![^\W_])(?:disconnect(?:ed)?|отключ\w*|разорван\w*|uzildi)(?![^\W_])", re.I)


_NAMED = re.compile(r"(?<!\w)(?:for|by|user|from|для|пользовател\w+|сотрудник\w*)\s+(?-i:[^\W\d_a-zа-яё][^\W\d_A-ZА-ЯЁ]+\s[^\W\d_a-zа-яё][^\W\d_A-ZА-ЯЁ]+)(?!\w)", re.I)


def _log_kind(text: str, vpn: bool | None = False) -> str | None:
    kind = next((k for k, pat in _LOG if pat.search(text)), None)
    if vpn is None and kind in ("VPN_LOGIN", "VPN_LOGOUT") and not _TUNNEL.search(text):
        return None                                         # 'session opened': at the desk or from afar, the log does not say
    if vpn and kind != "-":
        return "VPN_LOGOUT" if kind == "LOGOFF" or _PARTED.search(text) else "VPN_LOGIN" if kind == "LOGIN" or _JOINED.search(text) else kind
    return kind


def _vpn_log(f: Reading, line: int) -> bool | None:
    """Does the heading above a line say that this is the log of a VPN gateway, not of one computer? None: it does not speak of a VPN."""
    head = " ".join([*(ln for _, ln in f.head(line)), f.doc_id.replace("_", " ")])
    return not _COMPUTER.search(head) if _VPN.search(head) else None


def host_of(f: Reading) -> str | None:
    """The one computer the header of a log names: 'Host: WS-PROC-07 (AFG-WS-0417)', 'host=FIN-02'."""
    for n, ln in f.head()[:12]:
        if m := re.search(r"(?<!\w)(?:host(?: ?name)?|workstation|computer|machine|рабочая станция|компьютер|kompyuter|ishchi stansiya)\s*[:=]?\s*\"?([A-Za-z][\w]*(?:-[\w]+)+)(?:\s*\(([\w-]+)\))?", ln, re.I):
            f.done(n)
            return f.device(hostname=m.group(1).upper(), kind=device_kind(ln) or "workstation", tag=m.group(2))
    # 'Security log exported from PC-PURCH-02': the one name of this form in the header
    named = {m.group(1): n for n, ln in f.head()[:6] if re.search(r"(?<!\w)(?:logs?|events?|журнал\w*|событи\w*|jurnal\w*)(?!\w)", ln, re.I) for m in HOSTNAME.finditer(ln) if re.search(r"\d", m.group(1))}
    if len(named) == 1:
        (name, n), = named.items()
        f.done(n)
        return f.device(hostname=name, kind="workstation")
    return None


class _Log:
    """One system log read row by row: who is logged in does not matter, which USB stick is in the port does."""

    def __init__(self, f: Reading, vpn: bool | None = False):
        self.f, self.host, self.sticks, self.vpn = f, host_of(f), [], vpn
        self.place = f.doc_place()

    def row(self, line: int, at, what: str, user: str | None, text: str, device: str | None = None, path: str | None = None, label: str | None = None,
            place: str | None = None) -> bool:
        f = self.f
        kind = _log_kind(what, self.vpn)
        if kind is None:
            return False
        host = device or self.host
        who = f.person(user.split("\\")[-1]) if user else None
        serial = _SERIAL.search(text)
        stick = f.device(serial=serial.group(1).upper(), model=_model(text), kind="usb") if serial else None
        named = _FILE.search(path or text)
        file = f.file(named.group(0), label) if named else None
        if kind == "FILE_COPY" and not (stick or self.sticks or re.search(r"removable|usb|съ[её]мн", text, re.I)):
            kind = "FILE_ACCESS"                            # written to the disk of the computer itself
        if kind == "USB_MOUNT" and stick is None and file is not None:
            kind = "FILE_ACCESS"
        if kind == "-" or at is None or at[1]:
            f.hold(("FILE_ACCESS" if file else "LOGIN") if kind == "-" else kind, line, "a failed or refused attempt" if kind == "-" else "the row has no full date and time")
            return True
        if kind == "LOGIN" and _REMOTE.search(text) and not re.search(r"not remote|interactive/console", text, re.I):
            f.hold(kind, line, "a remote logon does not show where the person was")
            return True
        if who is None and (kind.startswith("VPN") or kind in ("LOGIN", "LOGOFF", "FILE_ACCESS", "FILE_COPY") and (host is None or _NAMED.search(text))):
            return False                                    # nobody, or somebody this line names in a way that is not understood: for a person
        if kind == "USB_MOUNT" and stick:
            self.sticks.append(stick)
        if kind == "FILE_COPY" and stick is None and len(set(self.sticks)) == 1:
            stick = self.sticks[-1]
        f.event(kind, line, at, [(who, "credential")], devices=[d for d in (host, stick) if d], file=file if kind in ("FILE_ACCESS", "FILE_COPY") else None,
                location=place if kind.startswith("VPN") else self.place if host or kind.startswith("USB") else None, summary=what.strip()[:120])
        if kind == "USB_REMOVE":
            self.sticks = [s for s in self.sticks if stick and s != stick]
        return True


# a marking written after a file: 'formula.docx [CONFIDENTIAL]'
_MARKED = re.compile(r"[\[(]\s*((?:strictly )?confidential|restricted|(?:top )?secret|(?:строго )?конфиденциально|секретно|для служебного пользования|дсп|maxfiy)\s*[\])]", re.I)


def _model(text: str) -> str | None:
    m = re.search(r"(?:device|model|устройство)\s*=\s*\"([^\"]+)\"", text, re.I) or re.search(r"(?:usb|storage|накопитель)[^\"]*\"([^\"]+)\"", text, re.I)
    return m.group(1) if m else None


def event_table(t: Table, f: Reading) -> bool:
    """A log of sessions, logons or file accesses printed as a table, with or without titles."""
    if t.head == 0:
        t = name_by_content(t, {"datetime": lambda c: (at := f.stamp(c)) and not at[1], "user": lambda c: re.fullmatch(r"(?:[A-Za-z][\w-]*\\)?[a-z][a-z0-9]*[._-][a-z0-9]+", c),
                                "action": lambda c: len(c) < 40 and _log_kind(c)})
    if t.column("user") is None or t.column("datetime", "date", "time") is None or t.column("payee", "amount", "reader") is not None:
        return False
    vpn = _vpn_log(f, t.head or t.rows[0].line)
    if t.column("action") is None:              # 'Task Category': the column with the most events of a log in it
        known = [sum(_log_kind(t.cell(r, i), vpn) is not None for r in t.rows) if name is None else 0 for i, name in enumerate(t.fields)]
        if max(known) * 3 < 2 * len(t.rows):
            return False
        t.fields[known.index(max(known))] = "action"
    if sum(_log_kind(t.value(r, "action"), vpn) is not None for r in t.rows) * 2 < len(t.rows):
        return False
    log, day = _Log(f, vpn), f.day_of_document(t.head)
    for r in t.rows:
        host = t.value(r, "device")
        named = HOSTNAME.search(host.upper()) if host else None
        device = f.device(hostname=named.group(1), kind="workstation") if named else None
        whole = " | ".join([*r.cells, *([f"serial {s}"] if (s := t.value(r, "serial")) else [])])
        marked = _MARKED.search(whole)
        if refused := next((c for c in [t.value(r, "status"), *r.cells] if len(c) < 40 and _DENIED.search(c)), None):
            kind = _log_kind(t.value(r, "action"))
            f.hold(kind if kind and kind != "-" else "LOGIN", r.line, f"refused or failed: {refused}")
            continue
        user = t.value(r, "user") or (named[0] if len(named := list(dict.fromkeys(_LOGIN_IN.findall(t.value(r, "action"))))) == 1 else "")
        log.row(r.line, row_time(f, t, r, day=day), t.value(r, "action"), user, whole, device, t.value(r, "file") or None, t.value(r, "label") or marked and marked.group(1) or None,
                f.place(t.value(r, "location")))
    return _took(f, t, "system_log")


def session_table(t: Table, f: Reading) -> bool:
    """VPN sessions: a row is one session with its start and its end."""
    if t.column("user", "person") is None or t.column("datetime") is None or t.column("ended") is None or t.column("amount", "reader") is not None \
            or not re.search(r"(?<!\w)(?:vpn|remote access|удал[её]нн\w+ доступ\w*|masofaviy kirish)(?!\w)", " ".join([*(ln for _, ln in f.head(t.head)), *t.titles, f.doc_id]), re.I):
        return False
    log = _Log(f)
    for r in t.rows:
        near, whole, place = f.lines[r.line - 1], " | ".join(r.cells), f.place(t.value(r, "location"))
        for kind, name in (("VPN session start", "datetime"), ("VPN session end", "ended")):
            title = t.titles[t.column(name)]            # 'start (UTC)'
            if (v := t.value(r, name)) and not EMPTY.match(v):
                log.row(r.line, f.stamp(v, title + " " + near), kind, t.value(r, "user", "person"), whole, place=place)
    return _took(f, t, "system_log")


_LOG_PAPER = re.compile(r"(?<!\w)(?:logs?|events?|vpn|audit(?: trail)?|security|sessions?|syslog|журнал\w*|событи\w*|аудит\w*|протокол\w* работы|jurnal\w*|hodisalar\w*|voqealar\w*)(?!\w)", re.I)
# 'Account Name: u.ergashev' of a Windows event
_ACCOUNT_NAME = re.compile(r"(?<!\w)(?:account name|user ?name|user|login|уч[её]тная запись|имя пользователя|пользователь|foydalanuvchi)\s*:\s*(?:[A-Za-z][\w-]*\\)?([A-Za-z][\w.-]*\w)", re.I)
_LOGIN_IN = re.compile(r"(?<![\w./\\@-])(?:[A-Za-z][\w-]*\\)?([a-z][a-z0-9]*[._][a-z][a-z0-9]*)(?![\w/\\-]|\.\w)")


# 'Computer: EDU-PC-11' over the rows: what this computer recorded
_ONE_HOST = re.compile(r"(?<!\w)(?:host(?: ?name)?|workstation|computer|machine|рабочая станция|компьютер|kompyuter|ishchi stansiya)\s*[:=]\s*\"?[A-Za-z]\w*(?:-\w+)+", re.I)


def event_lines(f: Reading) -> bool:
    """A log written as lines: time, what happened, with 'key=value' details or without."""
    rows = stamped_lines(f) or clocked_lines(f)
    head = " ".join([*(ln for _, ln in f.head(rows[0][0])), f.doc_id.replace("_", " ")]) if rows else ""
    named = bool(_LOG_PAPER.search(head) or _ONE_HOST.search(head))
    vpn = _vpn_log(f, rows[0][0]) if rows else None
    hits = [n for n, _, rest in rows if (named or "=" in rest) and _log_kind(rest, vpn)]
    if len(hits) < 2 or len(hits) * 2 < len(rows):
        return False
    log = _Log(f, vpn)
    for n, when, rest in rows:
        kv = {k.lower(): v.strip("\"'") for k, v in _KV.findall(rest)}
        logins = [] if kv else list(dict.fromkeys(x for x in _LOGIN_IN.findall(_FILE.sub(" ", rest))))
        user = next((kv[k] for k in _USER_KEYS if k in kv), None) or (logins[0] if len(logins) == 1 else None) or (m.group(1) if (m := _ACCOUNT_NAME.search(rest)) else None)
        what = re.split(r"\s{2,}(?=\S+\s*=)|\s+(?=\w+=)", rest)[0]
        host = kv.get("host") or kv.get("hostname") or kv.get("computer")
        device = f.device(hostname=host.upper(), kind="workstation") if host else None
        if log.row(n, f.stamp(when, f.lines[n - 1]), what, user, rest, device, kv.get("path") or kv.get("file") or kv.get("object"), kv.get("label") or kv.get("classification"),
                   next((p for where in re.findall(r"\(([^()]+)\)", rest) if (p := f.place(where))), None) if vpn else None):
            f.done(n)
    f.is_a("system_log")
    return True


# --- people, equipment ---
def _limit(value: float | None, currencies: set[str]) -> dict:
    """An approval limit as properties of a person, in the one currency the document writes it in."""
    if value is None or len(currencies) != 1:
        return {}
    return {"approval_limit_usd": value} if currencies == {"USD"} else {"approval_limit": value, "approval_limit_currency": next(iter(currencies))}


_MAIL = re.compile(r"(?<![\w.@-])([a-z][a-z0-9]*[._-]?[a-z0-9]*)@[\w-]+(?:\.[\w-]+)+", re.I)
_STAFF_PAPER = re.compile(r"(?<!\w)(?:staff|employees?|personnel|directory|telephone list|contacts?|team|organi[sz]ation chart|order|signator\w*|signing|сотрудник\w*|персонал\w*|работник\w*|справочник|контакт\w*|"
                          r"приказ\w*|штат\w*|состав|право подписи|xodim\w*|hodim\w*|buyruq\w*|jamoa|ma['’ʻʼ‘]lumotnoma\w*|shtat\w*)(?!\w)", re.I)
_MAY_SIGN = re.compile(r"(?<!\w)(?:approv\w*|authori[sz]\w*|sign\w*|limits?|payments?|утвержд\w*|согласов\w*|подпис\w*|лимит\w*|плат[её]ж\w*|tasdiq\w*|imzo\w*|limit\w*|to['’ʻʼ‘]lov\w*)(?!\w)", re.I)
_CAP = re.compile(r"(?<!\w)(?:up to|not (?:more than|over|exceeding)|limit(?: of)?|max(?:imum)?|до|не (?:более|свыше)|в пределах|лимит)\s*:?\s+((?:[A-Z]{3}\s*|[$€£]\s*)?\d[\d ,.'\u00a0\u202f]*\d(?:\s*(?:[A-Z]{3}\b|[^\W\d_][\w'’ʻʼ‘]*))?)|"
                  r"(\d[\d ,.'\u00a0\u202f]*\d\s*(?:so['’ʻʼ‘]?m|[A-Z]{3}))\s*gacha", re.I)


_WHOSE_STAFF = "the list does not say whose staff this is"


def people_lines(f: Reading) -> bool:
    """Staff written as lines: 'Akhmedov Timur, Operations Director, t.akhmedov@karvon.example', '1. Ахмедов Тимур Саидович,
    директор по операциям - до 120 000 000 сум' (of an order on who may sign payments)."""
    found = []
    for n, ln in f.unread():
        if n in f.layout.rows:
            continue
        parts = [unmarked(p) for p in re.split(r",|;|\||\s[-–—]\s|\s{2,}|:\s", re.sub(r"^\s*(?:\d{1,3}[.)]|[-•*–—])\s+", "", ln).strip())]
        if len(parts) > 1 and is_person_like(split_person(parts[0])[0]) and not re.search(r"\d", parts[1]) and len(parts[1].split()) <= 7 and (not dates_in(ln) or _hired(f, parts)):
            found.append((n, parts, ln))
    top = " ".join(ln for _, ln in f.head(found[0][0])) if found else ""
    if len(found) < 2 or sum(bool(_POST.search(parts[1])) for _, parts, _ in found) * 2 < len(found) or not _STAFF_PAPER.search(top + " " + f.doc_id.replace("_", " ")):
        return False
    org = f.doc_org(found[0][0])
    if org is None:
        f.hold("EMPLOYED_BY", found[0][0], _WHOSE_STAFF)
    for n, parts, ln in found:
        mail, cap = _MAIL.search(ln), _CAP.search(ln) if _MAY_SIGN.search(top + " " + ln) else None
        said = (cap.group(1) or cap.group(2)) if cap else ""
        login = mail.group(1).lower() if mail and norm_name(split_person(parts[0])[0]).split()[0][:3] in norm_name(mail.group(1)) else None
        title = parts[1] if re.search(r"[^\W\d_]{3}", parts[1]) and "@" not in parts[1] else None
        p = f.person(parts[0], title=title, login=login, **_limit(limit_value(said) if said else None, currencies_in(said)))
        if p and org and title:
            f.relation("EMPLOYED_BY", p, org, n, title=title, since=_hired(f, parts))
        if org or not dates_in(ln):                 # a list that does not say whose staff it is: the day has no place
            f.done(n)
    f.is_a("hr_record")
    return True


_HIRED = re.compile(r"^(?:hired|joined|employed|started|since|from|принят[аоы]?|работает|работает с|с|ishga (?:qabul qilingan|kirgan|olingan))(?!\w)", re.I)


def _hired(f: Reading, parts: list[str]) -> str | None:
    """The day a line of a list of staff says the person was hired, if it gives no other date."""
    days = [p for p in parts if dates_in(p)]
    said = [p for p in days if _HIRED.match(p) or re.search(r"\b(?:dan|дан)$", p)]
    return at[0][:10] if len(days) == len(said) == 1 and (at := f.stamp(said[0])) else None


def staff_list(t: Table, f: Reading) -> bool:
    who = t.column("person")
    if who is None or t.column("title", "limit", "user", "kin") is None or t.column("time", "datetime", "action", "reader", "amount", "checkin", "payee") is not None:
        return False
    org = f.doc_org(t.head) or f.foot_org()
    limit = t.column("limit")
    priced = currencies_in(" ".join([t.titles[limit].replace("_", " ").upper(), *(t.cell(r, limit) for r in t.rows)])) or currencies_in(f.text) if limit is not None else set()
    if org is None and t.column("title") is not None and (first := next((r.line for r in t.rows if is_person_like(split_person(t.cell(r, who))[0])), None)):
        f.hold("EMPLOYED_BY", first, _WHOSE_STAFF)
    for r in t.rows:
        login, value = t.value(r, "user").strip().lower(), t.cell(r, limit) if limit is not None else ""
        cap = limit_value(value) if value and not EMPTY.match(value) else None
        title = t.value(r, "title")
        if len(own := currencies_in(value)) == 1:
            priced = own
        may = _limit(cap, priced)
        p = f.person(t.cell(r, who), title=title if not EMPTY.match(title) else None, login=login if login and not EMPTY.match(login) else None, **may)
        if p is None:
            continue
        if may or not value or EMPTY.match(value):      # a limit whose currency nothing names stays for a person
            f.done(r.lines())
        if login and login not in f.entities[p]["aliases"]:
            f.entities[p]["aliases"].append(login)
        if org and title and not EMPTY.match(title):
            since = f.stamp(t.value(r, "hired"))
            f.relation("EMPLOYED_BY", p, org, r.line, title=title, since=since[0][:10] if since else None)
        for i, name in enumerate(t.fields):
            if name and re.fullmatch(r"kin(?:_\d)?", name) and not EMPTY.match(t.cell(r, i)):
                # the relation stands in its own column, or with the name: 'Nodira Alieva (wife)'
                cell = t.cell(r, i)
                said = t.value(r, "relation" + name[3:]) or " ".join(re.findall(r"\(([^()]+)\)", cell)) or (cell.split(":")[0] if ":" in cell else "")
                relative = f.person(cell.split(":")[-1])
                if relative and (not said or _KIN.search(said)):
                    f.relation("RELATED_TO", p, relative, r.line, kind=said.strip() or None)
    return _took(f, t, "hr_record")


_STAFF_CARD = re.compile(r"(?<!\w)(?:(?:personnel|employee|staff) (?:card|file|record)|личн\w+ (?:карточк\w*|дел\w*)|карточк\w+ (?:сотрудник\w*|работник\w*)|(?:xodim|hodim)\w* (?:varaqa\w*|kartochka\w*)|shaxsiy (?:varaqa|ish)\w*)(?!\w)", re.I)


def _each_relative(rec: Record) -> list[Pair]:
    """The relatives a card names, each with its line: several lines, or several names cut by ';', stand under one 'Relatives'."""
    def one(t: str) -> bool:
        return bool(_KIN.search(t)) and surely_person(split_person(re.split(r",|\s[-–—]\s|\(", t.split(":")[-1])[0].strip())[0])

    out = []
    for k in rec.all("kin"):
        lines = [(k.line, k.value.removesuffix(" ".join(["", *(t for _, t in k.more)]))), *k.more]
        cut = ([(n, t.strip()) for n, whole in lines for t in re.split(sep, whole) if t.strip(" ,;")] for sep in (r";", r";|,\s+(?=[^\W\d_a-zа-яё])"))
        each = next((told for told in cut if len(told) > 1 and all(one(t) for _, t in told)), None)
        out += [Pair(n, k.key, t, "kin", n) for n, t in each] if each else [k]
    return out


def staff_card(rec: Record, f: Reading) -> bool:
    """A personnel card: 'Full name: ...', 'Position: ...', 'Approval limit: ...'."""
    who = rec.get("person", "account_holder")
    if who is None or rec.get("title", "limit", "kin") is None or rec.get("amount", "reader", "checkin", "payee", "reg_no") is not None:
        return False
    title, login, limit, org = rec.get("title"), rec.get("user"), rec.get("limit"), rec.get("company", "organisation")
    cap = limit_value(limit.value) if limit and not EMPTY.match(limit.value) else None
    name = login.value.strip().lower() if login and re.fullmatch(r"[\w.-]+", login.value.strip()) else None
    p = f.person(who.value, title=title.value if title and not EMPTY.match(title.value) else None, login=name,
                 **_limit(cap, (currencies_in(limit.value) or currencies_in(limit.key.upper()) or currencies_in(f.text)) if limit else set()))
    if p is None:
        return False
    if name and name not in f.entities[p]["aliases"]:
        f.entities[p]["aliases"].append(name)
    employer = f.org(org.value) if org and not EMPTY.match(org.value) else f.doc_org(rec.first + 1)
    if employer is None and rec.title and _STAFF_CARD.search(rec.title):     # 'Карвон Логистик, личная карточка работника № 14'
        employer = f.org(re.split(r"[,:|]|\s[-–—]\s", rec.title)[0]) if not _STAFF_CARD.search(re.split(r"[,:|]|\s[-–—]\s", rec.title)[0]) else None
    if employer and title:
        since = f.stamp(d.value) if (d := rec.get("hired")) else None
        f.relation("EMPLOYED_BY", p, employer, org.line if org else title.line, title=title.value, since=since[0][:10] if since else None)
    elif title:
        f.hold("EMPLOYED_BY", title.line, "the card does not say who the employer is")
    for k in _each_relative(rec):
        said = " ".join(re.findall(r"\(([^()]+)\)", k.value)) or (k.value.split(":")[0] if ":" in k.value else "") or (tie.value if (tie := rec.get("relation")) else "")
        if (relative := f.person(re.split(r",|;", k.value.split(":")[-1])[0])) and (_KIN.search(said) or _KIN.search(k.value) or not said):
            f.relation("RELATED_TO", p, relative, k.line, kind=(m.group(0).lower() if (m := _KIN.search(said or k.value) or _KIN.search(k.key)) else None))
    f.done(range(rec.first, rec.last + 1))
    f.is_a("hr_record")
    return True


def relatives_table(t: Table, f: Reading) -> bool:
    """The relatives of one employee: 'Relation | Name | Place of work', with the employee named above."""
    tie, who = t.column("relation"), t.column("person", "kin")
    if tie is None or who is None or t.column("title", "user") is not None and t.column("kin") is not None:
        return False
    head = [p for n, ln in f.head(t.head) for p in pairs_in(ln, n) if p.field in ("person", "declarant", "user", "surname")]
    person = f.person(re.split(r",|\s{2,}", head[-1].value)[0]) if head else _heading(f, t.head)
    if person is None or not any(_KIN.search(t.cell(r, tie)) for r in t.rows):
        return False
    for r in t.rows:
        relative, kind = f.person(t.cell(r, who)), _KIN.search(t.cell(r, tie))
        if relative is None or kind is None:
            continue
        f.relation("RELATED_TO", person, relative, r.line, kind=kind.group(0).lower())
        work = t.value(r, "company", "organisation")
        role = next((k for k, pat in _TIE_TITLE if pat.search(" ".join(r.cells))), None)
        if role and len(companies_in(work)) == 1 and not re.search(r"(?<!\w)(?:former|бывш\w*|sobiq)(?!\w)", work, re.I):
            f.relation(role, relative, f.org(companies_in(work)[0]), r.line, share_pct=_share(work) if role == "OWNS" else None)
    if head:
        f.done(head[-1].line)
    return _took(f, t, "hr_record")


def equipment_record(rec: Record, f: Reading) -> bool:
    """A handover act: 'Equipment: USB stick', 'Serial number: ...', 'Issued to: ...'."""
    thing, serial, who = rec.get("device", "device_type", "company", "text"), rec.get("serial"), rec.get("assigned")
    if who is None or thing is None and serial is None or rec.get("amount", "time") is not None:
        return False
    about = " ".join(p.value for p in rec.pairs if p not in (serial, who) and p.field not in ("issued", "date", "location", "status", "returned"))
    kind = device_kind(about)
    host = HOSTNAME.search(about) if kind in ("workstation", "laptop", None) and not serial else None
    model = re.sub(r"^.*?(?:накопитель|drive|stick|диск|ноутбук|laptop)\s*(?:\([^()]*\))?\s*", "", thing.value, flags=re.I).strip() if thing else None
    dev = f.device(hostname=host.group(1) if host else None, serial=serial.value.strip() if serial else None, model=model or None, kind=kind)
    person, back = f.person(who.value), rec.get("returned")
    if dev is None or person is None:
        return False
    if not (back and dates_in(back.value)) and not (rec.get("status") and re.search(r"(?<!not )returned|written off|^возвращ|списан|qaytarilgan", rec.get("status").value, re.I)):
        since = f.stamp(d.value) if (d := rec.get("issued", "date")) else None
        f.relation("ISSUED_TO", dev, person, who.line, since=since[0][:10] if since else None)
    if (at := rec.get("location")) and (lid := f.place(at.value)):
        f.relation("LOCATED_IN", dev, lid, at.line)
    f.done(range(rec.first, rec.last + 1))
    f.is_a("hr_record")
    return True


_ACT = re.compile(r"(?<!\w)(?:акт\w*(?: №? ?\S+)? (?:о )?(?:при[её]м\w*|передач\w*|выдач\w*)|ведомость выдачи|hand-?over|hand over|issue (?:note|slip|record)|equipment (?:issue|receipt)|acceptance (?:act|certificate|record)|"
                  r"(?:topshir\w*|qabul\w*|berish)(?:[- ][\w'’ʻʼ‘-]+){0,3} dalolatnoma\w*|dalolatnoma\w*)(?!\w)", re.I)
_ITEM = re.compile(r"^\s*(?:\d{1,2}[.)]|[-•*–—])\s+(\S.*)$")


def handover_act(f: Reading) -> bool:
    """One act for several things: who received them stands once, the things are a numbered list with serial numbers."""
    top = [ln for ln in f.lines if ln.strip()][:5]
    to = next((p for p in f.layout.pairs if p.field == "assigned"), None)
    if to is None or not _ACT.search(" ".join(top)):
        return False
    person, day, found = f.person(to.value), f.day_of_document(), False
    day = day or next((at[0][:10] for ln in top if (at := f.stamp(ln))), None)
    for n, ln in enumerate(f.lines, 1):
        m = _ITEM.match(ln) or (re.match(r"^\s*(\S.*)$", ln) if device_kind(ln) and _SERIAL.search(ln) else None)
        if m is None or n in f.read or n in f.layout.rows:
            continue
        serial, kind = _SERIAL.search(m.group(1)), device_kind(m.group(1))
        host = HOSTNAME.search(m.group(1)) if kind in ("workstation", "laptop") and not serial else None
        if serial is None and host is None:
            continue
        model = re.split(r"[,;(]|\s[-–—]\s", m.group(1)[:serial.start()] if serial else m.group(1))[0]
        model = re.sub(r"^.*?(?:накопитель|drive|stick|диск|ноутбук|laptop|noutbuk|fleshka)\s*", "", model, flags=re.I).strip(" ,.-") or None
        dev = f.device(hostname=host.group(1) if host else None, serial=serial.group(1).upper() if serial else None, model=model, kind=kind)
        f.relation("ISSUED_TO", dev, person, n, since=day)
        found = True
        f.done(n)
    if found:
        f.done(to.line)
        _dated(f)
        f.is_a("hr_record")
    return found


_CARRIED_OUT = re.compile(r"(?<!\w)(?<!not )(?<!не )(?:executed|processed|completed|settled|booked|value given|исполнен\w*|проведен\w*|провед[её]н\w*|зачислен\w*|списан\w*|bajarildi|bajarilgan|o['’ʻʼ‘]tkazildi)(?!\w)", re.I)


def payment_record(rec: Record, f: Reading) -> bool:
    """A payment order or a transfer confirmation: payer, payee, their accounts, the amount and the date."""
    a, b, amount = rec.get("payer", "account_holder"), rec.get("payee", "counterparty"), rec.get("amount", "debit")
    src, dst = rec.get("payer_account", "account"), rec.get("other_account")

    def with_name(p):                               # 'Debit account: 1180 0000 4455 6677, Green Seed Trade LLC'
        rest = re.split(r"[,;()]|\s{2,}", p.value, maxsplit=1)[1:] if p else []
        return replace(p, value=rest[0].strip(" ()")) if rest and account_in(p.value) and re.search(r"[^\W\d_]{2}", rest[0]) else None

    a, b = a or with_name(src), b or with_name(dst)
    when = rec.get("datetime", "date", "posted_at")
    # 'Исполнено банком 02.11.2026 в 16:05' says it best; the day of the order itself may stand only in its title
    carried = next((Pair(n, "", ln, "datetime", n) for n, ln in enumerate(f.lines[rec.last:rec.last + 4], rec.last + 1) if _CARRIED_OUT.search(ln) and f.stamp(ln)), None)
    when = carried or when or next((Pair(n, "", ln, "date", n) for n, ln in enumerate(f.lines[:rec.first], 1) if n >= rec.first - 2 and re.search(r"(?<!\w)(?:order|поручени\w*|topshiriq\w*)(?!\w)", ln, re.I)
                                    and len(dates_in(ln)) == 1), None)
    if a is None or b is None or amount is None or rec.get("approver") is not None:
        return False
    sa, sb = (f.account(src.value) if src else None) or f.account(a.value), (f.account(dst.value) if dst else None) or f.account(b.value)
    pa, pb = f.party(a.value, sa is not None), f.party(b.value, sb is not None)
    if sa:
        f.relation("HOLDS", pa, sa, src.line if src else a.line)
    if sb:
        f.relation("HOLDS", pb, sb, dst.line if dst else b.line)
    value, at = amount_in(amount.value), f.stamp(when.value) if when else None
    whole = "\n".join(f.lines[rec.first - 1:min(rec.last + 4, len(f.lines))])
    f.done(range(rec.first, rec.last + 1), when.line if when else [])
    f.is_a("bank_statement")
    why = ("the form gives no date or no single amount" if value is None or at is None else "the form names no account of one side" if not sa or not sb else
           f"not carried out: {m.group(0)}" if (m := _NOT_DONE.search(whole) or _DENIED.search(whole)) else
           "a payment order says what was to be paid, not that the bank paid it" if not _CARRIED_OUT.search(whole) else "")
    if why:
        f.hold("PAYMENT", amount.line, why)
    else:
        f.event("PAYMENT", amount.line, at, [(pa, "payer"), (pb, "payee")], amount=value, currency=f.currency(amount.line, amount.value, amount.key), from_account=sa, to_account=sb,
                _text=" | ".join(p.value for p in rec.pairs))
    return True


def equipment_list(t: Table, f: Reading) -> bool:
    if t.column("assigned", "person") is None or t.column("serial") is None and t.column("device", "device_type") is None or t.column("amount", "time", "reader", "action") is not None:
        return False
    used = {i for i in (t.column("serial"), t.column("assigned", "person"), t.column("issued"), t.column("location"), t.column("status"), t.column("returned")) if i is not None}
    for r in t.rows:
        about = " ".join(t.cell(r, i) for i, n in enumerate(t.fields) if i not in used and n in ("device", "device_type", "text", "device_2"))
        if device_kind(about) is None:          # 'Наименование' is also the title of a company's name: look in every other column
            about = " ".join([about, *(c for i, n in enumerate(t.fields) if i not in used and n != "reference" and re.search(r"[^\W\d_]{2}", c := t.cell(r, i)))])
        kind, serial = device_kind(about), t.value(r, "serial").strip()
        host = HOSTNAME.search(about) if kind in ("workstation", "laptop", None) else None
        tag = next((t.cell(r, i) for i, n in enumerate(t.fields) if i not in used and n in (None, "reference") and re.fullmatch(r"(?=.*\d)[\w-]{3,}", t.cell(r, i))), None)
        model = re.sub(r"^.*?(?:накопитель|drive|stick|диск|ноутбук|laptop)\s*(?:\([^()]*\))?\s*", "", t.value(r, "device") or about, flags=re.I).strip() or None
        dev = f.device(hostname=host.group(1) if host else None, serial=serial if serial and not EMPTY.match(serial) else None, model=model, kind=kind, tag=tag)
        if dev is None:
            continue
        status = re.sub(r"\bnot returned\b|не возвращ\w*|qaytarilmagan", "", t.value(r, "status") + " " + t.value(r, "returned"), flags=re.I)
        back = re.search(r"returned|written off|lost|возвращ|списан|утер|qaytarilgan", status, re.I) or dates_in(t.value(r, "returned"))
        who = f.person(t.value(r, "assigned", "person"))
        if who and not back:
            since = f.stamp(t.value(r, "issued", "date"))
            f.relation("ISSUED_TO", dev, who, r.line, since=since[0][:10] if since else None)
        if (v := t.value(r, "location")) and (lid := f.place(v)):
            f.relation("LOCATED_IN", dev, lid, r.line)
    return _took(f, t, "hr_record")


def file_record(rec: Record, f: Reading) -> bool:
    """A file and its marking: 'Path .... \\\\fs01\\pricing\\x.xlsx', 'Classification .. CONFIDENTIAL'."""
    path, label = rec.get("file"), rec.get("label")
    if path is None or label is None or f.file(path.value, label.value) is None:
        return False
    f.done(path.line, label.line)
    return True


def device_places(f: Reading) -> None:
    """'Workstation FIN-02 stands in the fund office': a line that names one computer and one place of the case."""
    hosts = {e["id"]: e["props"].get("hostname") for e in f.entities.values() if e["type"] == "Device" and e["props"].get("hostname")}
    for n, ln in f.unread():
        named = [d for d, h in hosts.items() if re.search(rf"(?<![\w-]){re.escape(h)}(?![\w-])", ln, re.I)]
        if len(named) == 1 and (lid := f.place(ln)):
            f.relation("LOCATED_IN", named[0], lid, n)
            f.done(n)


# --- registers of companies ---
_SHARES = re.compile(r"(?<!\d)(\d+)\s+(?:[a-z]+ )?shares?\s+(?:out )?of\s+(\d+)|(?<!\d)(\d+)\s+(?:дол\w+|акци\w+)\s+из\s+(\d+)", re.I)


def _share(text: str) -> float | None:
    if (k := _SHARES.search(text)) and (whole := int(k.group(2) or k.group(4))) and (part := int(k.group(1) or k.group(3))) <= whole:
        return round(100 * part / whole, 2) if 100 * part % whole else 100 * part // whole      # '100 ordinary shares of 100'
    m = _SHARE.search(text)
    v = float(m.group(1).replace(",", ".")) if m else None
    return None if v is None or v > 100 else int(v) if v == int(v) else v


# 'Sam Art LLC (registration number 4410023) was registered on 14 May 2024'
_WAS_REGISTERED = re.compile(r"(?<!\w)(?:(?:was|is|has been) (?:duly )?(?:registered|incorporated|founded|established)(?: on)?|incorporated on|зарегистрирован[оаы]?|учрежден[оаы]?|"
                             r"ro['’ʻʼ‘]yxat(?:ga olingan|dan o['’ʻʼ‘]tgan|ga olindi))(?!\w)", re.I)


def _registered_sentences(f: Reading) -> list[Pair]:
    """The name, the number and the day of a company that an extract tells in a sentence, as fields."""
    out = []
    for n, ln in f.unread():
        names = companies_in(ln)
        if len(names) != 1 or not _WAS_REGISTERED.search(ln) or n in f.layout.rows or len({d for d in dates_in(ln) if d[0] and d[1]}) != 1:
            continue
        number = re.search(r"(?:number|no\.?|№|инн|stir|raqami)\s*:?\s*((?=[\w/-]*\d)[\w/-]{4,})", ln, re.I)
        out += [Pair(n, "company", names[0], "company", n), *([Pair(n, "registration number", number.group(1), "reg_no", n)] if number else []),
                Pair(n, "registered on", ln, "registered_on", n)]
    return out


def company_register(f: Reading) -> bool:
    pairs = f.layout.pairs
    if not any(p.field == "company" for p in pairs) and (told := _registered_sentences(f)):
        pairs = sorted([*told, *pairs], key=lambda p: p.line)
    firsts = [i for i, p in enumerate(pairs) if p.field == "company" or p.field in ("person", "account_holder") and company(re.split(r"[(«\"]", p.value)[0].strip() or p.value)[1]
              and re.match(r"(?:full )?name|наименование|полное", title_key(p.key))]
    taken = False
    for k, i in enumerate(firsts):
        part = pairs[i:firsts[k + 1] if k + 1 < len(firsts) else len(pairs)] if len(firsts) > 1 else [pairs[i], *pairs[:i], *pairs[i + 1:]]
        end = max(p.last for p in part) if k + 1 < len(firsts) else len(f.lines)
        by = {}
        for p in part:
            by.setdefault(p.field, []).append(p)
        if not (by.get("reg_no") or by.get("registered_on")) or not (by.get("registered_on") or by.get("director") or by.get("owner")):
            continue
        org = f.org(part[0].value)
        if org is None:
            continue
        taken = True
        f.done(part[0].line)
        props = f.entities[org]["props"]
        if by.get("reg_no"):
            props.setdefault("reg_no", by["reg_no"][0].value.split("  ")[0].strip())
            f.done(by["reg_no"][0].line)
        on = by.get("registered_on", [None])[0]
        if on and (at := f.stamp(on.value)):
            props.setdefault("registered_on", at[0][:10])
            f.event("REGISTRATION", on.line, (at[0][:10], 720), [(org, "party")])
            f.done(on.line)
        roles: dict[str, list[str]] = {"director": [], "owner": []}
        for p in by.get("director", []):
            if who := f.person(p.value) or f.org(p.value):
                since = f.stamp(p.value)
                if who.startswith("person:"):
                    f.relation("DIRECTOR_OF", who, org, p.line, since=since[0][:10] if since else None,
                               title=p.key if title_key(p.key) not in ("director", "directors", "директор", "direktor") else None)
                    roles["director"].append(who)
                f.done(range(p.line, p.last + 1))
        for name, text, line in [x for p in by.get("owner", []) for x in _each_owner(p)] + _listed_owners(f, part, end):
            name = re.split(r"\s[-–—]{1,2}\s", re.sub(r"\([^()]*\)", " ", name))[0]
            who = f.person(name.split(",")[0]) or f.org(name)
            if who and who != org:
                f.relation("OWNS", who, org, line, share_pct=_share(text))
                roles["owner"].append(who)
                f.done(line)
        for p in [*by.get("bank", []), *by.get("account", []), *by.get("other_account", [])]:
            if acct := f.account(p.value):
                bank = re.split(r",|\bIBAN\b", p.value)[0].strip() if p.field == "bank" else None
                f.entities[acct]["props"].update({k: v for k, v in (("bank", bank), ("currency", next(iter(currencies_in(p.value)), None))) if v})
                f.relation("HOLDS", org, acct, p.line)
                f.done(p.line)
        _filed_in_person(f, org, roles, part[0].line, end)
    if taken:
        f.is_a("registry_extract")
    return taken


def _each_owner(p: Pair) -> list[tuple[str, str, int]]:
    """(name, text, line) of the owners in one field: one, or one under the other, each with its share."""
    first = p.value
    for _, text in reversed(p.more):
        first = first[:-len(text)].strip() if first.endswith(text) else first
    each = [(first, p.line), *((text, n) for n, text in p.more)]
    if p.more and all(_share(text) is not None for text, _ in each):
        return [(re.split(r"\s[-–—]\s|\.{2,}|\s{2,}|,(?=\s*\d)", re.sub(r"^\s*\d{1,2}[.)]\s*", "", text))[0], text, n) for text, n in each]
    return [(p.value, p.value, p.line)]


def register_table(t: Table, f: Reading) -> bool:
    """Companies as rows: 'Company | Reg. no. | Registered | Director | Shareholder (share)'."""
    name, number, on, boss, own = (t.column(*x) for x in (("company",), ("reg_no",), ("registered_on",), ("director",), ("owner",)))
    if name is None or number is None and on is None or on is None and boss is None and own is None or t.column("amount", "payee", "user", "assigned") is not None:
        return False
    for r in t.rows:
        org = f.org(t.cell(r, name))
        if org is None:
            continue
        props = f.entities[org]["props"]
        if number is not None and re.search(r"\d", t.cell(r, number)):
            props.setdefault("reg_no", t.cell(r, number))
        if on is not None and (at := f.stamp(t.cell(r, on))):
            props.setdefault("registered_on", at[0][:10])
            f.event("REGISTRATION", r.line, (at[0][:10], 720), [(org, "party")])
        for i, rel in ((boss, "DIRECTOR_OF"), (own, "OWNS")):
            for one in re.split(r"[;,](?![^()]*\))|\s(?:and|и|va)\s", t.cell(r, i)) if i is not None else ():
                bare = re.sub(r"\([^()]*\)|\d+(?:[.,]\d+)?\s*%", " ", one).strip(" -–—")
                who = f.person(bare) or (f.org(bare) if rel == "OWNS" and not EMPTY.match(bare) else None)
                if who and who != org:
                    f.relation(rel, who, org, r.line, share_pct=_share(one) if rel == "OWNS" else None)
        if acct := f.account(t.value(r, "account", "other_account")):
            f.relation("HOLDS", org, acct, r.line)
    return _took(f, t, "registry_extract")


def _listed_owners(f: Reading, part, end: int) -> list[tuple[str, str, int]]:
    """Owners under a heading: 'Shareholders' and then 'Malika Yusupova ...... 60 %' on each line."""
    out, on = [], False
    for n in range(part[0].line, end + 1):
        ln = f.lines[n - 1]
        if not ln.strip():
            continue
        alone = not pairs_in(ln, n) and len(ln.split()) <= 4
        if alone and field_of(ln.strip(" :")) == "owner":
            on = True
            f.done(n)
            continue
        if on and _share(ln) is not None:
            out.append((re.split(r"\.{2,}|\s{2,}", ln.strip())[0], ln, n))
        elif on:
            on = False
    return out


_ROLE_WORD = (("owner", r"founder|shareholder|owner|учредител\w*|участник\w*|ta['’ʻʼ‘]?sischi\w*|muassis\w*"), ("director", r"director|manager|директор\w*|руководител\w*|direktor\w*|rahbar\w*"))


def _filed_in_person(f: Reading, org: str, roles: dict, first: int, last: int) -> None:
    """'submitted 16.03.2026 at 10:20 by the founder in person', 'документы поданы директором лично ...'."""
    def indent(n):
        return len(f.lines[n - 1]) - len(f.lines[n - 1].lstrip())

    blocks, cur = [], []
    for n in range(first, last + 1):                    # a line and the indented lines that go on under it; a date opens a new entry
        ln = f.lines[n - 1]
        if cur and ln.strip() and indent(n) > indent(cur[0]) + 1 and not pairs_in(ln, n) and not re.match(r"\s*\d{1,4}[./-]\d{1,2}[./-]\d{2,4}\b", ln):
            cur.append(n)
        else:
            blocks.append(cur)
            cur = [n] if ln.strip() else []
    channel = None
    for b in [*blocks, cur]:
        text = " ".join(f.lines[n - 1].strip() for n in b)
        if not _IN_PERSON.search(text):
            continue
        at = f.stamp(text, zone=f.local_zone)
        place = f.place(text)
        if at is None or at[1]:
            channel = channel or place                  # 'Registration channel: in person, Service Centre No. 3'
            f.done(b if place else [])
            continue
        named = {p for names in roles.values() for p in names if all(w in norm_name(text).split() for w in norm_name(f.entities[p]["name"]).split()[:2])}
        role = next((r for r, pat in _ROLE_WORD if re.search(rf"(?<!\w)(?:{pat})(?!\w)", text, re.I)), None)
        who = named if len(named) == 1 else set(roles[role]) if role else set(roles["owner"]) | set(roles["director"])
        line = next((n for n in b if re.search(r"\d:\d{2}", f.lines[n - 1])), b[0])
        if len(who) != 1:
            f.hold("IN_PERSON_FILING", line, "the record does not say which person came")
        else:
            f.event("IN_PERSON_FILING", line, at, [(next(iter(who)), "actor"), (org, "party")], location=place or channel or f.doc_place(first + 1))
        f.done(b)


# --- stays, trips, visits ---
_HOTEL = re.compile(r"(?<!\w)(?:hotel|guest\w*|folio|inn|hostel|гостиниц\w*|отел\w*|гост[ьяей]\w*|mehmonxona\w*|mehmon\w*)(?!\w)", re.I)


def _stay(f: Reading, line: int, guest: str, came: str, left: str, place: str | None, near: str) -> None:
    who, a, b = f.person(guest), f.stamp(came, near, zone=f.local_zone), f.stamp(left, near, zone=f.local_zone)
    if who is None or a is None or b is None:
        f.hold("STAY", line, "the record lacks " + ("the guest's name" if who is None else "the arrival" if a is None else "the departure"))
        return
    f.event("STAY", line, a, [(who, "guest")], end_at=b[0], location=place)


def guest_table(t: Table, f: Reading) -> bool:
    if t.column("person") is None or t.column("checkin") is None or t.column("checkout") is None or not _HOTEL.search(" ".join(ln for _, ln in f.head()) + " ".join(t.titles)):
        return False
    place = f.doc_place(t.head)
    for r in t.rows:
        _stay(f, r.line, t.value(r, "person"), t.value(r, "checkin"), t.value(r, "checkout"), place, f.lines[r.line - 1])
    return _took(f, t, "travel_record")


# a person's name that stands on a line by itself: 'Mr Timur Akhmedov', 'AKHMEDOV / TIMUR MR'
def alone(f: Reading) -> Pair | None:
    """The one person whose name stands alone on a line, or None if there are several or none."""
    found = {}
    for n, ln in enumerate(f.lines, 1):
        s = ln.strip()
        if s and not re.search(r"[\d:|;]", s) and len(s) < 60:
            name = split_person(s)[0]
            if surely_person(name) or name != s and is_person_like(name) and _TITLED.search(s):
                found.setdefault(norm_name(name), Pair(n, "name", s, "person", n))
    return next(iter(found.values())) if len(found) == 1 else None


_TITLED = re.compile(r"(?<!\w)(?:mr|mrs|ms|miss|dr|г-н|г-жа|господин|госпожа|гр|janob|xonim)(?!\w)", re.I)
_BOOKING = re.compile(r"(?<!\w)(?:reservation|booking|voucher|бронировани\w*|бронь|ваучер\w*|bron\w*)(?!\w)", re.I)
_STAYED = re.compile(r"(?<!\w)(?:folio|invoice|bill|receipt|paid|checked|actual\w*|stayed|guest register|сч[её]т|квитанци\w*|оплачен\w*|фактическ\w*|прожива\w*|заселил\w*|заехал\w*|hisob|to['’ʻʼ‘]langan|yashagan)(?!\w)", re.I)


def _only_booked(f: Reading, text: str) -> bool:
    """A reservation says when a guest was expected, not that the guest came."""
    top = " ".join([ln for ln in f.lines if ln.strip()][:4])
    return bool(_BOOKING.search(top)) and not _STAYED.search(top) and not _STAYED.search(text)


def guest_record(rec: Record, f: Reading) -> bool:
    who, came, left = rec.get("person"), rec.get("checkin"), rec.get("checkout")
    if came is None or left is None or not _HOTEL.search(f.text) or (who := who or alone(f)) is None:
        return False
    if _only_booked(f, f.text):
        f.hold("STAY", came.line, "a reservation: it does not show that the guest came")
        f.done(who.line, came.line, left.line)
        f.is_a("travel_record")
        return True
    _stay(f, came.line, who.value, came.value, left.value, f.doc_place() or f.place(rec.title), "\n".join(f.lines[rec.first - 1:rec.last + 3]))
    f.done(who.line, came.line, left.line)
    f.is_a("travel_record")
    return True


_FLIGHT = re.compile(r"(?<![\w-])([A-Z][A-Z0-9]|[0-9][A-Z])\s?-?(\d{2,4})(?![\w-])")
_DEP = re.compile(r"(?<!\w)(?:dep(?:arture|arts?|arted)?|take-?off|off-block|вылет\w*|отправлени\w*|uchish|jo['’ʻʼ‘]nash)(?!\w)\.?", re.I)
_ARR = re.compile(r"(?<!\w)(?:arr(?:ival|ives?|ived)?|landing|landed|прил[её]т\w*|прибыти\w*|посадк\w*|qo['’ʻʼ‘]nish)(?!\w)\.?", re.I)
_FLOWN = re.compile(r"(?<!\w)(?:flown|boarded|used|полёт выполнен|вылетел\w*|uchgan)(?!\w)", re.I)
_NOT_FLOWN = re.compile(r"(?<!\w)(?:no[ -]?show|not flown|unused|refunded|cancel\w*|open for use|неявк\w*|не использован\w*|bekor qilin\w*)(?!\w)", re.I)


_UNKNOWN_ZONE = "the time zone of {} is not known: add the city to the settings of the case"
_NEXT_DAY = re.compile(r"(?<!\w)(?:\+\s?1(?: day)?|(?:the )?next day|на следующ\w+ день|следующего дня|ertasi kuni)(?!\w)", re.I)


def _passenger(f: Reading):
    return next((p for p in f.layout.pairs if re.search(r"(?<!\w)(?:passenger|travell?er|пассажир\w*|yo lovchi)(?!\w)", title_key(p.key)) and is_person_like(split_person(p.value)[0])), None) \
        or next((p for p in f.layout.pairs if p.field == "person" and is_person_like(split_person(p.value)[0])), None) or alone(f)


def _ends(f: Reading, text: str) -> list[str]:
    """Time zones of the two ends of a flight, by the codes of the airports or else by the cities the case knows."""
    codes = airport_zones(text)
    return codes[:2] if len(codes) >= 2 else f.zones(text)[:2]


def _after(a, b, text: str):
    """The arrival, a day later if the ticket says so; None if it is not after the departure."""
    start, end = datetime.fromisoformat(a[0]), datetime.fromisoformat(b[0])
    if end <= start and _NEXT_DAY.search(text):
        end += timedelta(days=1)
    return (end.isoformat(), b[1]) if end > start else None


def flight_table(t: Table, f: Reading) -> bool:
    """A ticket or a list of passengers as a table: 'Flight | From | To | Departure | Arrival'."""
    number, dep, arr = t.column("flight"), t.column("departs", "checkout", "came"), t.column("arrives", "checkin", "went")
    if number is None or dep is None or arr is None:
        return False
    holder, col = _passenger(f), t.column("person")
    if holder is None and col is None:
        return False
    route = [t.column("origin"), t.column("destination")]
    for r in t.rows:
        near, whole = f.lines[r.line - 1], " | ".join(r.cells)
        m, who = _FLIGHT.search(t.cell(r, number)), f.person(t.cell(r, col)) if col is not None else f.person(holder.value)
        day = at[0][:10] if (at := f.stamp(t.value(r, "date"))) else None
        places = [t.cell(r, i) for i in route] if None not in route else []
        known = [next(iter(airport_zones(p) or f.zones(p)), None) for p in places] or (_ends(f, t.value(r, "route", "location") or whole) + [None, None])[:2]
        missing = next((p for p, z in zip(places, known) if z is None), "") if not (f.declared or zones_in(near, f.places)) else ""
        a, b = f.stamp(t.cell(r, dep), near, day=day, zone=known[0]), f.stamp(t.cell(r, arr), near, day=day, zone=known[1])
        b = _after(a, b, whole) if a and b and not a[1] and not b[1] else None
        why = ("the row names no passenger" if who is None else "the row gives no flight number" if m is None else
               f"the ticket was not used: {x.group(0)}" if (x := _NOT_FLOWN.search(whole)) else _UNKNOWN_ZONE.format(missing) if missing else
               "the row gives no departure and a later arrival" if b is None else "")
        if why:
            f.hold("FLIGHT", r.line, why)
        else:
            f.event("FLIGHT", r.line, a, [(who, "passenger")], end_at=b[0], location="flight:" + (m.group(1) + m.group(2)).lower())
    if holder:
        f.done(holder.line)
    return _took(f, t, "travel_record")


def flight_lines(f: Reading) -> bool:
    """An itinerary with one line for each flight: '06 NOV 2026  A9 8722  Tashkent (TAS) 13:10 - Tbilisi (TBS) 15:25'."""
    passenger, rows = _passenger(f), []
    for n, ln in f.unread():
        days = [d for d in dated(ln) if d[2] and d[3]]
        rest = "".join(" " if any(a <= i < b for a, b, *_ in days) else c for i, c in enumerate(ln))
        times = list(re.finditer(r"(?<![\d:.])\d{1,2}:\d{2}(?![\d:])", rest))
        if n not in f.layout.rows and 1 <= len({d[2:] for d in days}) <= 2 and len(times) == 2 and (m := _FLIGHT.search(rest)):
            rows.append((n, ln, days, times, m))
    if passenger is None or not rows or (who := f.person(passenger.value)) is None:
        return False
    for n, ln, days, times, m in rows:
        (_, _, y, mo, d), (_, _, y2, mo2, d2) = days[0], days[-1]
        ends = (_ends(f, ln) + [None, None])[:2]
        a = f.stamp(times[0].group(0), ln, day=f"{y:04d}-{mo:02d}-{d:02d}", zone=ends[0])
        b = f.stamp(times[1].group(0), ln, day=f"{y2:04d}-{mo2:02d}-{d2:02d}", zone=ends[1])
        landed = _after(a, b, ln) if a and b else None
        why = (f"the ticket was not used: {x.group(0)}" if (x := _NOT_FLOWN.search(ln)) else _UNKNOWN_ZONE.format("one of the two airports") if None in ends and not (f.declared or zones_in(ln, f.places)) else
               "the line gives no departure and a later arrival" if landed is None else "")
        if why:
            f.hold("FLIGHT", n, why)
        else:
            f.event("FLIGHT", n, a, [(who, "passenger")], end_at=landed[0], location="flight:" + (m.group(1) + m.group(2)).lower())
        f.done(n)
    f.done(passenger.line)
    f.is_a("travel_record")
    return True


def flight_record(f: Reading) -> bool:
    """A ticket or boarding record: one passenger, flights with a departure and an arrival."""
    passenger = _passenger(f)
    starts = [n for n, ln in enumerate(f.lines, 1) if _FLIGHT.search(ln) and n not in f.layout.rows]
    if passenger is None or not starts or not (_DEP.search(f.text) and _ARR.search(f.text)):
        return False
    who, found = f.person(passenger.value), False
    for i, n in enumerate(starts):
        last = starts[i + 1] - 1 if i + 1 < len(starts) else len(f.lines)
        block = range(n, next((k for k in range(n + 1, last + 1) if not f.lines[k - 1].strip()), last + 1))
        m, times = _FLIGHT.search(f.lines[n - 1]), {}
        text = "\n".join(f.lines[k - 1] for k in block)
        ends = (_ends(f, text) + [None, None])[:2]
        named = {d for d in dates_in(text) if d[0] and d[1]}            # 'Рейс HY-054, 14 сентября 2026, вылет 06:45, прилёт 07:40'
        the_day = "%04d-%02d-%02d" % next(iter(named)) if len(named) == 1 else None
        for k in block:
            marks = sorted([(x.start(), x.end(), "dep") for x in _DEP.finditer(f.lines[k - 1])] + [(x.start(), x.end(), "arr") for x in _ARR.finditer(f.lines[k - 1])])
            for j, (_, end, what) in enumerate(marks):
                piece = f.lines[k - 1][end:marks[j + 1][0] if j + 1 < len(marks) else None]
                day = times[what][0][0][:10] if what in times else the_day
                zone = (airport_zones(piece) or f.zones(piece) or [ends[what == "arr"]])[0]
                if (at := f.stamp(piece, day=day, zone=zone)) and not at[1]:
                    actual = bool(re.search(r"(?<!\w)(?:actual|фактич\w*|haqiqiy)(?!\w)", f.lines[k - 1], re.I))
                    if what not in times or actual:
                        keep = f.stamp(piece + " " + _zone_of(f, times[what][0][0]), day=day) if what in times and not re.search(r"UTC|GMT", piece) else None
                        times[what] = (keep or at, k)
        number = (m.group(1) + m.group(2)).lower()
        if who is None or "dep" not in times or "arr" not in times:
            continue
        found = True
        line, landed = times["dep"][1], _after(times["dep"][0], times["arr"][0], text)
        if _NOT_FLOWN.search(text):
            f.hold("FLIGHT", line, "the ticket was not used")
        elif landed is None:
            f.hold("FLIGHT", line, "the arrival is not after the departure")
        else:
            f.event("FLIGHT", line, times["dep"][0], [(who, "passenger")], end_at=landed[0], location="flight:" + number)
            for k in block:
                if re.search(r"boarding pass scanned|boarded at|посадочный талон|посадка на рейс|bortga chiqish", f.lines[k - 1], re.I) and (at := f.stamp(f.lines[k - 1], zone=ends[0])) and not at[1]:
                    f.event("BOARDING", k, at, [(who, "passenger")], location=f.place(f.lines[k - 1]))
        f.done(block)
    if found:
        f.done(passenger.line)
        f.is_a("travel_record")
    return found


def _zone_of(f: Reading, at: str) -> str:
    return "UTC" + at[-6:]


_ACT_IN_PERSON = re.compile(r"(?<!\w)(?:notar\w*|regist\w+ office|service cent\w+|public service\w*|appeared|applicants?|нотариус\w*|нотариальн\w*|цон|центр обслуживания|мфц|госуслуг\w*|государственных услуг|"
                            r"явил\w*|приём граждан|notarius\w*|davlat xizmatlari|ariza beruvchi\w*)(?!\w)", re.I)
_VISITORS = re.compile(r"(?<!\w)(?:visitors?|guest book|reception|посетител\w*|журнал посещений|tashrif\w*)(?!\w)", re.I)


_CAME_AT = re.compile(r"(?<!\w)(?:time in|in|arriv(?:ed|al)|came|enter(?:ed|ing)?|entry|вход\w*|вош\w+|приш\w+|прибы\w+|keldi|kirdi|kirish|kelish)\s*(?:at|в|:|-|–)?\s*(\d{1,2}[:.]\d{2})(?!\d)", re.I)
_WENT_AT = re.compile(r"(?<!\w)(?:time out|out|left|depart(?:ed|ure)|exit(?:ed)?|выход\w*|выш\w+|уш\w+|убы\w+|ketdi|chiqdi|chiqish|ketish)\s*(?:at|в|:|-|–)?\s*(\d{1,2}[:.]\d{2})(?!\d)", re.I)


def visit_lines(f: Reading) -> bool:
    """A book of visitors or of a guard with one line a visit: '1. Юсупов Акмал, ООО «Тансик Таом», вход 11:15, выход 12:40'."""
    rows = []
    for n, ln in f.unread():
        came, went = _CAME_AT.search(ln), _WENT_AT.search(ln)
        if n not in f.layout.rows and (came or went):
            told = ln[:min(m.start() for m in (came, went) if m)]
            name = next((p for p in re.split(r"[,;|]|\s[-–—]\s|\s{2,}", re.sub(r"^\s*\d{1,3}[.)]\s*", "", told)) if is_person_like(split_person(unmarked(p))[0])), None)
            rows.append((n, ln, came, went, name, told))
    head = " ".join([*(ln for _, ln in f.head(rows[0][0])), f.doc_id.replace("_", " ")]) if rows else ""
    guests = bool(_VISITORS.search(head))
    if not rows or not (guests or _DOORS.search(head)) or sum(name is not None for *_, name, _ in rows) * 2 < len(rows):
        return False
    place, zone, of_all = f.doc_place(rows[0][0]), f.local_zone, f.day_of_document(rows[0][0])
    for n, ln, came, went, name, told in rows:
        days = {d for d in dates_in(told) if d[0] and d[1]}
        day = "%04d-%02d-%02d" % next(iter(days)) if len(days) == 1 else of_all
        who, org = f.person(unmarked(name)) if name else None, next((o for x in companies_in(told) if (o := f.org(x))), None) if guests else None
        for m, kind in ((came, "ARRIVAL" if guests else "BADGE_IN"), (went, "DEPARTURE" if guests else "BADGE_OUT")):
            at = f.stamp(m.group(1).replace(".", ":"), ln, day=day, zone=zone) if m else None
            if at and who:
                f.event(kind, n, at, [(who, "actor" if guests else "holder"), (org, "party")], location=place)
            elif m:
                f.hold(kind, n, "the line names no person" if who is None else "the document gives no single date for this line")
        f.done(n)
    _dated(f)
    f.is_a("access_log")
    return True


def visit_table(t: Table, f: Reading) -> bool:
    """Who came to an office: a notary's register, a service centre's queue, a visitors' book."""
    who = t.column("appeared", "person")
    if who is None and _ACT_IN_PERSON.search(" ".join(ln for _, ln in f.head(t.head))):
        who = t.column("requester", "declarant")
    if who is None or t.column("date", "datetime", "time") is None or t.column("reader", "direction", "amount", "checkout", "user", "serial") is not None:
        return False
    head = " ".join(ln for _, ln in f.head(t.head)) + " " + " ".join(t.titles)
    office, visitors = t.column("appeared") is not None or _ACT_IN_PERSON.search(head), _VISITORS.search(head)
    if not office and not visitors:
        return False
    place, day = f.doc_place(t.head), f.day_of_document(t.head)
    kind = "IN_PERSON_FILING" if office else "ARRIVAL"
    for r in t.rows:
        people, at = f.people(t.cell(r, who)), row_time(f, t, r, day=day, zone=f.local_zone)
        if not people or at is None:
            f.hold(kind, r.line, "the row names no person" if not people else "the row gives no date")
            continue
        org = next((o for c in r.cells for x in companies_in(c) if (o := f.org(x))), None)
        f.event(kind, r.line, at, [*((p, "actor") for p in people), (org, "party"), *(_seen(f, t, r, who) if visitors else [])], location=f.place(t.value(r, "location")) or place,
                summary=t.value(r, "action", "text")[:120])
    return _took(f, t, "registry_extract" if office else "access_log")


# --- declarations of interest ---
_DECLARES = re.compile(r"(?:declar\w+|disclos\w+|register) of (?:\w+ )?interests?|interest declarations?|conflicts? of interest|деклараци\w+ (?:об? )?(?:\w+ )?интерес\w*|личн\w+ заинтересованност\w*|"
                       r"конфликт\w* интересов|manfaatlar (?:to['’ʻʼ‘]qnashuvi|deklaratsiyasi)", re.I)
_NOTHING = re.compile(r"(?<!\w)(?:nothing to declare|none|no interests?|nil|нечего декларировать|не имею|отсутству\w*|нет|yo['’ʻʼ‘]q|mavjud emas)(?!\w)", re.I)


def declaration_table(t: Table, f: Reading) -> bool:
    who = t.column("declarant", "person", "requester")
    org = t.column("organisation", "company", "counterparty", "payee")
    if who is None or org is None or t.column("date", "datetime") is None or not _DECLARES.search("\n".join(ln for _, ln in f.head(t.head)) + " ".join(t.titles)):
        return False
    for r in t.rows:
        cell = t.cell(r, org).strip()
        nothing = bool(_NOTHING.fullmatch(cell)) or EMPTY.match(cell) and bool(_NOTHING.search(" ".join(r.cells)))
        people, company_id, at = f.people(t.cell(r, who)), None if nothing else f.org(cell), row_time(f, t, r)
        if (company_id or nothing) and people and at:
            f.event("INTEREST_DECLARATION", r.line, at, [*((p, "party") for p in people), (company_id, "subject")], summary="nothing declared" if nothing else "")
            said = " ".join(c for i, c in enumerate(r.cells) if i not in (who, org))
            tie = "OWNS" if _share(said) else next((k for k, pat in _TIE_TITLE if pat.search(said)), None)
            if company_id and tie and len(people) == 1 and not _KIN.search(said) and not re.search(r"(?<!\w)(?:not|no longer|former|never|не|бывш\w*|sobiq|emas)(?!\w)", said, re.I):
                f.relation(tie, people[0], company_id, r.line, share_pct=_share(said) if tie == "OWNS" else None)
    return _took(f, t, "hr_record")


_TIE_WORD = (("OWNS", r"owns|owned by|(?:is|as) (?:the |an |a |sole |one )*(?:owner|founder|shareholder|co-owner)|holds? (?:\d+\s*% |a )?(?:shares?|stake)|владеет|"
                      r"(?:является )?(?:владел\w*|учредител\w*|собственник\w*)|egasi|ta['’ʻʼ‘]sischisi|muassisi"),
             ("DIRECTOR_OF", r"(?:is |as )?(?:the |a )*(?:managing |general )?director of|runs|manages|директор\w*|руковод\w*|возглавляет|direktori|rahbari"))
_TIE_WORD = tuple((k, re.compile(rf"(?<!\w)(?:{v})(?!\w)", re.I)) for k, v in _TIE_WORD)
_TIE_TITLE = tuple((k, re.compile(rf"(?<!\w)(?:{v})(?!\w)", re.I)) for k, v in (     # a cell of its own: 'founder', 'директор'
    ("OWNS", r"(?:co-)?owner|(?:co-)?founder|shareholder|учредител\w*|собственник\w*|совладел\w*|акционер\w*|ta['’ʻʼ‘]?sischi\w*|muassis\w*|ulushdor\w*"),
    ("DIRECTOR_OF", r"(?:managing |general )?director|генеральный директор|директор|direktor\w*|rahbar\w*")))
_FULL_NAME = re.compile(r"(?<![\w-])((?:[A-ZА-ЯЁЎҚҒҲ][^\W\d_A-ZА-ЯЁЎҚҒҲ][\w'’ʻʼ-]*\s+){1,2}[A-ZА-ЯЁЎҚҒҲ][^\W\d_A-ZА-ЯЁЎҚҒҲ][\w'’ʻʼ-]*)(?![\w-])")


def declared_ties(f: Reading, declarant: str, line: int) -> None:
    """'My brother Ruslan Satybaldiev owns Dordoi Print House LLC': the relative, and what the relative owns or runs."""
    text = f.lines[line - 1]
    companies = companies_in(text)
    if len(companies) != 1 or not (org := f.org(companies[0])):
        return
    at = text.find(companies[0])
    named = [m.group(1) for m in _FULL_NAME.finditer(text[:at]) if is_person_like(m.group(1)) and not _KIN.fullmatch(m.group(1).split()[0])]
    own = re.search(r"(?<!\w)(?:I|я|men|мен)(?!\w)", text[:at])
    kin = _KIN.search(text[:at])
    who = f.person(named[0]) if len(named) == 1 else declarant if own and not named and not kin else None
    tie = next((k for k, pat in _TIE_WORD if pat.search(text)), None)
    if who and who != declarant and kin and not re.search(r"(?<!\w)(?:not|no|не|нет|emas)(?!\w)", text, re.I):
        f.relation("RELATED_TO", declarant, who, line, kind=kin.group(0).lower())
    if who and tie and not re.search(r"(?<!\w)(?:not|no longer|never|не|emas)(?!\w)", text, re.I):
        f.relation(tie, who, org, line, share_pct=_share(text) if tie == "OWNS" else None)


def declaration_entries(f: Reading) -> bool:
    """A register kept as entries: date, person, and under it what they declared."""
    if not _DECLARES.search("\n".join(f.lines[:6])):
        return False
    entry, found = None, False
    first = next((n for n, ln in enumerate(f.lines, 1) if n not in f.layout.rows and f.stamp(ln[:14])), len(f.lines) + 1)
    org = f.doc_org(first)                  # whose register it is; the companies people declare stand below
    for n, ln in enumerate(f.lines, 1):
        if not ln.strip() or n in f.layout.rows:
            entry = None
            continue
        at = f.stamp(ln[:14])
        if at and (who := f.person(ln.strip()[len(ln.strip().split()[0]):].strip())):
            entry, found = (who, at, n), True
            f.done(n)
            body = ""
            _, _, title = ln.partition(",")
            if org and 2 < len(title.strip()) < 60:
                f.relation("EMPLOYED_BY", who, org, n, title=title.strip())
        elif entry:
            body = ln
        else:
            continue
        if entry and body:
            for name in companies_in(body):
                if about := f.org(name):
                    f.event("INTEREST_DECLARATION", entry[2], entry[1], [(entry[0], "party"), (about, "subject")], summary=body.strip()[:160])
                    declared_ties(f, entry[0], n)
                    f.done(n)
            if _NOTHING.search(body) and not companies_in(body):
                f.event("INTEREST_DECLARATION", entry[2], entry[1], [(entry[0], "party")], summary="nothing declared")
                f.done(n)
    if found:
        f.is_a("hr_record")
    return found


_FILLED_IN = re.compile(r"(?:date )?(?:signed|submitted|completed|filled in|declared)(?: on)?|дата (?:заполнения|подачи|подписания|составления)|to ldirilgan(?: sana(?:si)?)?|imzolangan sana(?:si)?")
_ANSWER = re.compile(r"^(.*\?|.*?\S\s{2,}|.*?[:.]\s*)\s*(yes|no|none|nil|n/?a|да|нет|не имею|ha|yo['’ʻʼ‘]q)\W*$", re.I)


def declaration_form(f: Reading) -> bool:
    """One person's declaration: the name, the date and an answer to each question."""
    if not _DECLARES.search("\n".join([ln for ln in f.lines if ln.strip()][:5])) or any(e["kind"] == "INTEREST_DECLARATION" for e in f.events):
        return False
    pairs = f.layout.pairs
    who = next((p for p in pairs if (p.field in ("declarant", "person", "requester", "account_holder", "user") or p.field is None and re.match(r"(?:i|я|men)$", title_key(p.key)))
                and is_person_like(split_person(p.value)[0])), None)
    if who is None:                                 # 'Я, Мамытов Эрлан Кубанычевич, заместитель директора, заявляю:'
        said = ((n, m.group(1).strip()) for n, ln in enumerate(f.lines, 1) if (m := re.match(r"^\s*(?:I|Я|Men)\s*,\s*([^,(;:]{5,60}?)\s*[,(;:]", ln)))
        who = next((Pair(n, "I", name, "declarant", n) for n, name in said if surely_person(name)), None)
    days = [p for p in pairs if (p.field in ("date", "datetime", "issued") or _FILLED_IN.fullmatch(title_key(p.key))) and dates_in(p.value)]
    if who is None or len({f.stamp(p.value) for p in days}) != 1 or f.stamp(days[0].value) is None:
        return False
    person, at, nothing, yes, about = f.person(who.value), f.stamp(days[0].value), [], [], False
    f.done(who.line, days[0].line)
    for n, ln in f.unread():
        if n < min(who.line, days[0].line):
            continue
        m, pair = _ANSWER.match(ln), next((p for p in pairs if p.line == n and len([q for q in pairs if q.line == n]) == 1), None)
        said = m.group(2) if m else pair.value if pair else ""
        if companies_in(ln):
            for name in companies_in(ln):
                if org := f.org(name):
                    f.event("INTEREST_DECLARATION", days[0].line, at, [(person, "party"), (org, "subject")], summary=ln.strip()[:160])
                    about = True
            declared_ties(f, person, n)
            f.done(n)
        elif said and _NOTHING.fullmatch(said.strip(" .")) or said.lower() == "no":
            nothing.append(n)
        elif re.fullmatch(r"(?:yes|да|ha)\W*", said, re.I):
            yes.append(n)
    if nothing and not about and not yes:
        f.event("INTEREST_DECLARATION", days[0].line, at, [(person, "party")], summary="nothing declared")
    for n in yes:
        f.hold("INTEREST_DECLARATION", n, "the answer is yes, and the form names no company")
    f.done(nothing, yes)
    f.is_a("hr_record")
    return bool(nothing or yes or about)


# --- messages, calendars ---
_CHAT = re.compile(r"^\s*[\[{(]?(\d{1,4}[./-]\d{1,2}[./-]\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp][Mm])?)[\]})]?\s*(?:[-–—]\s*)?([^:\[\]|=]{2,50}?):\s+(\S.*)$")
_SECRET = re.compile(r"(?<!\w)(?:pwd|pass(?:word|code)?|пароль|parol|pin)(?:\s*(?:is|=|:|-|–|это|bu)\s*|\s+)(?=\S*[\d\[•*#@!]|\S*[A-Z]\S*[a-z])(\S+)", re.I)


# the same under a line with the day: '[06:38] Farrukh Norov: text', '06:38 Farrukh Norov: text'
_CHAT_AT = re.compile(r"^\s*[\[{(]?(\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp][Mm])?)[\]})]?\s*(?:[-–—]\s*)?([^:\[\]|=\d]{2,50}?):\s+(\S.*)$")
# the sender and the time on one line, the text below: 'Farrukh Norov, 06:38', 'Farrukh Norov, [21.05.2026 06:38]', 'Farrukh Norov 21.05.2026 06:38:15'
_CHAT_HEAD = re.compile(r"^\s*([^:\[\]|=,\d]{2,50}?),?\s+[\[{(]?((?:\d{1,4}[./-]\d{1,2}[./-]\d{2,4},?\s+)?\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp][Mm])?)[\]})]?\s*$")


def _messages(f: Reading) -> list[tuple[int, str, str, str | None, str]]:
    """(line, sender, time, day above it, text) of every message of a chat, in one of its three usual forms."""
    out, day, head = [], None, None
    for n, ln in enumerate(f.lines, 1):
        if n in f.layout.rows or not ln.strip():
            continue
        if m := _CHAT.match(ln):
            out.append((n, m.group(2), m.group(1), None, m.group(3)))
            head = None
        elif day and (m := _CHAT_AT.match(ln)):
            out.append((n, m.group(2), m.group(1), day, m.group(3)))
            head = None
        elif (m := _CHAT_HEAD.match(ln)) and (day or dates_in(m.group(2))):
            head = (n, m.group(1), m.group(2), day)
        elif holds(ln) == "date":
            day, head = f.stamp(ln)[0][:10], None
            f.day_line = n
        elif head:
            out.append((*head, ln.strip()))
            head = None
    return [m for m in out if f.sender(m[1])]


def chat(f: Reading) -> bool:
    rows = _messages(f)
    senders = {f.sender(m[1]) for m in rows}
    heads = sum(_CHAT_HEAD.match(f.lines[m[0] - 1]) is not None for m in rows)
    if len(rows) < 2 or (len(rows) + heads) * 3 < sum(bool(ln.strip()) for ln in f.lines):
        return False
    introduced(f, rows[0][0])
    pair = senders if len(senders) == 2 else set()
    for i, (n, name, when, day, text) in enumerate(rows):
        at, who = f.stamp(when, day=day), f.sender(name)
        others = [p for p in sorted(pair) if p != who]
        last = rows[i + 1][0] if i + 1 < len(rows) else n + 1 + bool(heads)
        f.event("CREDENTIAL_SHARED" if _SECRET.search(text) else "MESSAGE", n, at, [(who, "sender"), *((p, "recipient") for p in others)], summary=text[:160])
        f.done(n, [k for k in range(n + 1, last) if k <= len(f.lines) and f.lines[k - 1].strip()])
    if any(day for *_, day, _ in rows):
        f.done([n for n, ln in enumerate(f.lines, 1) if holds(ln) == "date"])
    f.is_a("chat")
    return True


_SENT = re.compile(r"^(?:out(?:going|box)?|sent|исх\w*|отправлен\w*|chiquvchi|yuborilgan)\b[\s:>|-]*", re.I)
_GOT = re.compile(r"^(?:in(?:coming|box)?|received|вх\w*|получен\w*|входящ\w*|kiruvchi|qabul qilingan)\b[\s:<|-]*", re.I)
_TEXTS = re.compile(r"(?<!\w)(?:messages?|sms|chat|whatsapp|telegram|viber|imessage|correspondence|переписк\w*|сообщени\w*|чат|смс|xabar\w*|yozishma\w*)(?!\w)", re.I)


def _owner_and_contact(f: Reading, before: int) -> tuple[str | None, str | None]:
    """Whose phone the messages were taken from, and with whom they were exchanged, from the heading."""
    owner = contact = None
    for n, ln in f.head(before):
        for p in pairs_in(ln, n):
            if re.search(r"(?<!\w)(?:owner|phone of|device of|user|subscriber|владелец|абонент|телефон|egasi)(?!\w)", title_key(p.key)):
                owner = owner or f.person(p.value)
                f.done(n if owner else [])
            elif re.search(r"(?<!\w)(?:contact|chat with|with|counterpart|interlocutor|контакт|собеседник|переписка с|suhbatdosh|kontakt)(?!\w)", title_key(p.key)):
                contact = contact or f.sender(p.value.strip(" \"'«»“”"))
        if contact is None and (m := re.search(r"(?<!\w)(?:contact|with|контакт\w*|(?:переписка )?с|kontakt)\s+[\"«“']?([A-ZА-ЯЁЎҚҒҲ][\w'’ʻʼ-]+(?:\s[A-ZА-ЯЁЎҚҒҲ][\w'’ʻʼ-]+)?)[\"»”']?", ln)):
            contact = f.sender(m.group(1))
    return owner, contact if contact != owner else None


def message_lines(f: Reading) -> bool:
    """Messages taken from one phone: '2026-05-20 11:58  OUT  text', the owner and the contact in the heading."""
    rows = [(n, when, rest, _SENT.match(rest), _GOT.match(rest)) for n, when, rest in stamped_lines(f)]
    rows = [x for x in rows if bool(x[3]) != bool(x[4])]
    if len(rows) < 2 or not _TEXTS.search(" ".join([*(ln for _, ln in f.head(rows[0][0])), f.doc_id.replace("_", " ")])):
        return False
    owner, contact = _owner_and_contact(f, rows[0][0])
    for n, when, rest, sent, got in rows:
        text = rest[(sent or got).end():].strip()
        a, b = (owner, contact) if sent else (contact, owner)
        if a is None:
            f.hold("MESSAGE", n, "the heading does not say who " + ("owns the phone" if sent else "the contact is"))
        else:
            f.event("CREDENTIAL_SHARED" if _SECRET.search(text) else "MESSAGE", n, f.stamp(when, f.lines[n - 1]), [(a, "sender"), (b, "recipient")], summary=text[:160])
        f.done(n)
    f.is_a("chat")
    return True


def message_table(t: Table, f: Reading) -> bool:
    """Messages as a table: 'Date | From | To | Text', or 'Date | Direction | Contact | Text' of one phone."""
    text, way = t.column("text", "topic"), t.column("direction")
    a, b = t.column("payer", "origin"), t.column("payee", "destination", "counterparty")     # 'From' and 'To'
    if text is None or t.column("date", "datetime") is None or t.column("amount", "debit", "credit", "account") is not None \
            or not _TEXTS.search(" ".join([*(ln for _, ln in f.head(t.head)), *t.titles, f.doc_id.replace("_", " ")])):
        return False
    who = t.column("person", "user")
    if a is None and (way is None or who is None):
        return False
    owner, contact = _owner_and_contact(f, t.head)
    for r in t.rows:
        said, at = t.cell(r, text), row_time(f, t, r)
        if a is not None:
            sender, to = f.sender(t.cell(r, a)), f.sender(t.cell(r, b)) if b is not None else None
        else:
            other, mark = f.sender(t.cell(r, who)) or contact, t.cell(r, way).strip()
            sender, to = (owner, other) if _SENT.match(mark) else (other, owner) if _GOT.match(mark) else (None, None)
        if sender is None or at is None:
            f.hold("MESSAGE", r.line, "the row does not say who wrote it" if sender is None else "the row gives no date")
        else:
            f.event("CREDENTIAL_SHARED" if _SECRET.search(said) else "MESSAGE", r.line, at, [(sender, "sender"), (to, "recipient")], summary=said[:160])
    return _took(f, t, "chat")


def introduced(f: Reading, before: int) -> None:
    """'Participants: t.saidov (Timur Saidov) <-> r.aliev (Rustam Aliev)': a login and its owner."""
    for n in range(1, before):
        ln = f.lines[n - 1]
        for a, b in re.findall(r"([a-z][a-z0-9]*[._][a-z][\w]*)\s*\(([^()]+)\)", ln):
            if is_person_like(b.strip()):
                f.person(f"{b.strip()} ({a})")
                f.done(n)
        for a, b in re.findall(r"([A-ZА-ЯЁ][^()<>:;,|]+?)\s*[(<]([a-z][a-z0-9]*[._][a-z][\w]*)(?:@[\w.-]+)?[)>]", ln):
            if is_person_like(a.strip()):
                f.person(f"{a.strip()} ({b})")


_POST = re.compile(r"(?<!\w)(?:head|director|manager|officer|partner|chief|president|secretary|accountant|engineer|lawyer|counsel|administrator|inspector|doctor|nurse|"
                   r"заведующ\w*|директор\w*|руководител\w*|начальник\w*|менеджер\w*|бухгалтер\w*|инспектор\w*|юрист\w*|врач\w*|"
                   r"boshlig['’ʻʼ‘]i|direktori?|rahbari?|menejeri?|hisobchi\w*|inspektori?|shifokori?)(?!\w)", re.I)


def introduced_by_title(f: Reading) -> None:
    """Who the sender of a letter is: 'From: Elena Brandt, Partner, Brandt & Kessler', or the signature
    'Jyldyz Kasymova / Head of the Karakol Children's Clinic'."""
    def employed(name: str, rest: str, line: int) -> bool:
        m = re.match(r"^\s*(.{3,60}?)(?:,\s*|\s+(?:of|at)\s+(?:the\s+)?)(\S.{2,80})$", rest)
        if not m or not _POST.search(m.group(1)) or not is_person_like(name):
            return False
        org = f.org(m.group(2))
        if org:
            f.relation("EMPLOYED_BY", f.person(name), org, line, title=m.group(1).strip())
        return bool(org)

    senders = set()
    for n, ln in enumerate(f.lines[:20], 1):
        if m := re.match(r"^\s*(?:From|От|Kimdan)\s*:\s*(\S.*)$", ln, re.I):
            name, _, rest = m.group(1).partition(",")
            senders.add(split_person(name)[0])
            employed(name.strip(), rest, n)
    for n in range(max(2, len(f.lines) - 12), len(f.lines) + 1):        # the signature stands at the end
        if f.lines[n - 2].strip() in senders and employed(f.lines[n - 2].strip(), f.lines[n - 1].strip(), n):
            f.done(n - 1, n)


_MAIL_FIELD = re.compile(r"^\s*>*\s*(From|To|Cc|Date|Sent|Subject|От|Кому|Копия|Дата|Отправлено|Тема|Kimdan|Kimga|Sana|Yuborilgan|Mavzu)\s*:\s*(\S.*)$", re.I)
_MAIL_NAME = {"от": "from", "kimdan": "from", "кому": "to", "kimga": "to", "дата": "date", "отправлено": "date", "sana": "date", "yuborilgan": "date", "sent": "date", "тема": "subject", "mavzu": "subject", "копия": "cc"}


def email_header(f: Reading) -> bool:
    """A letter, and the letters it answers, quoted below it with their own 'From', 'Sent' and 'To'."""
    heads, cur = [], {}
    for n, ln in enumerate([*f.lines, ""], 1):
        if m := _MAIL_FIELD.match(ln):
            name = _MAIL_NAME.get(m.group(1).lower(), m.group(1).lower())
            if name in cur:
                heads, cur = [*heads, cur], {}
            cur[name] = (n, m.group(2))
        elif cur and not (ln.strip() and ln[0] in " \t"):
            heads, cur = [*heads, cur], {}
    found = False
    for head in heads:
        if "from" not in head or "date" not in head or not ("to" in head or "subject" in head):
            continue
        who, at = f.person(head["from"][1]), f.stamp(head["date"][1])
        if who and at:
            to = [(p, "recipient") for k in ("to", "cc") if k in head for one in re.split(r"[;,](?![^<>]*>)", head[k][1]) if (p := f.person(one))]
            f.event("MESSAGE", head["date"][0], at, [(who, "sender"), *to], summary=head.get("subject", (0, ""))[1][:160])
        first = 1 if not found else min(n for n, _ in head.values())
        f.done(range(first, max(n for n, _ in head.values()) + 1))
        found = True
    if found:
        f.is_a("chat")
    return found


def calendar(f: Reading) -> bool:
    if not any(re.fullmatch(r"\s*BEGIN\s*:\s*VEVENT\s*", ln, re.I) for ln in f.lines):          # printed and recognised: 'BEGIN: VEVENT'
        return False
    owner = next((f.person(re.split(r"\s[-–—]{1,2}\s", m.group(1))[0]) for ln in f.lines if (m := re.match(r"^(?:X-WR-CALNAME|ORGANIZER[^:]*?)\s*:\s*(?:mailto:)?(.+)$", ln, re.I))), None)
    block: dict[str, tuple[int, str]] = {}
    for n, ln in enumerate(f.lines, 1):
        f.done(n)
        key, _, value = ln.partition(":")
        name = key.split(";")[0].strip().upper()
        if name == "BEGIN":
            block = {}
        elif name == "END" and value.strip().upper() == "VEVENT":
            _calendar_entry(f, block, owner)
        elif name in ("DTSTART", "DTEND", "SUMMARY", "LOCATION"):
            tz = re.search(r"TZID=([^;:\s]+)", key)
            block[name] = (n, value.strip() + (f" {tz.group(1)}" if tz else ""))
        elif name == "ATTENDEE" and (m := re.search(r"CN=\"?([^;:\"]+)", key)):
            block.setdefault("ATTENDEES", (n, ""))
            block["ATTENDEES"] = (n, block["ATTENDEES"][1] + ";" + m.group(1))
    f.is_a("calendar")
    return True


def _calendar_entry(f: Reading, b: dict, owner: str | None) -> None:
    if "DTSTART" not in b or "SUMMARY" not in b:
        return
    line, title = b["SUMMARY"]
    a, z = f.stamp(b["DTSTART"][1]), f.stamp(b["DTEND"][1]) if "DTEND" in b else None
    if a is None:
        return
    flight = _FLIGHT.search(title) if re.search(r"(?<!\w)(?:flight|рейс|reys|fly)(?!\w)", title, re.I) else None
    if flight:
        f.event("FLIGHT", line, a, [(owner, "passenger")], end_at=z[0] if z else None, location="flight:" + (flight.group(1) + flight.group(2)).lower(), summary=title)
        return
    who = [owner, *(p for inner in re.findall(r"\(([^()]+)\)", title) for p in f.people(inner)), *f.people(b.get("ATTENDEES", (0, ""))[1].strip(";"))]
    f.event("MEETING", line, a, [(p, "attendee") for p in who if p], end_at=z[0] if z else None, location=f.place(b.get("LOCATION", (0, ""))[1]), summary=title)


_WEEKDAY = (r"(?i)(?<!\w)(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?(?!\w)|(?<!\w)(?:понедельник|вторник|среда|четверг|пятница|суббота|воскресенье|пн|вт|ср|чт|пт|сб|вс)(?!\w)|"
            r"(?<!\w)(?:dushanba|seshanba|chorshanba|payshanba|juma|shanba|yakshanba)(?!\w)")
_AGENDA = re.compile(r"(?<!\w)(?:calendar|schedule|agenda|diary|appointments?|week plan|календар\w*|расписани\w*|ежедневник\w*|(?:план|график) встреч|kalendar\w*|taqvim\w*|uchrashuvlar\w*|ish rejasi)(?!\w)", re.I)
_SLOT = re.compile(r"^(.{0,40}?)(?<![\d:])(\d{1,2}:\d{2})\s*(?:(?:[-–—]|to|до|gacha)\s*(\d{1,2}:\d{2}))?[\s,;|–—-]+(\S.*)$")
_TALK = re.compile(r"(?<!\w)(?:meeting|meet|lunch|dinner|visit|interview|talks?|negotiat\w*|session|with|встреч\w*|совещани\w*|заседани\w*|переговор\w*|обед\w*|приём|uchrashuv\w*|majlis\w*|yig['’ʻʼ‘]ilish\w*|muzokara\w*)(?!\w)", re.I)


def agenda(f: Reading) -> bool:
    """A calendar printed line by line: 'Mon 14 Sep  10:00-11:00  Budget meeting (A. Zueva)  City Museum'. The year
    may stand in the heading only."""
    head = [(n, ln) for n, ln in enumerate(f.lines, 1) if ln.strip()][:4]
    title = next(((n, ln) for n, ln in head if _AGENDA.search(ln)), None)
    if title is None:
        return False
    owner = next((who for p in re.split(r"[,|(]|\s[-–—]\s|:\s|(?<!\w)(?:of|for)\s|\s{2,}", _AGENDA.sub(" ", title[1])) if is_person_like(split_person(piece := unmarked(p))[0]) and (who := f.person(piece))), None)
    years = {d[0] for _, ln in head for d in dates_in(ln) if d[0]}
    slots, day, of_day = [], None, {}
    for n, ln in enumerate(f.lines, 1):
        m = _SLOT.match(ln) if n not in f.read and n not in f.layout.rows else None
        dates = {d for d in dates_in(m.group(1) if m else ln) if d[1]}
        if len(dates) == 1:
            y, mo, d = next(iter(dates))
            y = y or (next(iter(years)) if len(years) == 1 else None)
            day = f"{y:04d}-{mo:02d}-{d:02d}" if y else None
            if day and m is None and not re.search(r"[^\W\d_]{3}", re.sub(_WEEKDAY, " ", "".join(" " if any(a <= i < b for a, b, *_ in dated(ln)) else c for i, c in enumerate(ln)))):
                of_day[n] = day                     # 'Monday 2 November 2026' says nothing else
        if m and day:
            slots.append((n, day, m))
        elif m is None and len(dates) != 1 and ln.strip() and n > title[0]:
            day = None                          # a line of text ends the day above it
    if not slots:
        return False
    f.done([n for n, d in of_day.items() if any(d == day for _, day, _ in slots)])
    for n, day, m in slots:
        pieces = [p for p in re.split(r"\s{2,}|\s\|\s", m.group(4)) if p.strip()]
        names = [p for inner in re.findall(r"\(([^()]+)\)", m.group(4)) for p in re.split(r"[,;]", inner)] + [p for piece in pieces for p in re.split(r"[,;:]|(?<!\w)(?:with|and|с|и|bilan|va)\s", piece)]
        people = [who for p in names if is_person_like(split_person(re.sub(r"\([^()]*\)", "", p))[0]) and (who := f.person(re.sub(r"\([^()]*\)", "", p).strip()))]
        if not people and not _TALK.search(m.group(4)):
            continue                            # 'Dentist', 'School': nothing the case can use, left for a person
        a, z = f.stamp(m.group(2), f.lines[n - 1], day=day), f.stamp(m.group(3), f.lines[n - 1], day=day) if m.group(3) else None
        f.event("MEETING", n, a, [(p, "attendee") for p in [owner, *people] if p], end_at=z[0] if z and a and z[0] > a[0] else None, location=f.place(m.group(4)), summary=pieces[0].strip()[:160])
        f.done(n)
    f.done(title[0])
    f.is_a("calendar")
    return True


_MINUTES = re.compile(r"(?<!\w)(?:minutes|meeting|session|conference|протокол\w*|совещани\w*|заседани\w*|встреч\w*|собрани\w*|переговор\w*|majlis\w*|yig['’ʻʼ‘]ilish\w*|uchrashuv\w*|bayonnoma\w*)(?!\w)", re.I)


def _from_to(f: Reading, text: str, near: str, day: str | None, zone: str | None) -> tuple:
    """(start, end or None) of '04.06.2026, 15:00 - 16:10', '09:30-10:30' on `day`."""
    a = f.stamp(text, near, day=day, zone=zone)
    times = re.findall(r"(?<![\d:.])\d{1,2}:\d{2}(?::\d{2})?(?![\d:])", text)
    b = f.stamp(times[1], near, day=a[0][:10], zone=zone) if a and not a[1] and len(times) == 2 else None
    return a, b[0] if b and b[0] > a[0] else None


def minutes(f: Reading) -> bool:
    """Minutes of a meeting: 'Date: 04.06.2026, 15:00 - 16:10', 'Place: ...', 'Present: ...'."""
    pairs = f.layout.pairs
    there, when = next((p for p in pairs if p.field == "attendees"), None), next((p for p in pairs if p.field in ("date", "datetime") and dates_in(p.value)), None)
    if when is None:                                # '2 октября 2026 г., начало 11:00, окончание 11:40'
        top = [(n, ln) for n, ln in enumerate(f.lines, 1) if ln.strip() and (there is None or n < there.line)][:8]
        when = next((Pair(n, "", ln, "date", n) for n, ln in top if len(dates_in(ln)) == 1), None)
    if there is None or when is None or not _MINUTES.search(" ".join([ln for ln in f.lines if ln.strip()][:3])):
        return False
    at, people = next((p for p in pairs if p.field == "location"), None), [p for one in re.split(r"[;,]", re.sub(r"\([^()]*\)", " ", there.value)) if (p := f.person(one.strip()))]
    people += [p for x in pairs if x.field == "organizer" or re.search(r"(?<!\w)(?:chair\w*|председател\w*|секретар\w*|rais\w*|kotib\w*)(?!\w)", title_key(x.key)) if (p := f.person(x.value))]
    clock = next((p for p in pairs if p.field == "time" and clocks(p.value)), None)
    day = f.stamp(when.value)
    start, end = _from_to(f, when.value if clock is None else clock.value, f.lines[when.line - 1], day[0][:10] if day else None, f.local_zone)
    if not people or start is None:
        return False
    topic = next((p.value for p in pairs if p.field == "topic"), "")
    f.event("MEETING", when.line, start, [(p, "attendee") for p in people], end_at=end, location=f.place(at.value) if at else f.doc_place(), summary=topic[:160])
    f.done(there.line, range(there.line, there.last + 1), when.line, at.line if at else [], clock.line if clock else [])
    f.is_a("calendar")
    return True


def meeting_table(t: Table, f: Reading) -> bool:
    """A calendar as a table: 'Date | Time | Event | Place | Participants'."""
    top = " ".join(ln for _, ln in f.head(t.head))
    there, what = t.column("attendees"), t.column("topic", "action", "text")
    if what is None or t.column("date", "datetime") is None or there is None and not _AGENDA.search(top) or t.column("amount", "user", "reader", "serial") is not None:
        return False
    owner = next((who for piece in re.split(r"[,|(]|\s[-–—]\s|:\s|(?<!\w)(?:of|for)\s|\s{2,}", _AGENDA.sub(" ", top)) if surely_person(split_person(piece)[0]) and (who := f.person(piece))), None)
    for r in t.rows:
        near, on = f.lines[r.line - 1], f.stamp(t.value(r, "date", "datetime"))
        start, end = _from_to(f, t.value(r, "time") or t.value(r, "date", "datetime"), near, on[0][:10] if on else None, None)
        people = [p for one in re.split(r"[;,]|\s(?:and|и|va)\s", t.cell(r, there)) if (p := f.person(one.strip()))] if there is not None else []
        if start and (people or owner and _TALK.search(t.cell(r, what))):
            f.event("MEETING", r.line, start, [(p, "attendee") for p in [owner, *people] if p], end_at=end, location=f.place(t.value(r, "location")), summary=t.cell(r, what)[:160])
    return _took(f, t, "calendar")


# --- SWIFT copies inside another document ---
def swift_copies(f: Reading) -> bool:
    """MT103 messages copied into a letter: the fields of each message, and the time a line above it gives."""
    firsts = [n for n, ln in enumerate(f.lines, 1) if re.match(r"^\s*:20:", ln)]
    found = False
    for i, n in enumerate(firsts):
        end = firsts[i + 1] - 1 if i + 1 < len(firsts) else len(f.lines)
        fields: dict[str, tuple[int, list[str]]] = {}
        cur = None
        for k in range(n, end + 1):
            ln = f.lines[k - 1].strip()
            if m := re.match(r"^:(\d{2})([A-Z]?):(.*)$", ln):
                cur = m.group(1)
                fields.setdefault(cur, (k, []))[1].append(m.group(3).strip())
            elif not ln or ln.startswith(("=", "-", "{")):
                cur = None
            elif cur:
                fields[cur][1].append(ln)
        amount = re.match(r"(\d{6})([A-Z]{3})([\d,]+)", fields["32"][1][0]) if "32" in fields and fields["32"][1] else None
        if not amount or "50" not in fields or "59" not in fields:
            continue
        line = fields["32"][0]
        sides = []
        for tag in ("50", "59"):
            k, rows = fields[tag]
            acct = f.account(rows[0].lstrip("/")) if rows else None
            who = f.party(rows[1], True) if acct and len(rows) > 1 else None
            if acct and who:
                f.relation("HOLDS", who, acct, k)
            sides.append((acct, who))
        sent = next((at for k in range(n - 1, max(0, n - 5), -1) if (at := f.stamp(f.lines[k - 1]))), None)
        day = f"20{amount.group(1)[:2]}-{amount.group(1)[2:4]}-{amount.group(1)[4:]}"
        if None in (sides[0][0], sides[1][0]):
            f.hold("PAYMENT", line, "the message names no account of one side")
        else:
            f.event("PAYMENT", line, sent or (day, 720), [(sides[0][1], "payer"), (sides[1][1], "payee")], amount=float(amount.group(3).replace(",", ".").rstrip(".")),
                    currency=amount.group(2), from_account=sides[0][0], to_account=sides[1][0], _text=" ".join(x for _, rows in fields.values() for x in rows))
        f.done(range(max(1, n - 2), end + 1))
        found = True
    if found:
        f.is_a("swift")
    return found


# --- contracts ---
_CONTRACT = re.compile(r"(?<!\w)(?:contract|agreement|договор\w*|контракт\w*|shartnoma\w*)(?!\w)[^\n]{0,40}?(?:No\.?|№|N|#|raqami)\s*([A-ZА-Я0-9][\w./-]*\d[\w/-]*|\d+)", re.I)
_ROLE = (r"buyer|customer|client|purchaser|supplier|seller|contractor|vendor|lender|borrower|landlord|tenant|principal|agent|"
         r"покупатель|заказчик|поставщик|продавец|исполнитель|подрядчик|арендатор|арендодатель|займодавец|за[её]мщик|"
         r"xaridor|buyurtmachi|yetkazib beruvchi|sotuvchi|ijrochi|pudratchi|ijarachi|ijaraga beruvchi")
# the word a contract gives a party: '(the "Buyer")', 'именуемое в дальнейшем «Исполнитель»', 'keyingi o'rinlarda "Xaridor"'
_CALLED = re.compile(rf"(?i:(?:,?\s*(?:hereinafter|hereafter)\s+(?:(?:referred to as|called)\s+)?|,?\s*именуем\w+\s+(?:в\s+дальнейшем\s+|далее\s+)?|,?\s*далее\s*(?:по тексту\s*)?[-–—:]?\s*|"
                     rf",?\s*(?:keyingi o['’ʻʼ‘]rinlarda|bundan buyon)\s+)?)\(?\s*(?i:hereinafter\s+(?:referred to as\s+)?|далее\s*[-–—:]?\s*)?(?i:the\s+)?[«\"“]((?i:{_ROLE}))[»\"”]\s*\)?")
_ACTING = re.compile(r",?\s*(?<!\w)(?:represented by|acting (?:through|on)|in the person of|a company|a legal entity|registered (?:in|at|under)|with (?:its )?(?:registered )?(?:office|seat)|в лице|действующ\w+|"
                     r"юридическ\w+ адрес|зарегистрирован\w+|nomidan|vakili|ustav\w* asosida)(?!\w)", re.I)


def contract_parties(text: str) -> list[tuple[str, str]]:
    """(name, role) of each party in the opening of a contract."""
    out = []
    for part in (re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text)):     # a name may run over two lines, not over a blank one
        begin = 0
        for m in _CALLED.finditer(part):
            before, begin = short_form(part[begin:m.start()]), m.end()
            if _ACTING.match(before.lstrip(" ,;")):         # who signs for the party before: 'represented by X, Head of Y, and Tulpar LLC'
                before = re.split(r"[\s,;](?:and|и|va)\s+(?=[«\"“A-ZА-ЯЁЎҚҒҲ])", before)[-1]
            # from the last word that opens the list of parties: 'concluded between', ', and', ', с одной стороны, и'
            opened = list(re.finditer(r"(?<!\w)(?:between|by and between|made by|между|one (?:hand|part)|(?:одной|другой) стороны|bir tomondan)(?!\w)[\s,:]*(?:(?:and|и|va)\s+)?", before, re.I))
            name = before[opened[-1].end():] if opened else before
            name = re.sub(r"^[\s,;.)]*(?:(?:and|и|va)\s+)?", "", name, flags=re.I)
            if not opened and not out:              # a sentence before the first party: 'Agreement No. 5. Aurelis LLC ("Buyer")'
                name = re.split(r"(?<=[^\W\d_]{3})\.\s|:\s", name)[-1]
            if not out:                             # 'ДОГОВОР ЗАЙМА № 3 г. Ташкент, 12 июня 2026 г. Рахимова Наргиза ...'
                name = re.split(r"(?:№|No\.?|N)\s*[\w./-]*\d[\w/-]*\s+(?=\S)", name)[-1]
                name = name[max([0, *(e for _, e, y, mo, _ in dated(name) if y and mo)]):]
                name = re.sub(r"^[\s,.–-]*(?:г(?:ода|\.)?[\s,.]+|(?:yil|йил)\w*[\s,.]+)?", "", name)
            name = _ACTING.split(name)[0].strip(" ,;(")
            head, _, rest = name.partition(",")
            if rest and (company(head)[1] or not company(name)[1]):
                name = head
            if 1 < len(name) < 90:
                out.append((name, m.group(1)))
    return out


# 'For the Buyer: R. Aliev /signed/', 'Signed for the Customer: ...', 'От Поставщика: ...'
_SIGNS_FOR = re.compile(rf"^\s*(?:(?:signed\s+)?(?:for|on behalf of)\s+(?:the\s+)?|signed\s+by\s+(?:the\s+)?|(?:подпись\s+)?(?:от|за)\s+(?:имени\s+)?|подпись\s+)?(?:{_ROLE})\w*\s*(?:nomidan)?\s*:\s*(.*)$", re.I)
_SIGNED = re.compile(r"(?<!\w)(?:signed|signatures?|подпис\w*|imzola\w*|imzo\w*)(?!\w)", re.I)
# a mark that somebody signed: '/s/', '/signed/', '(подписано)'; '/подпись/' and '/R. Aliev/' say so only where no blank
# line is left for the hand: '____________ /Алиев Р. К./ (подпись)' is the same in a draft and in a signed paper
_SIGN = r"/\s*(?:signed|s|подпис\w*|imzo\w*)\s*/|\((?:signed|подпис\w*|imzo\w*)\)"
_MARK = re.compile(rf"{_SIGN}|/[^/\d]{{4,40}}/", re.I)
_DID_SIGN = re.compile(r"[/(]\s*(?:signed|s|подписан\w*|подписал\w*|imzolan\w*|imzoladi)\s*[/)]", re.I)
_BLANK = re.compile(r"_{3,}")
_WAS_SIGNED = re.compile(r"(?<!\w)(?:(?:was|were|is|has been) (?:duly )?signed|signed (?:on|in|at|by)|подписан[аоы]?|imzola(?:ndi|ngan|dilar))(?!\w)", re.I)


def contract(f: Reading) -> bool:
    top = [(n, ln) for n, ln in enumerate(f.lines[:12], 1) if ln.strip()][:5]
    named = next(((n, m) for n, ln in top if (m := _CONTRACT.search(ln))), None)
    parties = contract_parties(f.text)
    if named is None or len(parties) < 2:
        return False
    cid = f.contract(named[1].group(1))
    if cid is None:
        return False
    f.done(named[0])
    roles: dict[str, str] = {}
    people_sides: set[str] = set()
    for name, role in parties:
        name = re.sub(r"^(?:(?:This|Between|And|The|By|Agreement|Contract)\s+)+", "", name)
        if surely_person(name):                     # a loan between people: who signed is read below
            people_sides.add(role.lower())
        elif role.lower() not in roles and (org := f.org(name)):
            roles[role.lower()] = org
            f.relation("PARTY_TO", org, cid, _line_of(f, name), role=role[:1].upper() + role[1:].lower())
    for n, ln in enumerate(f.lines, 1):
        if re.match(r"^\s*(?:\d[\d.)]*\s*)?(?:total |contract )?(?:price|value|sum|amount|цена|сумма|стоимость|narxi|summasi|qiymati)\b", ln, re.I) or re.search(r"(?:total|contract) (?:price|value)", ln, re.I):
            if currencies_in(ln) == {"USD"} and (v := amount_in(re.sub(r"^.*?(?=USD|US\$|\$|\d{1,3}[ ,.]\d{3})", "", ln).split("(")[0])):
                f.entities[cid]["props"].setdefault("value_usd", v)
                break
    for n, ln in enumerate(f.lines, 1):
        if acct := account_in(ln):
            whose = next((org for r, org in roles.items() if re.search(rf"(?<!\w){re.escape(r)}", ln, re.I)), None)
            if whose:
                f.relation("HOLDS", whose, f.account(acct), n)
                f.done(n)
    # who signed: the signature lines at the end; 'represented by' names the same people in full
    signers, lines, places, printed = [], [], [], []
    for n, ln in ((n, x) for n, whole in enumerate(f.lines, 1) for x in (re.split(r"\s{2,}|\|", whole) if len(re.findall(rf"(?<!\w)(?:{_ROLE})\w*\s*:", whole, re.I)) > 1 else [whole])):
        m = _SIGNS_FOR.match(ln)
        if m and (_MARK.search(m.group(1)) or _BLANK.search(m.group(1))):
            name = re.sub(rf"{_SIGN}|[/_]", " ", m.group(1), flags=re.I)
            if who := f.person(re.split(r"\s{2,}|,|date|дата|sana", name.strip())[0]):
                if _BLANK.search(m.group(1)) and not _DID_SIGN.search(m.group(1)):
                    places.append((who, n))
                else:
                    signers.append(who)
                    lines.append(n)
        elif m and surely_person(m.group(1).strip()) and (who := f.person(m.group(1).strip())):        # 'For the Seller:  K. Umarov'
            printed.append((who, n))
    said = next((n for n, ln in enumerate(f.lines, 1) if n not in lines and _SIGNED.search(ln) and (at := f.stamp(ln + " " + (f.lines[n] if n < len(f.lines) else ""))) and not at[1]), None)
    if said is None and printed and not signers and not places:        # 'This agreement was signed on 7 May 2026 in two copies', and the names below
        said = next((n for n, ln in enumerate(f.lines, 1) if n not in lines and _WAS_SIGNED.search(ln) and f.stamp(ln)), None)
        places = printed if said else []
    if said and not signers:                        # 'Signed in Tashkent on 12 March 2026 at 10:00' over the two names
        signers, lines = [who for who, _ in places], [n for _, n in places]
    dated = [(n, at) for n in lines if (at := f.stamp(f.lines[n - 1]))]
    at, line = None, None
    if said:
        joined = f.lines[said - 1] + " " + (f.lines[said] if said < len(f.lines) else "")
        at, line = f.stamp(joined), said
        place = f.place(joined) or next((lid for r, o in roles.items() for n, ln in enumerate(f.lines, 1) if n in (said, said + 1) and (lid := f.place(ln))), None)
        f.done(said)
    elif dated and len({a[0] for _, a in dated}) == 1:
        (line, at), place = dated[0], None
    else:
        head = next(((n, d) for n, ln in top if (d := f.stamp(ln))), None)
        line, at, place = (lines[0] if lines else head[0], (head[1][0][:10], 720), None) if head else (None, None, None)
    if signers and at:
        f.event("SIGNATURE", line, at, [*((p, "signer") for p in signers), *((o, "party") for o in roles.values())], contract=cid,
                topic="signing:" + cid, location=place)
        f.done(lines)
    elif places and not signers:
        f.hold("SIGNATURE", places[0][1], "the paper has a place for the signatures, but does not show that it was signed")
        f.done([n for _, n in places])
    f.is_a("contract")
    return True


_NAMED = r"((?:[A-ZА-ЯЁЎҚҒҲ]\.\s?){1,2}[A-ZА-ЯЁЎҚҒҲ][\w'’ʻʼ‘-]+|[A-ZА-ЯЁЎҚҒҲ][\w'’ʻʼ‘-]+(?:\s+(?!and\b|и\b|va\b)[A-ZА-ЯЁЎҚҒҲ][\w'’ʻʼ‘-]+){0,2}(?:\s+[A-ZА-ЯЁЎҚҒҲ]\.(?:\s?[A-ZА-ЯЁЎҚҒҲ]\.)?)?)"
_DIRECTOR = r"(?i:(?:general |managing |executive )?director)"
# another post than the director's: who holds it works for the company
_POST_EN = r"(?P<post>(?i:(?:(?:acting|first|deputy|vice|chief|senior|general|finance|financial|operations|sales|purchasing|procurement|commercial|executive|branch|regional|board)[ -]){0,2}(?:chairman|chairwoman|chairperson|chair|president|head|manager|officer|accountant|engineer|secretary|director)(?-i: of (?:the )?[a-z]+(?: [a-z]+)?)?))"
_POST_RU = r"(?P<post>(?i:(?:(?:первого|старшего|главного|финансового|коммерческого|исполнительного|технического|и\. ?о\.) )?(?:заместителя |зам\. ?)?(?:председателя(?: правления)?|президента|директора|начальника|заведующ(?:его|ей)|руководителя|менеджера|управляющ(?:его|ей)|бухгалтера|инженера)(?-i: по [а-яё]+| [а-яё]+(?:ого|его|ой|ей|а|я|и|ы))?))"
_POST_UZ = r"(?P<post>(?i:(?:(?:bosh|birinchi) )?(?:rais(?:i| o['’ʻʼ‘]rinbosari)?|direktor(?:i)? o['’ʻʼ‘]rinbosari|boshliq|boshlig['’ʻʼ‘]i|menejeri?|hisobchisi?|mudiri?)))"
_REPRESENTED = tuple((re.compile(pat), genitive) for pat, genitive in (
    (rf"(?i:represented by|acting through|in the person of)\s+(?i:its |the |our )?{_DIRECTOR},?\s+(?i:(?:mr|mrs|ms|dr)\.?\s+)?{_NAMED}", False),
    (rf"(?i:represented by|acting through|in the person of)\s+(?i:(?:mr|mrs|ms|dr)\.?\s+)?{_NAMED},\s+(?i:its |the |acting as )?{_DIRECTOR}(?!\s+(?i:of|for)\b)(?!\w)", False),
    (rf"(?i:в лице)\s+(?i:генерального |исполнительного |управляющего )?(?i:директора)\s+{_NAMED}", True),
    (rf"(?i:в лице)\s+{_NAMED},\s+(?i:генерального |исполнительного |управляющего )?(?i:директора)(?!\s+(?i:по|филиала|департамента))(?!\w)", True),
    (rf"(?i:nomidan)\s+(?i:bosh |ijrochi )?(?i:direktori?)\s+{_NAMED}", False),
    (rf"(?i:bosh |ijrochi )?(?i:direktori)\s+{_NAMED}\s+(?i:nomidan|shaxsida|timsolida)", False),
    (rf"(?i:represented by|acting through|in the person of)\s+(?i:its |the |our )?{_POST_EN},?\s+(?i:(?:mr|mrs|ms|dr)\.?\s+)?{_NAMED}", False),
    (rf"(?i:в лице)\s+(?:е[её]\s+)?{_POST_RU}\s+{_NAMED}", True),
    (rf"(?i:nomidan)\s+{_POST_UZ}\s+{_NAMED}", False),
    (rf"{_POST_UZ}\s+{_NAMED}\s+(?i:nomidan|shaxsida|timsolida)", False)))
_REPRESENTS = re.compile(r"(?<!\w)(?:represented by|acting through|in the person of|в лице|nomidan|shaxsida|timsolida)(?!\w)", re.I)


def represented(f: Reading) -> None:
    """Who directs a company, or acts for it in another post, as contracts, acts and powers of attorney say it: 'Tulpar LLC, represented by its director M. Osmonova',
    'ООО «Бетон Сити», в лице директора Абдуллаева Ж. К.', '"Tansiq Taom" MChJ nomidan direktor A. Yusupov'. The company is the
    last one named before."""
    if not _REPRESENTS.search(f.text):
        return
    starts, whole = [], ""
    for ln in f.lines:                                  # a sentence of a contract runs over several lines
        starts.append(len(whole))
        whole += ln + "\n"
    parties = [name for name, _ in contract_parties(f.text)]
    taken: dict[int, int] = {}
    seen: set[int] = set()                              # a name already taken as the director's
    for pat, genitive in _REPRESENTED:
        for m in pat.finditer(whole):
            # a title above the company is not part of its name, unless a long line was broken inside the name
            before = re.sub(r"[^\S|]+", " ", re.sub(r"(?m)^(.{0,49})\n", r"\1 | ", whole[max(0, m.start() - 400):m.start()]))
            named = sorted((before.rfind(name), name) for name in [*companies_in(before), *parties] if name in before)
            post = m.groupdict().get("post")
            who = re.sub(r"\s+", " ", m.group(m.lastindex))
            if not named or m.start(m.lastindex) in seen or _REPRESENTS.search(before[named[-1][0]:]) or not is_person_like(who := from_genitive(named_in := who) if genitive else who):
                continue
            if genitive and who == named_in and re.fullmatch(r"(?i)[а-яё]{2,}[аяыи]", max(who.split(), key=len)):
                continue                                # 'в лице Цоя В. П.': Цой or Цоя? A wrong name would be a new person; the line is listed
            line = next(n for n in range(len(starts), 0, -1) if starts[n - 1] <= m.start(m.lastindex))
            if (org := f.org(named[-1][1])) and (person := f.person(who)):
                seen.add(m.start(m.lastindex))
                f.relation("EMPLOYED_BY" if post else "DIRECTOR_OF", person, org, line, **({"title": re.sub(r"\s+", " ", post)} if post and not genitive else {}))
                taken[line] = taken.get(line, 0) + 1
    f.done([n for n, k in taken.items() if k >= len(_REPRESENTS.findall(f.lines[n - 1])) and not dates_in(f.lines[n - 1]) and not clocks(f.lines[n - 1])])


def _line_of(f: Reading, name: str) -> int:
    """The line a name begins on, for a name that may run over two lines or has its legal form written out."""
    ws = [norm_name(w) for w in company(name)[0]]
    best = [sum(w in norm_name(ln).split() for w in ws) for ln in f.lines]
    return best.index(max(best)) + 1 if best and max(best) else 1


_ITS_ACCOUNT = re.compile(r"^[\s,;.(]*(?:(?:инн|стир|stir|tin|inn|бик|mfo|мфо|reg(?:istration)?\.? (?:no|number)\.?)\W*[\d ]{5,}[\s,;.)]*)*(?:bank\s+)?(?:account(?:\s+(?:no|number))?|acc(?:t)?|a/c|iban|р/сч?|расч[её]тный сч[её]т|"
                          r"сч[её]т(?: №)?|h/r|x/r|hisob(?: raqami)?)[\s.:№#-]*$", re.I)


_A_BANK = re.compile(r"(?<!\w)\w*(?:bank|банк)\w*", re.I)


def requisites(f: Reading) -> None:
    """'Sotuvchi: "Shina Servis" MChJ, STIR 310455902, h/r 2020 8000 ...': the account printed after a company's name
    as its own, on the same line or in the block of lines under it."""
    for n, ln in f.unread():
        names, number = companies_in(ln), account_in(ln)
        if len(names) != 1 or not number or names[0] not in ln or n in f.layout.rows:
            continue
        end = ln.index(names[0]) + len(names[0])
        if ln.find(number, end) > 0 and _ITS_ACCOUNT.match(ln[end:ln.find(number, end)]):
            f.relation("HOLDS", f.org(names[0]), f.account(number), n)
            if not clocks(ln) and not dates_in(ln):
                f.done(n)
    for n, ln in f.unread():
        number = account_in(ln)
        if not number or n in f.layout.rows or companies_in(ln) or not _ITS_ACCOUNT.match(ln[:ln.find(number)]) or ln[ln.find(number) + len(number):].strip(" .,;"):
            continue
        above = []
        for k in range(n - 1, max(n - 8, 0), -1):
            up = f.lines[k - 1]
            if not up.strip() or account_in(up) or k in f.layout.rows:
                break
            above += [x for x in companies_in(up) if not _A_BANK.search(x)]
        if len(above) == 1:
            f.relation("HOLDS", f.org(above[0]), f.account(number), n)
            f.done(n)


# --- the document as a whole ---
_INTERVIEW = re.compile(r"(?<!\w)(?:interview\w*|interrogation|record of questioning|(?:notes|record) of (?:a |the |our )?(?:conversation|talk)|протокол (?:опроса|допроса|беседы)|опрос\w*|допрос\w*|(?:запись|протокол|содержание) беседы|беседа с(?:о)?|so['’ʻʼ‘]roq\w*|so['’ʻʼ‘]rov (?:bayon\w*|qaydnoma\w*)|suhbat\w*|(?:talk|conversation) with)(?!\w)", re.I)
_STATEMENT = re.compile(r"(?<!\w)(?:(?:written|witness|voluntary) statement|statement of|(?:письменн\w+ )?объяснени[ея]|письменн\w+ (?:показани|заявлени)\w*|объяснительн\w+|yozma tushuntirish\w*|"
                        r"tushuntirish xati|ariza)(?!\w)", re.I)


def speech(f: Reading) -> str | None:
    """'interview' or 'statement' for a document in which people speak: its facts are claims, not records."""
    own = " " + f.doc_id.replace("_", " ")
    if re.fullmatch(r"\W*(?:statement|заявление)\W*", next((ln for _, ln in f.head()), ""), re.I):
        return "statement"
    title, top = " ".join(ln for _, ln in f.head()[:2]) + own, " ".join(ln for _, ln in f.head()[:5]) + own
    if _STATEMENT.search(title) and not re.search(r"bank|account(?!ant)|выписк|hisob(?!ot)", title, re.I):
        return "statement"
    if _INTERVIEW.search(top):
        return "interview"
    return "statement" if _STATEMENT.search(top) and not re.search(r"bank|account(?!ant)|выписк|hisob(?!ot)", top, re.I) else None


TABLES = (flight_table, message_table, relatives_table, approval_sheet, approval_columns, meeting_table, timesheet, door_log, vendor_changes, vendor_history, session_table, event_table, approvals, journal, transfers, statement, guest_table,
          declaration_table, register_table, equipment_list, staff_list, visit_table)


FORMS = (vendor_form, approval_record, payment_record, guest_record, pass_record, staff_card, equipment_record, file_record)


def read_records(doc_id: str, text: str, *, zone: str, places: dict | None, locations: list[dict]) -> Reading:
    """Everything code can read in one document. unread.unread_lines() of the result: what a person should look at."""
    f = Reading(doc_id, text, zone, places, locations)
    if kind := speech(f):
        f.is_a(kind)
        return f
    if calendar(f):
        return f
    swift_copies(f)
    for t in f.layout.tables:
        if not (set(r.line for r in t.rows) & f.read):
            next((take for take in TABLES if take(t, f)), None)
    statement_blocks(f)
    company_register(f)
    for rec in f.layout.records:
        if not set(range(rec.first, rec.last + 1)) <= f.read:
            next((take for take in FORMS if take(rec, f)), None)
    handover_act(f)
    flight_lines(f) or flight_record(f)
    declaration_entries(f) or declaration_form(f)
    people_lines(f)
    approval_lines(f) or minutes(f)
    vendor_lines(f)
    chat(f) or message_lines(f) or visit_lines(f) or door_lines(f) or door_groups(f) or event_lines(f) or agenda(f) or email_header(f) or contract(f)
    requisites(f)
    represented(f)
    introduced_by_title(f)
    device_places(f)
    return f


__all__ = ["read_records", "RULER"]
