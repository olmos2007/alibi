# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""What people say in interviews, interview notes and written statements (D46), in English, Russian and Uzbek.

Code reads what is unmistakable: one event, one time, who and where, said by the speaker as a fact. The answer is
read with its question ('When did you leave the office on 2 April?' - 'Around six'). Left alone, and listed for a
person: what someone else told the speaker, plans and conditions, a time without a day, an hour that may be morning or
evening, 'we' or 'he' that may be several people.

Everything here is a claim: basis 'testimony', with the speaker as claimant. Whether it is true is for the rules to
compare with the records."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from .kind_checks import kind_objection
from .names import _initial, norm_name, words
from .reading import _ORG_WORDS, Reading, companies_in, is_person_like, surely_person, title_case
from .record_reader import _FLIGHT, speech
from .source_values import dated
from .spoken import _IN_IT, OFFICE_HOURS, WINDOWS, A, CaseNames, Clock, Said, clocks, days, open_day, part_of_day, sentences, stretch, stretch_spans, working_hour

_W = r"[^\W\d_]"


def _any(*patterns: str) -> re.Pattern:
    return re.compile("(?<!\\w)(?:" + "|".join(p.replace("'", A) for p in patterns) + ")(?!\\w)", re.I)


# ---------------------------------------------------------------------- the head: who speaks, when
@dataclass
class Head:
    kind: str                                   # 'interview' or 'statement'
    speaker: str | None                         # the id of the speaker in this document
    name: str
    labels: dict[str, str]                      # 'RA' -> 'speaker', 'EB' -> 'asks', 'GR' -> 'other'
    said_on: date | None
    begins: tuple[int, int] | None              # the time the interview began: minutes after midnight, line
    body: int                                   # the first line after the head
    title: str = ""                             # the line that names the speaker in a grammatical case: 'Беседа с А. Расуловым'


_SPEAKS = _any("interviewee", "person interviewed", "interview(?:ed)? (?:with|of)", "respondent", "witness", "statement (?:of|by)", "опрашиваем\\w*", "допрашиваем\\w*", "опрошен\\w*", "респондент",
               "свидетель", "показания да[её]т", "so'ralgan(?: shaxs)?", "so'roq qilin\\w+", "suhbatdosh", "javob beruvchi", "guvoh", "tushuntirish beruvchi")
_ASKS = _any("interviewer", "interviewed by", "conducted by", "asked by", "investigator", "опрашивает", "опросил\\w*", "допросил\\w*", "интервьюер", "провод\\w+", "пров[её]л\\w*", "следователь", "ревизор",
             "so'roq o'tkaz\\w+", "suhbat o'tkaz\\w+", "suhbatni o'tkaz\\w+", "so'rovchi", "tergovchi", "savol beruvchi")
_FIELD = re.compile(r"^\s*([^:\n]{2,45}?)\s*:\s+(\S.*)$")
_WHEN = _any("date", "date and time", "time", "when", "дата", "время", "когда", "sana", "vaqt\\w*")
_BRACKETED = re.compile(rf"({_W}[\w.'’ʻʼ‘ -]{{2,40}}?)\s*\(([A-ZА-ЯЁ]{{2,3}})\)")
_STATES = re.compile(rf"(?:^|(?<=\s))(?:I|Я|Men)\s*,\s*((?:{_W}[\w.'’ʻʼ‘-]*\s*){{2,4}}?)\s*(?=,|\(|\s(?:state|declare|give|make|hereby|born|residing|сообща|заявля|поясня|да[юё]|прожива|ma'lum|bayon|shuni))", re.M)
_MY_NAME = re.compile(rf"(?:my name is|I am|меня зовут|mening ismim)\s+((?:{_W}[\w'’ʻʼ‘-]*\s*){{2,3}}?)\s*(?=[,.(]|$)", re.I | re.M)
_SIGNED = re.compile(rf"(?:[/(]?\s*(?:signed|signature|подпись|подписал[аи]?|imzo)\s*[/)]?\s*[:/]?\s*)((?:{_W}\.\s?){{0,2}}{_W}[\w'’ʻʼ‘-]+(?:\s+{_W}[\w.'’ʻʼ‘-]*){{0,2}})", re.I)
_GENERIC_LABELS = {"q": "asks", "question": "asks", "в": "asks", "вопрос": "asks", "s": "asks", "savol": "asks", "a": "speaker", "answer": "speaker", "о": "speaker", "ответ": "speaker", "j": "speaker", "javob": "speaker"}


def _initials(name: str) -> set[str]:
    """'Abdykadyrov Nurlan' -> AN, NA, and the three letters with a patronymic."""
    first = [w[0].upper() for w in re.findall(rf"{_W}[\w'’-]*", name) if w[0].isupper()][:3]
    return {"".join(x) for x in (first[:2], first[:2][::-1], first, [*first[1:], *first[:1]]) if len(x) >= 2}


def _only_a_day(line: str) -> bool:
    """'Tashkent, 6 November 2026', '22.09.2026   N. Tursunova': a day with a town or a signature, not a sentence."""
    full = [d for d in dated(line) if d[2] and d[3]]
    return len(full) == 1 and len(line.strip()) <= 90 and len(words(line[:full[0][0]] + " " + line[full[0][1]:])) <= 4


def _name_of(value: str) -> str:
    return re.split(r"\s*[,;(]|\s+[-–—]{1,2}\s+|\s{2,}|\.\s+(?=\w{3})", value.strip())[0].strip(" .")


def read_head(f: Reading) -> Head | None:
    """Who speaks in this document and when. None: it is not an interview or a statement. Adds the speaker to `f`."""
    kind = speech(f)
    if kind is None:
        return None
    lines = f.lines
    labels: dict[str, str] = {}
    name, last, when = "", 0, []
    for n, ln in enumerate(lines[:14], 1):
        if last and not ln.strip():
            break
        m = _FIELD.match(ln)
        title = m.group(1) if m else ""
        role = "speaker" if _SPEAKS.search(title) else "asks" if _ASKS.search(title) else None
        if m and not role and not _WHEN.search(title.replace("/", " ")) and re.fullmatch(rf"{_W}{{1,3}}\.?\d*|{_W}{{3,}}", title) and norm_name(title) in _GENERIC_LABELS:
            break                                               # the first question: the head is over
        if role == "speaker" and not name and is_person_like(_name_of(m.group(2))):
            name, last = _name_of(m.group(2)), n
        elif not name and (x := re.search(r"(?:interview(?:ed)?|statement|questioning|talk|conversation)(?:\s+(?:with|of|by)|\s*[-–—:]{1,2})\s+(.+)$", ln, re.I)) and is_person_like(title_case(_name_of(x.group(1)))):
            name, last = title_case(_name_of(x.group(1))), n
        if role:
            last = n
            for i in _initials(_name_of(m.group(2))):
                labels.setdefault(i, role)
            for w in words(_name_of(m.group(2))):
                if len(w) > 3:
                    labels.setdefault(w, role)
        for x in _BRACKETED.finditer(ln):
            labels[x.group(2)] = role or "other"
        when.append((0 if m and _WHEN.search(title.replace("/", " ")) else 1 if clocks(ln) else 2, n, ln))
        if m and not role:
            last = n
    for w in words(name):                                       # 'QODIROVA:' opens what Feruza Qodirova says
        if len(w) > 3:
            labels.setdefault(w, "speaker")
    opens = None
    if not name:
        text = "\n".join(lines)
        m = _STATES.search(text) or _MY_NAME.search(text)
        if m and is_person_like(m.group(1).strip()):
            name, opens = m.group(1).strip(), text[:m.start(1)].count("\n") + 1
        elif m := next((x for x in _SIGNED.finditer(text) if is_person_like(x.group(1).strip())), None):
            name = m.group(1).strip()
    titled = next((ln for ln in lines[:4] if re.search(r"(?<!\w)(?:(?:talk|conversation|interview|meeting|call) with|(?:interview|statement) of|бесед[аы] с(?:о)?|опрос|допрос|объяснени\w+|объяснительная)\s+\S", ln, re.I)), "") if not name else ""
    if kind == "statement":                                     # the head of a statement is short; else the day stands at its end
        end = opens or next((n for n, ln in enumerate(lines, 1) if n > 1 and not ln.strip()), 2)
        when = [x for x in when if x[1] <= max(end, 2) or re.match(r"\W*(?:date\w*|дата|sana)|[^.]{0,60}$", x[2], re.I) and x[1] <= 6]
        when += [(3, n, ln) for n, ln in enumerate(lines, 1) if n > len(lines) - 6 and (_SIGNED.search(ln) or _only_a_day(ln) or re.match(r"\s*(?:date|дата|sana)\W", ln, re.I))]
    said_on = begins = None
    for _, n, ln in sorted(when):
        full = sorted(d for d in dated(ln) if d[2] and d[3])
        if full:
            _, e, y, mo, d = full[0]
            said_on = date(y, mo, d)
            later = clocks(ln[e:]) or clocks(ln)
            begins = (later[0].options[0], n) if kind == "interview" and later else None
            break
    if said_on is None and (own := [d for d in dated(f.doc_id.replace("_", " ")) if d[2] and d[3]]):
        said_on = date(*own[0][2:])
    if begins is None and kind == "interview":
        begins = next(((c[0].options[0], n) for p, n, ln in sorted(when) if p == 0 and (c := clocks(ln))), None)
    body = opens or next((n + 1 for n in range(max(last, 1), len(lines)) if not lines[n - 1].strip()), 2)
    return Head(kind, f.person(name) if name else None, name, labels, said_on, begins, body, titled)


# ---------------------------------------------------------------------- turns, points, sentences
@dataclass
class Unit:
    question: Said | None
    answer: Said


_REMARK = re.compile(r"\[[^\]]*\]|\((?:pause|no answer|points?|laughs|shows|looks|silence|silent|long|sighs|crying|note|пауза|молчит|не ответил\w*|смеётся|смеется|показывает|вздыхает|pauza|sukut|jim)\b[^)]*\)", re.I)
_ENDS = re.compile(r"\s*[-–—=*]{1,3}\s*(?:end|interview (?:ended|closed|concluded)|конец|опрос (?:окончен|завершён|завершен)|tugadi|suhbat tugadi)(?!\w)|\s*(?:read and (?:confirmed|signed)|transcript:|audio file|с моих слов|протокол прочитан|attachments?:|o['’ʻʼ‘]qib chiq\w+|so['’ʻʼ‘]zlarimdan)", re.I)
_LABEL = re.compile(rf"^\s*((?:{_W}\.?\s?){{1,3}}|{_W}[\w.'’ʻʼ‘-]+(?:\s{_W}[\w.'’ʻʼ‘-]*)?)\s?\d{{0,3}}\s*[:.)]\s+(?=\S)")
_POINT = re.compile(r"^\s*(?:\d{1,2}[.)]|[-*•–—])\s+(?=\S)")


def _role(label: str, head: Head) -> str | None:
    key = label.strip().rstrip(".").strip()
    own = head.labels.get(key) or head.labels.get(key.replace(".", "").replace(" ", "")) or next((head.labels[w] for w in words(key) if w in head.labels), None)
    if own:
        return own
    if _SPEAKS.fullmatch(key):
        return "speaker"
    return "asks" if _ASKS.fullmatch(key) else _GENERIC_LABELS.get(key.lower())


def _other_labels(body: list[tuple[int, str]], head: Head) -> dict[str, str]:
    """'Hakimov:' again and again next to 'Qodirova:', whom the head names: the one who asks; a third one is neither."""
    found: dict[str, list[str]] = {}
    for _, ln in body:
        if (m := _LABEL.match(ln)) and m.group(0).rstrip().endswith(":"):
            found.setdefault(m.group(1).strip(), []).append(ln)
    if not any(_role(k, head) == "speaker" for k in found):
        return {}
    unknown = {k: v for k, v in found.items() if len(v) >= 2 and _role(k, head) is None}
    asks = max(unknown, key=lambda k: sum(ln.rstrip().endswith("?") for ln in unknown[k]), default=None)
    known = any(_role(k, head) == "asks" for k in found)
    return {k: "asks" if k == asks and not known else "other" for k in unknown}


def units(f: Reading, head: Head) -> tuple[list[Unit], bool]:
    """(the answers with their questions, or the points and paragraphs; True if it is a conversation)."""
    end = next((n for n, ln in enumerate(f.lines, 1) if n > head.body and (_ENDS.match(ln) or re.match(r"\s*[/(]?\s*(?:signed|подпись|imzo)\s*[/):]", ln, re.I))), len(f.lines) + 1)
    body = [(n, _REMARK.sub(" ", ln)) for n, ln in enumerate(f.lines, 1) if head.body <= n < end]
    turns: list[tuple[str | None, list[tuple[int, str]]]] = []
    fresh = True
    others = _other_labels(body, head)
    for n, ln in body:
        m = _LABEL.match(ln)
        role = (_role(m.group(1), head) or others.get(m.group(1).strip())) if m else None
        if role:
            turns.append((role, [(n, ln[m.end():])]))
        elif not ln.strip():
            fresh = True
            continue
        elif turns and not fresh:
            turns[-1][1].append((n, ln))
        else:
            turns.append((None, [(n, ln)]))
        fresh = False
    if sum(1 for r, _ in turns if r == "speaker") < 1:
        dashes = [(n, ln) for n, ln in body if re.match(r"\s*[-–—]\s+\S", ln)]
        if sum(1 for _, ln in dashes if ln.rstrip().endswith("?")) >= 2:        # '- When did you leave?' / '- At six.'
            turns = [("asks" if ln.rstrip().endswith("?") else "speaker", [(n, re.sub(r"^\s*[-–—]\s+", "", ln))]) for n, ln in dashes]
    if any(r == "speaker" for r, _ in turns):
        out, asked = [], []
        for role, part in turns:
            if role == "asks":
                asked = asked + part if out and out[-1] is None else part
                out.append(None)
            elif role == "speaker":
                out.append(Unit(Said(asked) if asked else None, Said(part)))
        return [u for u in out if u], True
    blocks: list[list[tuple[int, str]]] = []
    fresh = True
    for n, ln in body:
        m = _POINT.match(ln)
        if not ln.strip():
            fresh = True
            continue
        if m or fresh:
            blocks.append([])
        blocks[-1].append((n, ln[m.end():] if m else ln))
        fresh = False
    return [Unit(None, Said(b)) for b in blocks], False


_CUT = re.compile(r"[,;:]\s+|\s[-–—]{1,2}\s|\s+(?=(?:and|but|then|when|while|where|because|so|after which|before|after|until|till|that|which|who|whom|whose|if|whether|although|though|unless|since|"
                  r"и|а|но|затем|потом|когда|где|пока|поскольку|потому|который|которая|которые|которую|которого|что|чтобы|если|после того|до того|перед тем|хотя|куда|откуда|как|"
                  r"va|keyin|lekin|ammo|so['’ʻʼ‘]ng|chunki|agar)\s)", re.I)
# what such a part may begin with that hangs on the one before it
_HANGS = re.compile(r"\s*(?:when|while|as|because|after|before|until|till|since|although|though|if|когда|пока|потому|поскольку|хотя|если|chunki|agar)\s", re.I)
# 'It was at ten that we signed': one event, not two clauses
_CLEFT = re.compile(r"\s*(?:it|this|that) (?:was|must have been)(?!\w)[^,;]*$", re.I)
_JOINS = re.compile(r"^\s*(?:and|but|then|so|и|а|но|затем|потом|va|keyin|lekin|ammo|so['’ʻʼ‘]ng)\s", re.I)
_NOT_RU_VERB = set("""отдел стол зал пол угол протокол персонал канал филиал терминал журнал сигнал материал металл мал или если дела дело число числа стола школа школы зала сила около масло поле мыло
    село села кресло кабель апрель павел камол жамол икбол мало ли предел раздел тыл узел футбол вокзал подвал квартал интервал генерал потенциал капитал оригинал мог""".split())
_RU_VERB = re.compile(r"(?<!\w)([а-яё]{2,}(?:л|ла|ло|ли|лся|лась|лось|лись)|(?:при|у|от|под|до|вы|за|пере|раз|с)?(?:в[её]з|н[её]с)(?:ся)?|(?:с|по)мог)(?!\w)", re.I)
_VERB = re.compile(r"(?<!\w)(?:was|were|is|are|am|had|has|have|did|do|does|been|went|took|got|came|left|met|saw|gave|told|said|brought|made|knew|know|thought|think|remember|sent|wrote|flew|drove|(?-i:sat)|stood|ran|began|kept|"
                   r"put|paid|bought|sold|spoke|found|held|heard|felt|lost|let|would|could|should|will|can|must|(?<!\d-)(?<!\d )(?<!\d of )(?-i:may)(?!\s+(?:\d|kun|oy))|might|[a-z]{2,}ed|i['’]m|we['’]re|it['’]s|he['’]s|she['’]s|"
                   rf"{_W}+(?:dim|dik|di|dilar|dingiz|ganman|ganmiz|gandim|gandik|yapman|yapmiz|masdim|madim|madik|edim|edik|edi)(?:mi)?|emas\w*|yo['’ʻʼ‘]q|bor)(?!\w)", re.I)


def has_verb(text: str) -> bool:
    return bool(_VERB.search(text)) or any(m.group(1).lower() not in _NOT_RU_VERB for m in _RU_VERB.finditer(text)) \
        or bool(re.search(r"(?<!\w)(?:подписан[аоы]?|согласован[аоы]?|есть|нет|не знаком[аы]?)(?!\w)", text, re.I))


def clauses(text: str) -> list[tuple[int, int]]:
    """A sentence cut into parts with a verb each. 'At nine I came, at six I left' gives two; a part without a verb
    ('on the 5th of May,') goes to the one it stands before, or after which it was added."""
    whole = stretch_spans(text)
    cuts = [0] + [m.end() for m in _CUT.finditer(text) if not any(a < m.end() < b for a, b in whole) and not (_CLEFT.match(text[:m.start()]) and re.match(r"(?:that|when)(?!\w)", text[m.end():], re.I))] + [len(text)]
    parts = [(a, b) for a, b in zip(cuts, cuts[1:]) if text[a:b].strip()]
    out: list[list[int]] = []
    lead: int | None = None                                     # where a part without a verb began that waits for the next
    for a, b in parts:
        if lead is not None and out and _HANGS.match(text[a:b]):
            out[-1][1], lead = a, None
        if has_verb(text[a:b]):
            out.append([a if lead is None else lead, b])
            lead = None
        elif not out or _JOINS.match(text[a:b]) and len(text[a:b].split()) > 1:
            lead = a if lead is None else lead
        elif lead is None:
            out[-1][1] = b
    if lead is not None:
        if out:
            out[-1][1] = len(text)
        else:
            out.append([lead, len(text)])
    return [(a, b) for a, b in out]


# ---------------------------------------------------------------------- words for what happened
_KINDS = (
    ("SIGNATURE", _any("(?:counter-?)?signed(?! (?:off|up|out)(?!\\w))(?! in(?:to)?(?: (?:at|to|on|with|as|from)(?!\\w)|[^\\w ]|$))(?! on (?:to|with)(?!\\w))", "(?:the |our )?signing (?:was|took place|happened)",
                       "подпис(?:ал|ала|али|ывал|ывала|ывали|ан|ана|ано|аны|ывался|ывались|ались)", "подписание (?:было|состоялось|прошло|проходило)",
                       "imzola(?:dim|dik|di|dilar|ganman|ganmiz|gandim|gandik|gan|ndi|ngan|dingiz|dingizmi|digiz)", "imzo (?:chekdi[mk]?|qo'ydi[mk]?|chekkan\\w*|qo'ygan\\w*)")),
    ("MEETING", _any("met(?! (?:the|our|all|its|their|my) (?:deadlines?|targets?|requirements?|conditions?|goals?|needs?|budgets?)(?!\\w))",
                     "(?:had|held|have had) (?:(?:a|an|our|the|another|one|short|long|brief|quick|first|second) ){0,3}(?:[\\w-]+ )?meeting", "(?:had|have had) (?:[\\w-]+ ){0,2}(?:lunch|dinner|coffee|breakfast|tea) with",
                     "(?:held|chaired) (?:a|an|the|our) (?:[\\w-]+ ){0,3}(?:meeting|session)", "пров(?:[её]л|ела|ели|одил[аи]?) (?:\\w+ )?(?:совещани\\w*|встреч\\w*|собрани\\w*|переговор\\w*)", "(?:yig'ilish|majlis|uchrashuv|muzokara)\\w* (?:\\w+ )?(?:o'tkaz|qil)(?:dim|dik|ganman|ganmiz)",
                     "(?:the |our )?(?:meeting|negotiations|talks) (?:was|were|took place|started|began|happened)", "(?:at|in|attended|joined|took part in) (?:a |an |the |our )?(?:[\\w-]+ ){0,3}(?:meeting|negotiations)", "kick-?off", "saw each other", "sat down with", "got together",
                     "встре(?:тил|тила|тили|тились|тился|тилась|чался|чалась|чались|чали|чал|чала)", "(?:увиделись|виделись)", "(?:была |состоялась |прошла |проходила |началась )(?:\\w+ )?встреча", "встреча (?:с \\w+ (?:\\w+ )?)?(?:была|состоялась|прошла|проходила|началась)",
                     "(?:был|была|были|участвовал[аи]?) (?:на|в) (?:\\w+ )?(?:встрече|совещании|переговорах)", "совещание (?:было|прошло|состоялось|началось)",
                     "uchrash(?:dim|dik|di|dilar|ganman|ganmiz|gandik|gandim|gan edik|dingiz|dingizmi)", "ko'rish(?:dim|dik|ganman|ganmiz|gan edik)", "uchrashuv(?:imiz)? (?:bo'ldi|bo'lgan\\w*|o'tdi|boshlandi)", "(?:uchrashuvda|yig'ilishda|majlisda) (?:\\w+ )?(?:qatnash\\w+|bo'ldi[mk]?|edi[mk]?)")),
    ("IN_PERSON_FILING", _any("submitted", "filed", "handed in", "lodged", "dropped off", "подал[аи]?", "подавал[аи]?", "сдал[аи]?", "сдавал[аи]?", "представил[аи]?", "topshir(?:dim|dik|di|ganman|ganmiz|gandim|dingiz\\w*)")),
    ("CREDENTIAL_SHARED", _any("gave", "sent", "told", "shared", "texted", "messaged", "dictated", "wrote", "дал[аи]?", "сказал[аи]?", "отправил[аи]?", "скинул[аи]?", "прислал[аи]?", "передал[аи]?", "сообщил[аи]?",
                               "продиктовал[аи]?", "написал[аи]?", "berdi[mk]?", "bergan\\w*", "aytdi[mk]?", "yubordi[mk]?", "jo'natdi[mk]?")),
    ("VPN_LOGIN", _any("connected", "logged (?:in|on)", "signed in", "used", "was on", "подключал(?:ся|ась|ись)", "подключил(?:ся|ась|ись)", "заш[её]л", "зашла", "заходил[аи]?", "вош[её]л", "вошла", "ulan(?:dim|dik|ganman|ganmiz)", "kir(?:dim|dik|ganman)")),
    ("FLIGHT", _any("(?:my |our |the )?flight", "flew", "took off", "my plane", "our plane", "the plane", "(?:мой |наш )?рейс\\w*", "вылет\\w*", "улетел[аи]?", "летел[аи]?", "самол[её]т", "reys\\w*", "uch(?:dim|dik|ib ket\\w+|ganman)", "samolyot\\w*")),
    ("LANDED", _any("landed", "land", "touched down", "прилет\\w*", "приземлил\\w*", "qo'n(?:dik|dim|di)", "yetib (?:keldik|keldim|bordik|bordim)")),
    ("ARRIVAL", _any("arrived", "checked in(?:to| at| to)(?! (?:for|online)(?!\\w))", "засел(?:ился|илась|ились)", "посел(?:ился|илась|ились)", "turned up", "showed up", "(?:came|got|arrived|returned|was(?= back)|were(?= back))(?: back)? home", "got back(?: to)?", "was back(?= (?:at|in|to)(?!\\w))", "came (?:in|to|into|back to)", "got (?:in|to)", "reached", "returned to", "(?:came|got|went|drove|flew|returned) back", "(?:went|drove|ran|walked|travelled|headed) (?:over |out |back )?to(?= (?!bed|sleep|see|get|buy|have|meet|pick|find|check|work with)(?:the |our |his |her |their |my )?\\w)",
                 "(?:ходил|съездил|ездил|сходил|заехал|зашел|зашёл|поехал|пош[её]л|заходил|отправил(?:ся|ась|ись)|съездила)[аи]? (?=(?:в|во|на|к)(?!\\w))", "qayt(?:dim|dik|di|dilar|ganman|ganmiz|dingiz\\w*|ib kel\\w+)", "bordi[mk]?", "borgan(?:man|miz|di\\w*)", "приш[её]л", "пришла", "пришли", "появил(?:ся|ась|ись)", "подъехал[аи]?", "приехал[аи]?", "прибыл[аи]?", "вернул(?:ся|ась|ись)", "keldi[mk]?", "kelgan\\w*", "yetib (?:keldi[mk]?|bordi[mk]?)", "arrive", "come (?:in|to)", "keldingiz\\w*")),
    ("DEPARTURE", _any("left(?! (?:it|them|him|her|behind|over|hand|side|my|a|an|some|no|nothing|the (?:documents?|papers?|keys?|bag|laptop|phone|car|job|company|stick|drive))(?!\\w))", "leave(?= (?:the|work|that|for|your|at))", "departed", "walked out", "went home",
                       "уш[её]л", "ушла", "ушли", "уехал[аи]?", "выш[её]л(?: из)?", "вышла(?: из)?", "вышли(?: из)?", "покинул[аи]?", "ketdi[mk]?", "ketgan\\w*", "chiq(?:dim|dik|di|ib ket\\w+|ganman|ganmiz)", "ketdingiz\\w*", "jo'nadi[mk]?")),
    ("SAW", _any("saw", "noticed", "spotted", "ran into", "bumped into", "see", "видел[аи]?", "увидел[аи]?", "заметил[аи]?", "застал[аи]?", "ko'rdi[mk]?", "ko'rdingiz\\w*", "ko'rgan\\w*", "ko'rib qoldi[mk]?")),
    ("SIGHTING", _any("was", "were", "been", "stayed", "remained", "sat", "worked", "waited", "был[аи]?", "находил(?:ся|ась|ись)", "сидел[аи]?", "работал[аи]?", "оставал(?:ся|ась|ись)", "остал(?:ся|ась|ись)", "ждал[аи]?", "пробыл[аи]?",
                      "edi[mk]?", "bo'ldi[mk]?", "bo'lgan\\w*", "ishladi[mk]?", "o'tirdi[mk]?", "kutdi[mk]?", "edingiz\\w*")),
)
# 'When did you sign it?': the plain form of a verb speaks of what happened only in a question
_DID = {"SIGNATURE": "sign", "MEETING": "meet", "IN_PERSON_FILING": "(?:submit|file|hand in|lodge)", "CREDENTIAL_SHARED": "(?:give|send|tell|share)", "VPN_LOGIN": "(?:connect|log (?:in|on)|use)",
        "FLIGHT": "(?:fly|take off)", "LANDED": "land", "ARRIVAL": "(?:arrive|come|get (?:to|in|back)|return|go (?:back )?to)", "DEPARTURE": "(?:leave|depart|go home)", "SAW": "(?:see|notice)"}
_DID = {k: re.compile(rf"(?<!\w)(?:did|do|does) (?:\w+[ .]+){{1,4}}?(?P<verb>{v})(?!\w)", re.I) for k, v in _DID.items()}
_ROLES = {"SIGNATURE": "signer", "MEETING": "attendee", "IN_PERSON_FILING": "actor", "CREDENTIAL_SHARED": "sender", "VPN_LOGIN": "credential", "FLIGHT": "passenger", "ARRIVAL": "actor", "DEPARTURE": "actor", "SIGHTING": "actor"}
# 'When was the contract signed?', 'Where was contract TB-17 signed?': the paper stands between the two words
_ASKED_PASSIVE = re.compile(r"(?<!\w)(?:was|were|is)\s+(?:the |this |that |your |our )?(?:[\w-]+ ){0,3}?(?:contract|agreement|deal|paper|document|act|deed|annex|addendum)s?\s+(?:no\.? |number )?(?:[\w/.-]*\d[\w/.-]*\s+)?(?:with [\w .-]{2,40}? )?(?:actually |really )?signed(?!\w)", re.I)
_PASSIVE = _any("(?:was|were|is|been|got|being)(?: \\w+)? (?:counter-?)?signed", "подписан[аоы]?", "подписывал(?:ся|ись)", "imzolan\\w+", "(?:the |our )?signing (?:was|took place|happened)", "подписание \\w+",
                "(?:the |our )?(?:meeting|negotiations|talks) (?:was|were|took place|started|began|happened)", "встреча (?:была|состоялась|прошла|проходила|началась)", "(?:была|состоялась|прошла) (?:\\w+ )?встреча", "uchrashuv(?:imiz)? \\w+")
_PAPERS = _any("registration\\w*", "documents?", "papers?", "application\\w*", "forms?", "charter", "notice", "документ\\w*", "заявлени\\w*", "бумаг\\w*", "пакет\\w*", "устав\\w*", "hujjat\\w*", "ariza\\w*", "qog'oz\\w*")
_OTHER_PAPER = _any("waybill\\w*", "delivery note", "receipt", "invoice\\w*", "act of acceptance", "acceptance (?:act|certificate)", "order", "накладн\\w*", "акт\\w*", "сч[её]т\\w*", "расписк\\w*", "приказ\\w*", "yuk xati\\w*", "dalolatnoma\\w*", "hisob-faktura\\w*", "tilxat\\w*", "buyruq\\w*")
_CONTRACT = _any("contract\\w*", "agreement\\w*", "договор\\w*", "контракт\\w*", "соглашени\\w*", "shartnoma\\w*", "kelishuv\\w*")
_SECRET = _any("passwords?", "login details", "credentials", "passcode", "парол\\w*", "parol\\w*")
_NOT_THERE = _any("by phone", "on the phone", "over the phone", "phone call", "online", "via (?:zoom|teams|skype|video|telegram|whatsapp)", "video ?call", "on (?:zoom|teams|skype)", "по телефону", "онлайн", "по видео\\w*", "в (?:зуме|телеграме|ватсапе)",
                  "telefon orqali", "telefonda", "onlayn", "video orqali")

_NOT = _any("not", "\\w+n't", "never", "nobody", "no one", "neither", "nor", "cannot", "не", "никогда", "ни разу", "никто", "нигде", "hech\\w*", "emas\\w*", "yo'q")
_UZ_NOT = re.compile(rf"(?<!\w){_W}+(?:ma(?:dim|dik|di|gan\w*|y\w*|sdan)|mas(?:dim|dik|di))(?!\w)", re.I)
_PLAN = _any("scheduled", "arranged", "invited", "назначен\\w*", "запланирован\\w*", "приглаш[её]н\\w*", "пригласил\\w*", "не исключ\\w+", "belgilan\\w*", "taklif qil\\w*", "would(?:n't)?", "could(?:n't)?", "should(?:n't)?", "might", "(?-i:may) (?:have|not|be|well)", "if", "plan(?:s|ned|ning)?", "going to", "wanted", "wants?", "supposed", "intend(?:s|ed)?", "agreed to", "ha(?:d|ve|s) to", "about to", "asked (?:\\w+ )?(?:\\w+ )?to", "will", "(?:was|were|am|is|are) to (?:be|meet|sign|come|leave|go|arrive|attend|see)", "doubt\\w*", "unlikely", "instead of", "сомнева\\w+", "вряд ли", "едва ли", "вместо", "shubha\\w*", "due to (?:leave|arrive|meet|sign)", "hoped",
             "бы", "должн\\w+", "хотел\\w*", "собирал\\w*", "планировал\\w*", "если", "просил\\w*", "попросил\\w*", "договорил\\w*", "обещал\\w*", "нужно было", "надо было", "moqchi\\w*", "kerak\\w*", "agar", "rejala\\w*", "va'da\\w*", "iltimos\\w*")
_UNSURE = _any("возможно", "вероятно", "может быть", "possibly", "balki", "(?:I )?(?:do not|don't|cannot|can't|could not|couldn't) (?:remember|recall|say)(?: exactly| precisely| for sure| the exact time)?", "(?:I am |I'm )?not (?:quite |entirely )?sure(?: exactly)?", "I (?:think|believe|guess|suppose)", "if I remember (?:correctly|right\\w*|well)",
               "probably", "maybe", "perhaps", "as far as I (?:remember|recall)", "точно не помню", "не помню(?: точно)?", "не уверен[а]?", "кажется", "по-моему", "наверное", "вроде(?: бы)?", "если не ошибаюсь", "насколько помню", "aniq eslay olmayman", "eslay olmayman", "adashmasam", "menimcha", "shekilli", "(?:must|would|may|might|could) have been", "should be around", "должно быть", "скорее всего", "ehtimol")
# 'perhaps Nazarov was at the site': not a statement that he was, unless it is the hour that is doubtful
_MAYBE = _any("perhaps", "maybe", "possibly", "probably", "it is possible", "(?:must|may|might|could) (?:well )?have", "возможно", "вероятно", "наверное", "может быть", "должно быть", "скорее всего", "ehtimol", "balki", "shekilli")
_TOLD = _any("told", "said", "says?", "claim(?:s|ed)?", "mentioned", "wrote", "reported", "informed", "assured", "explained", "according to", "heard", "сказал\\w*", "говорил\\w*", "говорит", "рассказ\\w+", "сообщил\\w*", "утвержда\\w+", "со слов", "по словам", "слышал\\w*", "писал\\w*", "написал\\w*", "объяснил\\w*", "поясни\\w*",
             "aytdi", "aytgan\\w*", "aytishicha", "dedi", "degan\\w*", "eshitdi[mk]", "so'zlariga ko'ra", "yozdi")
_WAS_TOLD = _any("was told", "were told", "I heard", "we heard", "as far as I know", "apparently", "allegedly", "reportedly", "supposedly", "(?:know|knew|learn(?:ed|t)|found out|understood|understand|gathered|heard) from", "(?:learn(?:ed|t)|found out|understand|understood|gathered)(?: later)? that", "it turned out", "they sa(?:y|id)", "people say", "on (?:the |a |an )?(?:\\w+ )?(?:camera|cctv|video|footage|recording|photo|photograph|picture|screen)", "по камер\\w+", "на (?:видео|видеозаписи|камер\\w+|записи|фото|фотографи\\w+)", "(?:kamera|video|surat|foto)da",
                 "(?:from|in|according to) the (?:\\w+ )?(?:log|logs|report|records?|register|camera|cameras|footage)", "мне (?:сказали|рассказали|сообщили|говорили)", "слышал[а]?", "говорят", "насколько (?:я )?знаю", "якобы", "(?:узнал|узнала|знаю|известно) (?:от|из|со слов)", "от \\w+ (?:я )?(?:узнал|узнала|знаю|слышал|слышала)",
                 "стало известно", "оказалось", "выяснилось", "судя по", "по (?:журналу|камерам|записям|данным)", "aytishlaricha", "eshitdim", "bilishimcha", "ekan", "ma'lum bo'l\\w+")
# 'according to Nazarov': his words, unless he is the one who speaks
_IN_WORDS_OF = _any("according to", "in the words of", "по словам", "со слов", "по (?:его|её|ее|их) словам", "с (?:его|её|ее|их) слов", "so'zlariga ko'ra", "(?:\\w+ning |uning )?aytishicha")

_PRONOUN = re.compile(r"(?<![\w'’])(?:(?P<i>I|[Яя]|[Mm]en|[Mm]yself)|(?P<we>[Ww]e|[Мм]ы|[Bb]iz|[Ii]kkalamiz|[Ii]kkimiz)|(?P<he>[Hh]e|[Ss]he|[Оо]на?|[Uu](?=\s))|(?P<many>[Tt]hey|[Оо]ни|[Uu]lar|[Ee]veryone|[Вв]се)|"
                      r"(?P<you>[Yy]ou|[Вв]ы|[Тт]ы|[Ss]iz|[Сс]из)|(?P<who>who|который|которая|[Kk]to|[Кк]то(?!-))|(?P<any>[Nn]obody|[Nn]o one|[Ss]omeone|[Ss]omebody|[Aa]nybody|[Aa]nyone|[Нн]икто|[Кк]то-то|[Кк]то-нибудь|[Hh]ech kim|[Kk]imdir)|(?P<no>it|It|this|This|that|That))(?!\w)")
_OF = re.compile(r"(?:^|(?<=[\s(«\"“]))(?:with|of|by|from|to|for|between|about|behind|near|next to|against|except|с|со|от|у|для|к|ко|о|об|из|про|после|без|перед|за|при|via|like)\s+(?:(?:my|our|his|her|the|own|моим|моей|нашим|нашей|неким|некой)\s+)?(?:\w+\s+){0,1}$", re.I)
_WITH = re.compile(r"(?<!\w)(?:with|together with|alongside|между|between|с|со|вместе с)\s+(?:(?:my|our|his|her|the|моим|моей|нашим|нашей)\s+)?(?:\w+\s+){0,2}$", re.I)
_AND = re.compile(r"(?<!\w)(?:and|и|va|&|,)\s+$", re.I)
_FILL = set("""and but then so also just only finally later first after that on at in around about the of a an day morning evening afternoon night personally together already still yes no well both all had have has was were did been actually
    now remember normal confirm state declare until i'd by once again early late soon exactly sharp o'clock clock time local when while since am pm approximately shortly next same this because there here back directly straight myself himself herself
    monday tuesday wednesday thursday friday saturday sunday may right ok okay indeed true correct into from to
    и а но затем потом также только лично вместе уже ещё еще да нет ну оба обе около примерно в во на утром вечером днём днем ночью часов часа час минут тогда там тут здесь сначала ровно что как сам сама сами вдвоём вдвоем был была были того тот этот этот же день вечер утра вечера дня ночи
    понедельник вторник среду четверг пятницу субботу воскресенье примерно где-то где когда году года г точно именно с к до после сразу его её ее их это втроём
    va keyin so'ng ham faqat shaxsan birga allaqachon yana ha yo'q soat kuni kun da ga dan o'sha shu ertalab kechqurun oqshom tunda tushdan taxminan chamasi yil yili oldin dushanba seshanba chorshanba payshanba juma shanba yakshanba o'zim ikkalamiz ikkimiz esa bo'lsa
    it this where what who which how far do does did else any time exactly kim kimlar qayerda qachon qayerga necha nechada где куда откуда кто во сколько ли usually normally обычно odatda""".split())
_THING = re.compile(rf"(?<!\w)(?:(?:the |this |that |our |a |one |both |two |three |all |supply |original )*(?:contracts?|agreements?|papers?|documents?|copies|copy|waybill|order|act|supplement)(?: (?:no\.?|number))?|договор\w*|контракт\w*|соглашени\w*|бумаг\w*|документ\w*|накладн\w*|акт|акты|экземпляр\w*|"
                    rf"shartnoma\w*|hujjat\w*|qog{A}oz\w*|yuk xati\w*|paperwork|registration|password|парол\w*|parol\w*)(?!\w)", re.I)
_YES = re.compile(r"^\s*(?:(?:(?:yes|yeah)[,.]?\s+)?(?:I|we|he|she|they) (?:did|was|were|have|had)(?=\s*(?:[,.;]|$))|yes|yeah|correct|that is (?:right|correct|true)|that['’]s (?:right|correct|true)|right|exactly|да|верно|именно|правильно|ha|shunday|to['’ʻʼ‘]g['’ʻʼ‘]ri)(?!\w)", re.I)
_NO = re.compile(r"^\s*(?:no|never|not at all|nothing|none|нет|никогда|никакого|никакой|никто|ничего|yo['’ʻʼ‘]q|hech\w*)(?!\w)", re.I)
_IT_WAS = re.compile(r"^\s*(?:it|that|this) (?:was|happened|took place|(?:must|would|may|might|could) have been)(?!\w)|^\s*(?:это|дело) (?:был[ао]?|происходило)(?!\w)|^\s*было это|^\s*(?:bu|shu)(?!\w).*(?:edi|bo['’ʻʼ‘]l\w+)", re.I)

# 'I left at six. No, wait, at seven', 'That was a mistake': what was said just before is taken back
_TAKES_BACK = re.compile(r"^[\s\"'«“„(–—-]*(?:(?:oh|ah|hm+|ой|ах|а|и|and|but|но|lekin)[\s,]+)?(?:(?:no|нет|yo['’ʻʼ‘]q)\s*[,.;:–—-]+|(?:no|нет)\s+(?:wait|sorry|i mean|that|it|this|это|погодите|подождите|я|вру)(?!\w)"
                         r"|(?:wait|sorry|excuse me|pardon|correction|i mean|or rather|rather|scratch that|ой|извините|простите|виноват[аы]?|погодите|подождите|вернее|точнее|поправка|то есть|вру|kechirasiz|uzr|to['’ʻʼ‘]g['’ʻʼ‘]rirog['’ʻʼ‘]i|aniqrog['’ʻʼ‘]i|ya['’ʻʼ‘]ni)(?!\w))", re.I)
_WAS_WRONG = _any("(?:that|this|it)(?: is| was|'s) (?!not |no |never )(?:\\w+ ){0,2}(?:wrong|mistaken|untrue|false|incorrect|inaccurate|(?:mistake|error|lie)(?! to| by| of| for| on))", "(?:that|this|it)(?:(?: is| was|'s) not| isn't| wasn't)(?: \\w+)? (?:true|right|correct|so|the case|what happened|how it (?:was|happened))", "I (?:was|am|have been) (?:wrong|mistaken|confused|lying)", "I (?:lied|misspoke|made a mistake|made an error|mixed (?:it |this |that )?up|got (?:it|this|that) wrong|got confused|take (?:it|that|this) back|withdraw|(?:want|wish|have|need|would like) to correct)", "let me correct", "my mistake",
                  "это (?:не так|не правда|неправда|неверно|не верно|ложь|(?:была |моя |было )?(?:ошибка|неправда|ложь))", "был[ао]? (?:это )?(?:не так|неправдой|ошибкой)", "я (?:ошиб(?:ся|лась)|оговорил(?:ся|ась)|перепутал[аи]?|соврал[аи]?|солгал[аи]?|беру (?:это |свои )?\\w* ?(?:обратно|назад))", "(?:хочу|должна?|прошу) (?:это )?(?:исправить|поправить)\\w*", "поправлюсь",
                  "bu (?:noto'g'ri|xato|yolg'on|to'g'ri emas|unday emas)", "adashdim", "adashibman", "yanglishdim", "yanglishibman", "xato aytdim", "noto'g'ri aytdim", "yolg'on gapirdim")
_IN_FACT = re.compile(r"^\s*(?:actually|in fact|in reality|the truth is|to be (?:exact|precise|honest)|на самом деле|в действительности|по правде|если точно|aslida|rostini aytsam|haqiqatda)(?!\w)", re.I)
_MAYBE_OTHERWISE = re.compile(r"^\s*(?:or )?(?:maybe|perhaps|possibly|probably|it (?:may|might|could) (?:also )?have been|может|может быть|возможно|наверное|balki|ehtimol)(?!\w).{0,40}?(?<!\w)(?:later|earlier|another|different|позже|раньше|другой|другая|другое|в другой|keyinroq|oldinroq|boshqa)(?!\w)", re.I)
# in notes on an interview: what the one who writes them concludes, not what the speaker said
_CONCLUDES = re.compile(r"^\s*(?:\d{1,2}[.)]\s*)?(?:(?:interviewer|investigator|auditor|author)(?:['’]s)?\s+|my\s+|general\s+|краткие\s+|общи[ей]\s+)?(?:conclusions?|assessment|evaluation|findings|opinion|summary|impressions?|выводы?|заключение|резюме|оценка|мнение|xulosa|xulosalar|fikr)\s*(?:[:.–—-]|$)", re.I)
_REMARKS = re.compile(r"^\s*(?:(?:interviewer|investigator|auditor)(?:['’]s)?\s+|my\s+)?(?:note|comment|remark|n\.\s?b\.|примечание|комментарий|замечание|от себя|izoh)\s*(?:[:.–—-]|$)", re.I)
_AUTHOR_THINKS = _any("in my (?:view|opinion|judg(?:e)?ment)", "my impression", "it (?:appears|seems|follows)(?: to me)?", "I (?:\\w+ )?(?:conclude|believe|think|consider|assume|suspect)", "по моему мнению", "на мой взгляд", "считаю", "полагаю", "думаю", "предполагаю", "прихожу к выводу", "(?:мною|мной|нами)", "установлено", "установил[аи]?", "следовательно", "таким образом", "fikrimcha", "menimcha", "xulosa qil\\w+", "aniqlandi")
# days a text shifts without naming them: the day named before is then not the day meant
_SHIFT = _any("next (?:day|morning|evening|week|month)", "following (?:day|morning|evening|week)", "(?:the )?day (?:after|before)", "(?:\\w+) (?:days?|weeks?|months?) (?:later|earlier|after|before|ago)", "later that (?:week|month)", "previous (?:day|evening|week)", "earlier that week",
              "на следующ\\w+", "наутро", "через \\w+(?: \\w+)? (?:дн\\w+|недел\\w+|месяц\\w*)", "через (?:день|неделю|месяц)", "накануне", "спустя", "дн[её]м раньше", "ertasi(?:ga)?(?: kuni)?", "keyingi (?:kun|hafta|oy)\\w*", "\\w+ (?:kun|hafta|oy)dan (?:keyin|so'ng)", "bir kun oldin")
_STRETCH = re.compile(r"\d{1,2}[\s-]*[^\W\d_]*dan\s+\d{1,2}[\s-]*[^\W\d_]*gacha|(?<!\w)(?:from|between|с|со|между)\s+(?:the\s+)?\d{1,2}(?:st|nd|rd|th|-го)?(?:\s+[a-zа-яё]+(?:\s+\d{4})?)?\s+(?:to|till|until|and|through|по|до|и)\s+(?:the\s+)?\d{1,2}|\d{1,2}\s*[-–]\s*\d{1,2}[\s-]+(?:[a-zа-яё]{3,})", re.I)
_WEEKDAYS = (("monday", "понедельник", "dushanba"), ("tuesday", "вторник", "seshanba"), ("wednesday", "сред[уаы]", "chorshanba"), ("thursday", "четверг", "payshanba"), ("friday", "пятниц[уаы]", "juma"),
             ("saturday", "суббот[уаы]", "shanba"), ("sunday", "воскресенье", "yakshanba"))
_WEEKDAYS = tuple(_any(*(w + "\\w*" if w.isalpha() else w for w in ws)) for ws in _WEEKDAYS)

_WORK = _any("(?:the|my|our) (?:office|workplace)", "my desk", "(?:at|to|from|left|leave) work", "came in", "come in", "got in", "(?:в|на|из|с) (?:\\w+ )?(?:офис\\w*|работ[уеы]|кабинет\\w*|рабоче\\w+ мест\\w*)", "ish(?:xona|joy)\\w*", "ofis\\w*", "ish(?:ga|dan|da)")
_THEIR_ROOM = _any("(?:his|her) (?:office|room|desk|place)", "(?:в|у) (?:его|её|ее|него|неё|нее)(?: \\w+)? (?:кабинет\\w*|офис\\w*)", "у (?:него|неё|нее) в (?:кабинете|офисе)", "uning (?:xona|kabinet|ofis)\\w*")
_THERE = _any("there", "там", "оттуда", "туда", "(?:u|o'sha) yer(?:da|dan|ga)")
_HERE = _any("here", "здесь", "тут", "отсюда", "сюда", "(?:shu|bu) yer(?:da|dan|ga)")
_ITS_HEAD = _any("(?:the |its |their |this )?(?:directors?|head|owners?|founders?|manager)", "(?:её |ее |их |этого )?(?:директор\\w*|руководител\\w*|учредител\\w*|владел\\w*)", "(?:uning |ularning )?(?:rahbar\\w*|direktor\\w*|ta'sischi\\w*)")
_HIM = re.compile(r"(?<!\w)(?:him|her|he|she|them|его|её|ее|ним|ней|нею|ему|он|она|их|u|uni|unga|uning|bu kishi)(?!\w)", re.I)
_QUOTED = re.compile(r"[\"«“][^\"»”]*[\"»”]")
_CAME_BACK = re.compile(r"(?<!\w)(?:back|return\w*|вернул\w*|qayt\w*)(?!\w)", re.I)
_HE_SHE = re.compile(r"(?<!\w)(?:(?P<m>he|him|his|он|его|ему|ним|нём|нем|него|нему)|(?P<f>she|her|hers|она|её|ее|ей|ней|нею|неё|нее))(?!\w)", re.I)
_MEN = "man|guard|driver|foreman|brother|husband|colleague|director|manager|notary|officer|lawyer|accountant|assistant|secretary|receptionist|clerk|engineer|friend|guest|visitor|boss|partner|guy|gentleman|person|client|customer|supplier|courier|storekeeper|worker|inspector|auditor"
_SOMEONE = _any(f"(?:a|an|the|some|another|one|our|their|my|his|her) (?:\\w+ )?(?:{_MEN}|woman|sister|wife|lady|cleaner|cashier)", "someone(?: else)?", "somebody(?: else)?", "кто-то", "какой-то\\w*", "как(?:ая|ой)-то \\w+", "мужчин\\w*", "женщин\\w*", "охранник\\w*", "водител\\w*", "прораб\\w*",
                "(?:мой|моя|его|её|ее|наш|наша|один|одна) (?:брат|сестра|муж|жена|коллега|друг|подруга|начальник|помощник|помощница|директор|бухгалтер)\\w*", "kimdir", "bir (?:kishi|erkak|ayol)\\w*", "qorovul\\w*", "haydovchi\\w*")
# a question that goes on: 'And at four?', 'А ушли?'
_GOES_ON = re.compile(r"\s*(?:and|а|и|va|then|so)(?!\w)", re.I)
_HABIT = _any("usually", "normally", "as a rule", "every day", "(?<!как )обычно", "как правило", "каждый день", "odatda", "har kuni")
_WHEN_ASKED = re.compile(r"(?<!\w)(?:when|what time|когда|во сколько|в какое время|в котором часу|qachon|soat nechada)(?!\w)", re.I)
_KNOWS_NOTHING = re.compile(r"\s*(?:I (?:do not|don['’]t|cannot|can['’]t) (?:remember|recall|know|say)|no comment|не (?:помню|знаю|могу сказать)|сказать не могу|затрудняюсь|eslay olmayman|bilmayman)[\w\s,]{0,30}[.!]?\s*$", re.I)
_ELSEWHERE = _any("home", "town", "city", "country", "домой", "из дома", "из города", "города?", "uy(?:ga|dan)", "shahar\\w*")
_LEFT_HOME = _any("(?:left|leave|from|out of) (?:my |the )?(?:home|house|flat|apartment|town|city|country)", "из (?:дома|города|страны|квартиры)", "uydan", "shahardan")
_CAME_HOME = _any("(?:came|come|got|get|went|go|returned|back|arrived|was)(?: back)? home", "(?:to|in|into|at) (?:my |the )?(?:home|house|flat|apartment|town|city|country)", "домой", "дома", "в (?:город|городе|квартиру|квартире)", "uy(?:ga|da)", "shahar(?:ga|da)")
# 'I had a meeting with him at one, but it was cancelled'
_CALLED_OFF = _any("cancell?ed", "called off", "postponed", "put off", "rescheduled", "did(?: not|n't) (?:take place|happen|come|show up|turn up)", "never (?:came|happened|took place|showed up|turned up|arrived)", "nobody came", "fell through", "не состоял\\w*", "отменил\\w*", "отменена?", "перенесл\\w*", "перенесена?",
                    "не приш[её]л", "не пришла", "не пришли", "не приехал\\w*", "сорвал\\w*", "bekor (?:qilin\\w*|bo'l\\w*)", "qoldiril\\w*", "bo'lmadi", "kelmadi")
# the speaker's own word for what follows 'that': 'I confirm that', 'помню, что'
_OWN_WORD = _any("(?:I|we)(?: \\w+){0,2} (?:remember|recall|confirm|confirmed|state|stated|declare|know|knew|add|added|note|noted|repeat|admit|admitted|certify|sa(?:y|id)|told|explained|mentioned|stress|insist|saw|noticed|think|thought|believe|guess|suppose|sure|certain|positive)",
                 "it (?:is|was) (?:true|a fact|correct|clear|then|there|at|on|in|about|around)", "the (?:fact|truth) is", "помн\\w+", "подтвержда\\w+", "заявля\\w+", "зна(?:ю|л|ла|ем)", "добавл\\w+", "поясня\\w+", "повторя\\w+", "признаю", "утверждаю", "сообщаю", "(?:я|мы) (?:\\w+ )?(?:сказал|говорил|объяснил)[аи]?",
                 "видел[аи]?", "заметил[аи]?", "думаю", "полагаю", "считаю", "уверен\\w*", "могу (?:сказать|пояснить|подтвердить|добавить)", "правда", "верно", "дело в том", "так вышло", "получилось")
# 'earlier I said that ...': his words of another time, which he may be about to correct
_SAID_BEFORE = _any("(?:I|we)(?: \\w+){0,2} (?:said|stated|told|claimed|wrote|testified|declared|reported)", "(?:earlier|before|previously|last time|(?:my|the|his|her) (?:first|previous|earlier|last) (?:\\w+ )?(?:statement|interview|explanation|testimony|answer))", "раньше", "ранее", "прежде", "в прошлый раз", "(?:перв|прошл|прежн|предыдущ)\\w+ (?:показани|объяснени|заявлени|опрос|допрос|раз)\\w*",
                    "(?:я|мы) (?:\\w+ )?(?:говорил|сказал|заявил|заявлял|утверждал|писал)[аи]?", "avval", "oldin", "ilgari", "aytgandim", "aytgan edim", "degandim", "degan edim")
_FIRST_SAID = _any("(?<!as )(?:I|we)(?: \\w+){0,2} (?:said|stated|told|claimed|wrote|testified|declared)", "(?:at )?first(?: \\w+)? (?:said|stated|told|claimed|insisted|maintained)", "(?:initially|originally|previously|earlier)(?: \\w+)? (?:said|stated|told|claimed|insisted|maintained)", "(?:said|stated|told \\w+|claimed|insisted|maintained) (?:at first|initially|originally|previously|earlier)", "had (?:\\w+ )?(?:said|stated|told|claimed)",
                    "(?:сначала|первоначально|вначале|поначалу|раньше|ранее|прежде)(?: \\w+)? (?:сказал|утверждал|говорил|заявил|заявлял|пояснял|пояснил)[аи]?", "(?:avval|dastlab|ilgari|oldin)(?: \\w+)? (?:aytgan|degan|ayt\\w+)")
_CONFIRMS = _any("confirm(?:ed|s)?", "admit(?:s|ted)?", "agree[sd]?", "acknowledge[sd]?", "recall(?:s|ed)?", "remember(?:s|ed)?", "insist(?:s|ed)?", "state[sd]", "maintain(?:s|ed)?", "add(?:s|ed)", "testifie[sd]", "answered", "replied", "подтвердил\\w*", "подтвержда\\w+", "признал\\w*", "призна[её]т", "вспомнил\\w*", "настаива\\w+", "показал\\w*", "добавил\\w*", "ответил\\w*", "уточнил\\w*", "tasdiqla\\w+", "tan ol\\w+", "qo'shimcha qil\\w+", "javob ber\\w+")
_THAT = re.compile(r"(?<![\w-])(?:that(?! (?:day|same|morning|afternoon|evening|night|time|week|was|is|must|would|could)(?!\w))|что|чтобы|будто|якобы|как будто|whether|ли)(?!\w)", re.I)
# 'bo'lganini aytdi': an Uzbek clause that hangs on another verb
_UZ_TOLD_OF = re.compile(rf"(?<!\w){_W}+(?:gan|qan|kan)(?:lig)?(?:i|im|ing|imiz|lari)(?:ni|dan|ga)?(?!\w)", re.I)
_ONLY = _any("not (?:only|alone|far)", "не (?:только|один|одна|одни)", "nafaqat")
_PREPOSITION = re.compile(r"at|in|inside|on|to|from|with|by|of|for|near|until|till|since|after|before|в|во|на|к|ко|из|с|со|от|у|до|по|за|около|после|перед|вместе|через|возле|рядом|вдвоём|вдвоем|bilan|birga|va", re.I)
# another act: 'to sign the papers', 'подписать договор', 'after signing'
_NOT_INFINITIVE = "часть|область|площадь|печать|сеть|мать|память|ночь|дочь|помощь|девять|десять|пять|шесть|семь|восемь|двадцать|тридцать|опять|почти|пути|сети|части|области|прочь|весть|путь|дверь|треть|четверть|новости|гости|кости|лишь|очень|пусть|речь|печь|честь"
_INFINITIVE = re.compile(rf"(?<!\w)to\s+(?!(?:the|a|an|my|our|his|her|their|this|that|at|on|in|by|for|with|from|until|till|and|then|work|town|bed|school|lunch|dinner|about|around|approximately|be honest)(?!\w))[a-z]{{2,}}(?!\w)|(?<!\w)(?:before|after|while|when|without|for|by|about)\s+[a-z]+ing(?!\w)|(?<!\w)(?!(?:{_NOT_INFINITIVE})(?!\w))[а-яё]{{2,}}(?:ть|ти|чь)(?:ся|сь)?(?!\w)")
# 'had already left at three': it happened before three
_ALREADY = _any("already", "уже", "allaqachon", "bo'lgan edi\\w*")
# 'had the contract signed': somebody else signed it
_CAUSED = re.compile(r"(?<!\w)(?:had|have|has|having|get|got|gets|getting)\s+(?:the|a|an|it|them|this|these|those|that|my|our|his|her|their|its|all|both|some|two|three)(?!\w)(?:(?!(?<!\w)and(?!\w))[^,;])*$", re.I)
# words that may stand between 'was' and the place
_STAYING = set("""working sitting waiting standing staying busy having lunch dinner breakfast still already always alone both all whole entire day long time most part until late just physically present on duty shift usual
    весь целый всё все время один одна одни постоянно безвыходно занята занят занимался занималась присутствовал присутствовала дежурил дежурила работе смене обеда обеде вечера утра
    kun bo'yi butun doim hozir ishda yolg'iz navbatda""".split())
_COMPANION = re.compile(r"(?<!\w)(?:together )?(?:with|alongside)\s+(?:(?:the|a|an|my|our|his|her|their|two|three|some|other)\s+)*[a-z]+(?!\w)|(?<!\w)(?:вместе )?со?\s+(?:(?:каким-то|какой-то|своим|своей|моим|моей|нашим|нашей|двумя|тремя|другими)\s+)*[а-яё]{3,}(?:ом|ем|ой|ей|ами|ями)(?!\w)", re.I)
_TOGETHER = re.compile(r"(?<!\w)(?:with|вместе с|со?|bilan|birga)(?!\w)", re.I)
_BARE = re.compile(r"^\s*(?:(?:and|а|и|va)\s+)?(?:where|when|at what time|what time|where exactly|when exactly|где|когда|во сколько|в какое время|где именно|а где|qayerda|qachon|soat nechada)\s*\?*\s*$", re.I)
# a question that goes on about the occasion spoken of before: 'And when did you leave there?'
_BACK = _any("there", "then", "after that", "after this", "that (?:day|evening|morning|night|meeting|time)", "the same (?:day|evening)", "it (?:was|happened|took place) (?:at|around|about|in|on)", "это было", "там", "оттуда", "туда", "тогда", "после этого", "в тот (?:день|вечер|раз)", "(?:u|o'sha) yer(?:da|dan|ga)", "shundan keyin", "o'sha (?:kuni|payt\\w*)")

# ---------------------------------------------------------------------- words for what is denied
_TIE_WORD = r"connection|relation|ties?(?!\w)|links?(?!\w)|contact|связ|отношени|aloqa|munosabat"
_TIE = "(?:connections?|relations?|relationships?|ties?|links?|contacts?)"
_KINDRED = "(?:relative|cousin|sister|brother|wife|husband|niece|nephew|aunt|uncle|mother|father|daughter|son|friend|sister-in-law|brother-in-law)"
_DENIED = {
    "RELATED_TO": (
        _any(f"no (?:\\w+ ){{0,3}}{_TIE}(?: \\w+)?(?= (?:to|with|between))", f"(?:not|n't|never) (?:have|had) (?:any )?(?:\\w+ ){{0,2}}{_TIE}(?= (?:to|with|between))", "no relatives?(?: of)?", "(?:am|is|are|was|were) not (?:\\w+ ){0,3}(?:relatives?|related|family|friends?|acquainted)",
             "(?:isn't|aren't|wasn't|weren't) (?:\\w+ ){0,3}(?:relatives?|related|family|friends?|acquainted)", "unrelated to", f"den(?:y|ies|ied) (?:(?:any|ever|having|all) ){{0,2}}(?:(?:\\w+ )?{_TIE}(?= (?:to|with|between))|knowing|being (?:related|acquainted|friends)|having (?:met|known)|meeting)", "отрица\\w+ (?:(?:какое-либо|какую-либо|какие-либо|любое|любую|всякое|всякую|сво[её]) )?(?:знакомств\\w*|родств\\w*|связ\\w*|отношени\\w*)", "only share (?:the|a|our) (?:surname|last name|family name|name)",
             "(?:нет|никак\\w+) (?:\\w+ ){0,3}(?:родств\\w*|родственн\\w+ \\w+|связ\\w*|отношени\\w*|знакомств\\w*)", "не (?:\\w+ ){0,2}(?:родственни\\w*|родня|друзья|друг|подруга|приятел\\w*)", "однофамил\\w*", "не (?:состо\\w+|состоим) в родств\\w*", "(?:мы )?не знакомы", "не (?:был[аи]? )?знаком[аы]?(?= (?:с|со)(?!\\w))", "(?:с|со) (?:\\w+\\.? ){1,3}(?:\\w+ )?не (?:был[аи]? )?знаком[аы]?",
             "qarindosh\\w* (?:emas\\w*|yo'q)", "qarindosh\\w* (?:\\w+ ){0,3}(?:yo'q|emas\\w*)", "familiyadosh\\w*", "(?:aloqa\\w*|tanishlig\\w*|munosabat\\w*) (?:\\w+ ){0,2}yo'q"),
        # not knowing somebody: only if the person follows, or stands before it in Uzbek
        _any("(?:did|do|does|had)(?: not|n't)(?: \\w+)? (?:know|known|meet|met)", "never (?:met|knew|known|know|seen)", "не (?:знал[аи]?|знаю)", "никогда не (?:встречал\\w*|видел\\w*|знал\\w*)", "tani(?:mayman|masdim|mas edim|maganman|maymiz)")),
    "OWNS": (
        _any("neither I nor (?:\\w+ ){1,4}?(?:own|owns|owned|have|has|had|hold|holds|held) (?:any )?(?:\\w+ ){0,2}(?:shares?|stakes?|interests?|part)(?: in| of)?", "(?:have|has|had|holds?|held|owns?|owned) no (?:\\w+ ){0,2}(?:shares?|stakes?|interests?|part|ownership)(?: in| of)?", "no longer (?:own|hold|have) (?:\\w+ ){0,3}(?:shares?|stakes?|interests?|part)(?: in| of)?", "(?:do|did|does)(?: not|n't) (?:own|hold|have) (?:\\w+ ){0,3}(?:shares?|stakes?|interests?|part)(?: in| of)?", "(?:do|did|does)(?: not|n't) own",
             "never (?:owned|held|had) (?:\\w+ ){0,2}(?:shares?|stakes?|interests?|part)?", "(?:not|never|never been) (?:the |an? |its )?(?:\\w+ )?(?:owner|co-?owner|founder|shareholder|beneficiary)",
             "не (?:владе\\w+|явля\\w+ (?:\\w+ ){0,2}(?:учредител\\w*|владел\\w*|собственник\\w*|акционер\\w*))", "(?:никогда )?не был[аи]? (?:\\w+ )?(?:учредител\\w*|владел\\w*|собственник\\w*)", "(?:нет|не име(?:ю|ет|ем)|не имел\\w*) (?:\\w+ ){0,2}(?:дол\\w+|акци\\w+)", "(?:дол\\w+|акци\\w+) (?:\\w+ ){0,8}(?:нет|не име(?:ю|ет|ем)|не имел\\w*|не было)",
             "(?:ulush\\w*|aksiya\\w*) (?:\\w+ ){0,3}yo'q", "(?:ta'sischi\\w*|ega\\w*|egasi) (?:\\w+ )?(?:emas\\w*|bo'lmagan\\w*)"), None),
    "DIRECTOR_OF": (
        _any("(?:never been|not been|am not|was not|wasn't|was never|never was|have never been|is not) (?:the |an? |its |their )?(?:\\w+ )?(?:director|manager|head|ceo|chief executive)", "(?:did|do)(?: not|n't) (?:run|manage|head|direct)", "never (?:ran|managed|headed|directed)",
             "не (?:явля\\w+|был[аи]?) (?:\\w+ )?(?:директор\\w*|руководител\\w*)", "(?:никогда )?не (?:руководил\\w*|управлял\\w*|возглавлял\\w*)", "(?:direktor\\w*|rahbar\\w*) (?:\\w+ )?(?:emas\\w*|bo'lmagan\\w*)", "boshqarma\\w+"), None),
    "ISSUED_TO": (
        _any("(?:do|did|does|have|had|am|was)?(?: not|n't| never) (?:\\w+ ){0,2}(?:have|had|use|used|own|owned|carry|carried|using) (?:\\w+ ){0,3}(?:usb|flash|memory stick|memory card|thumb|pen)[ -]?(?:\\w+)?", "no (?:\\w+ )?(?:usb|flash drives?|memory sticks?)", "(?:was|were|been|am)(?: not|n't| never) (?:given|issued|handed) (?:\\w+ ){0,3}(?:usb|flash|memory stick)[ -]?(?:\\w+)?", "не (?:выдавал\\w*|получал\\w*) (?:\\w+ ){0,3}(?:фл[еэ]ш\\w*|usb\\w*)", "(?:фл[еэ]ш\\w*|usb\\w*) (?:\\w+ ){0,3}не (?:выдавал\\w*|получал\\w*)", "(?:flesh\\w*|usb\\w*) (?:\\w+ ){0,3}(?:berilmagan|olmagan\\w*)",
             "не (?:пользу\\w+|использ\\w+|имею|имел\\w*) (?:\\w+ ){0,3}(?:фл[еэ]ш\\w*|usb\\w*)", "(?:фл[еэ]ш\\w*|usb\\w*) (?:\\w+ ){0,4}(?:нет|не было|не пользу\\w+|не использ\\w+)", "(?:flesh\\w*|fleshka\\w*|usb\\w*) (?:\\w+ ){0,4}(?:yo'q|ishlatma\\w+|foydalanma\\w+)"), None),
}
# a denial with a limit: it once was so, it is so at times, it is about one day
_LIMITED = _any("any ?more", "any longer", "no longer", "now", "currently", "at (?:the moment|present|that time|the time)", "at (?:that|this) (?:point|moment)", "then", "until", "till", "since", "when", "while", "(?:in|from|before|after|by|since) (?:19|20)\\d\\d", "today", "with me", "on me", "yet",
                "больше", "уже", "сейчас", "теперь", "в настоящее время", "на (?:тот|этот|данный) момент", "в то время", "тогда", "пока", "до", "с тех пор", "с собой", "(?:19|20)\\d\\d (?:год\\w*|г)", "endi", "hozir\\w*", "o'sha (?:payt|vaqt)\\w*", "(?:19|20)\\d\\d[- ]yil\\w*")
# what may follow the one who is denied: nothing, or words that do not limit it
_NO_MORE = re.compile(r"\s*(?:$|[.,;:!?–—-]|(?:personally|at all|either|neither|whatsoever|whatever|in person|in my life|or|nor|and|myself|(?:other than|except|apart from|besides|beyond|outside(?: of)?) (?:at |for |from |through )?(?:the |our |my )?(?:work|business|office|professional|official)"
                      r"|лично|вообще|совсем|никогда|и|или|ни|а|но|я|мы|(?:кроме|помимо|вне) (?:как по )?(?:работ|рабоч|делов|служебн)\w*|umuman|shaxsan|va|yoki|ham|emas\w*|yo['’ʻʼ‘]q\w*)(?!\w)|before\s*(?:$|[.,;])|(?:раньше|ранее|прежде|oldin)\s*(?:$|[.,;]))", re.I)
_MY_PEOPLE = _any(f"(?:my|our|his|her|мой|моя|мои|моего|моей|моих|наш|наша|наши|его|её|ее|mening|bizning|uning) (?:\\w+ )?(?:{_KINDRED}|{_MEN}|parents?|family|colleagues?|жен[аыу]|муж\\w*|брат\\w*|сестр\\w*|мать|матери|отец|отца|сын\\w*|доч\\w*|родител\\w*|коллег\\w*|друг|друга|друзья|подруг\\w*|начальник\\w*|директор\\w*|семь[яи])",
                  "(?:xotin|er|aka|uka|opa|singl|o'gl|qiz|ota|ona|do'st|hamkasb|jiyan)i?m(?:ning|da|ga|ni|dan)?")
# 'I do not know Nazarov's brother': not about Nazarov
_KIN_OF = re.compile(r"(?<!\w)(?:brother|sister|wife|husband|cousin|son|daughter|mother|father|parents|family|colleagues?|deputy|assistant|driver|company|firm|phone|number|address|name|брат\w*|сестр\w*|жен[аыуойе]+|муж\w*|сын\w*|доч\w*|мать|матер\w*|отц\w*|отец|родител\w*|коллег\w*|заместител\w*|помощни\w*|водител\w*|номер\w*|адрес\w*)(?: of| to)?\s+(?:(?:Mr|Ms|Mrs|Dr)\.?\s+)?$", re.I)
# what may stand between what is denied and the company it is about: 'shares in', 'director of', 'у меня'
_OF_COMPANY = re.compile(r"(?:\s|(?<!\w)(?:in|of|at|with|to|from|for|any|the|this|that|its|a|an|company|firm|business|organi[sz]ation|supplier|called|named|shares?|stakes?|interests?|part|kind|sort|whatsoever|at all|personally|ever|never|either|or|nor|and|i|we|me|have|had|been|am|was|not|no"
                         r"|в|во|с|со|к|из|у|меня|мне|нас|я|мы|ооо|оао|зао|ао|чп|ип|тоо|осоо|компани\w+|фирм\w+|организаци\w+|обществ\w+|уставн\w+|капитал\w*|никаких|никакой|никакого|никогда|лично|вообще|моих|моей|и|или|ни|нет|этой|этом|данной|какой-либо|каких-либо"
                         r"|mchj|aj|ooo|llc|ltd|inc|jsc|men|menda|mening|menga|biz|bizda|hech|qanday|umuman|shaxsan|kompaniya\w*|firma\w*|korxona\w*|jamiyat\w*|da|ning|va|yoki|ham|bilan|qachon)(?!\w)|[\"«»“”„().,'’-])*", re.I)
# what a question asks about; the answer is a bare 'No'
_ASKED = {
    "RELATED_TO": _any("(?:are|is|were|was) (?:you|he|she|they|\\w+)(?: and \\w+)* (?:\\w+ ){0,2}(?:related|relatives?|friends?|family)", f"(?:any|a|personal) (?:\\w+ ){{0,2}}{_TIE}", "(?:вы|он|она) (?:\\w+ ){0,2}(?:родственник\\w*|в родстве|знаком\\w*)", "состоите (?:\\w+ )?в родств\\w*", "кто (?:он|она) вам",
                       "qarindosh\\w*", "who is (?:he|she) to you", "u (?:sizga )?kim"),
    "OWNS": _any("(?:do|did) you (?:own|hold|have) (?:\\w+ ){0,3}(?:shares?|stakes?|interests?|part)", "are you (?:\\w+ ){0,2}(?:owner|co-?owner|founder|shareholder)", "do you own", "(?:владеете|являетесь (?:\\w+ )?(?:учредител\\w*|владел\\w*))", "(?:есть|имеете) (?:\\w+ ){0,3}дол\\w+", "ulush\\w*", "ta'sischi\\w*"),
    "DIRECTOR_OF": _any("(?:are|were) you (?:ever )?(?:\\w+ ){0,2}(?:director|manager|head)", "have you (?:ever )?been (?:\\w+ ){0,2}(?:director|manager|head)", "did you (?:run|manage)", "вы (?:\\w+ ){0,3}(?:директор\\w*|руководител\\w*|руководил\\w*)", "direktor\\w*(?:misiz)?", "rahbar\\w*"),
    "ISSUED_TO": _any("(?:own|use|have|carry) (?:or \\w+ )?(?:\\w+ ){0,3}(?:usb|flash|memory stick)", "(?:фл[еэ]ш\\w*|usb)", "flesh\\w*"),
}
_KNOWS = re.compile(r"(?<!\w)(?:(?:do|did) you (?:\w+ )?know|(?:have|had) you (?:ever )?(?:met|known)|(?:вы )?знаете|(?:вы )?знакомы с|taniysizmi)\s+(?:Mr\.?|Ms\.?|Mrs\.?|г-на|г-жу)?\s*$", re.I)
# the same in the order of Russian and Uzbek: 'Qodirovani taniysizmi?'
_KNOWS_HIM = re.compile(r"\s*(?:(?:вы|лично|siz|shaxsan)\s+)*(?:знаете|знали|встречали|taniysizmi|tanirmidingiz|taniganmisiz|bilasizmi)\s*\??\s*$", re.I)
# 'No, I sold them': once it was so
_GAVE_UP = _any("sold", "gave (?:it|them|up|away)", "transferred", "used to", "any ?more", "no longer", "not now", "not any ?more", "продал\\w*", "передал\\w*", "больше", "раньше", "уже", "sotdim", "sotganman", "sotib yubor\\w+", "endi")
_TIE_SAID = _any(f"(?:is|was|are) (?:a |an |my |our |the )?(?:\\w+ ){{0,2}}(?:{_KINDRED}|relatives|friends)(?: of (?:mine|my (?:wife|husband|mother|father|family)))?", "(?:моя|мой|моей жены|жены|мужа) (?:\\w+ )?(?:родственни\\w*|сестра|брат|жена|муж|двоюродн\\w+ \\w+|племянни\\w*|друг|подруга)",
                 "(?:xotinim|akam|ukam|opam|singlim|qarindoshim|do'stim|jiyanim|erim)\\w*")

# whose tie it is: the speaker's own ('my cousin', 'a relative of my wife', 'we are friends') or somebody else's ('the sister of his wife')
_MINE = _any("my|mine|our|ours|me|us|we|I", "мо[йяиеё]\\w{0,2}", "наш\\w{0,3}", "мне|нам|меня|нас|мы|я", "men\\w{0,4}|biz\\w{0,4}", "(?:xotinim|akam|ukam|opam|singlim|qarindoshim|do'stim|jiyanim|erim|onam|otam)\\w*")
_KIN = _any(f"{_KINDRED}s?", "wives", "spouses?|married|engaged to|relatives?|related to|family of|(?:mother|father|daughter|son)-in-law|stepson|stepdaughter|partners? of|godfather|godmother",
            "родн(?:ая|ой|ые|ню)|родственни\\w*|в родстве|жен(?:а|ы|у|е|ой|ат|аты)|муж(?:а|у|ем|е)?|супруг\\w*|сестр\\w*|сест[её]р|брат(?:а|у|ом|е|ья|ьев)?|мать|матери|матерью|отец|отца|отцом|дочь|дочери|дочерью|сын(?:а|у|ом|овья)?|т[её]т[яиуе]|дяд[яиюе]|племянни\\w*|двоюродн\\w*|тесть\\w*|т[её]щ\\w*|зят\\w*|невестк\\w*|свекр\\w*|золовк\\w*|свояч\\w*|шурин\\w*|кум\\w{0,2}|друг(?:а|ом|у)?|друзья|подруг\\w*",
            "(?:qarindosh|qayn(?:singil|singl|og'a|ota|ona|opa|uka|aka)|kelin|kuyov|jiyan|amaki|tog'a|xola|do'st)\\w*", "(?:xotin|er|aka|uka|opa|singl|singil|o'g'l|o'g'il|qiz|ota|ona)(?:i|si|im|m)(?:ning|ni|ga|dan)?")
_SHARE = _any("owns|owned|owners?|co-?owners?|shareholders?|founders?|founded|beneficiar\\w+|(?:I|you|we|they|who|really|actually|jointly) own", "(?:shares?|stakes?|interests?|part) (?:in|of) (?:the |this |that |his |her |their )?(?:company|firm|business|supplier|\\w+ (?:llc|ltd|inc|jsc))",
              "владе\\w+|совладел\\w*|учредител\\w*|учредил\\w*|акционер\\w*|собственник\\w*|дол(?:я|ю|ей|и) (?:в|имеет|принадлежит|есть|у)|имеет (?:\\w+ )?долю|долю (?:\\w+ ){0,2}имеет|принадлеж\\w+", "(?:ta'sischi|ulush|hissador)\\w*|egasi\\w*|egali[kg]\\w*")
_HEADS = _any("director|head of|ceo|chief executive|runs|ran", "директор\\w*|руководит\\w*|возглавля\\w*|управля\\w*", "direktor\\w*|rahbar\\w*|boshqar\\w*")
# the posts a person may name as their own, and how they say that it is theirs
_POSTS_EN = "(?:chair(?:man|woman|person)?|president|director|manager|head|officer|accountant|book-?keeper|engineer|secretary|driver|guard|watchman|store-?keeper|cashier|foreman|clerk|lawyer|technician|operator|employee|worker)"
_POSTS_RU = "(?:председател|президент|директор|менеджер|начальник|заведующ|руководител|бухгалтер|инженер|секретар|водител|охранник|сторож|кладовщик|кассир|бригадир|прораб|юрист|оператор|сотрудни|работни|мастер)\\w*"
_POSTS_UZ = "(?:rais|direktor|menejer|boshli[qg]|mudir|rahbar|hisobchi|muhandis|kotib|haydovchi|qorovul|omborchi|kassir|brigadir|yurist|operator|xodim|ishchi|usta)\\w*"
_POST_HELD = _any(_POSTS_EN, _POSTS_RU, _POSTS_UZ, "co-?(?:founder|owner)|founder|owner|shareholder", "(?:со)?учредител\\w*|(?:со)?владел\\w*|акционер\\w*", "ta'sischi\\w*|hammuassis\\w*|ulushdor\\w*")
_MY_POST = _any(f"I(?:'m| am| was| have been) (?:employed|(?:(?!(?:with|near|by|at|in|behind|beside|next|from|not|never|sure|told|seen|met) )[\\w-]+ ){{0,4}}?{_POSTS_EN})", "I(?:'ve| have)? (?:work|worked|been working)(?: as| at| for| in)",
                "(?:работаю|являюсь|служу|моя должность)", "я (?:работал|работала|занимаю должность)", f"я (?:(?!(?:с|со|у|к|от|не|видел|видела|встретил|встретила|знаю) )[\\w-]+ ){{0,2}}?{_POSTS_RU}",
                f"(?:I|я|men), [^,]{{3,50}}, (?:[\\w-]+ ){{0,3}}?(?:{_POSTS_EN}|{_POSTS_RU}|{_POSTS_UZ})",
                "(?:ishlayman|ishlaganman|ishlab kelaman|ishlab kelyapman|xizmat qilaman)", "(?:rais|direktor|menejer|boshlig|mudir|rahbar|hisobchi|muhandis|kotib|haydovchi|qorovul|omborchi|kassir|brigadir|yurist|operator|xodim|ishchi|usta)\\w*man")
_WHETHER = re.compile(r"\s*(?:(?:if|whether)(?!\w)|[\w-]+ ли(?!\w))", re.I)                # 'I do not know if she is his sister'
_A_NAME = re.compile(r"(?<=[a-zа-яёўқғҳ,;:–—-] )[A-ZА-ЯЁЎҚҒҲ][\w'’ʻʼ‘-]{2,}")                  # a capital inside a sentence
_BESIDE = _any("with|to|by|from|for|с|со|к|ко|от|для|за|у|bilan|uchun")          # 'he came with his wife' tells no tie
_SOMEBODY = _any("(?:he|she|they)(?:'s|'re| is| was| are| were| has| have| had)", "он|она|они|у н(?:его|е[её]|их)", "u|ular")


def _but(text: str, a: int, b: int) -> list[tuple[int, int]]:
    """'Not my sister, but a cousin of my husband': what is denied and what is said instead are two things."""
    cut = re.search(r",\s*(?=(?:а|но|but|lekin|ammo|balki)\s)", text[a:b], re.I)
    return [(a, a + cut.start()), (a + cut.end(), b)] if cut else [(a, b)]


# ---------------------------------------------------------------------- one event being put together
@dataclass
class Draft:
    kind: str
    people: dict[str, str] = field(default_factory=dict)                # id -> role
    day: date | None = None
    dated: bool = False                                                 # the day stands in the event's own sentence, not only before it
    clock: Clock | None = None
    then: tuple[Clock | None, tuple[int, int] | None, str | None, str] | None = None      # the time a question asks about: 'Where were you at 14:00?'
    stretch: tuple[int, int] | None = None                              # 'from 14 to 18': the speaker was there all the time
    part: str | None = None                                             # 'am', 'pm', 'evening' without an hour
    place: str | None = None
    contract: str | None = None
    devices: list[str] = field(default_factory=list)
    flight: str | None = None
    lands: tuple[date, Clock, str] | None = None
    unsure: bool = False
    said: str = ""                                                      # the text that may name the time zone
    line: int = 0                                                       # the line the quote is taken from
    lines: set[int] = field(default_factory=set)
    notes: list[tuple[str, str]] = field(default_factory=list)          # (words of the document, what they were read as)
    whose: str | None = None                                            # 'in her office': the place is still open; '?': some other place
    back: bool = False                                                  # 'came back': not the arrival told before
    fronted: bool = False                                               # the hour stands before the verb: 'At three he was ...'
    hours: set[tuple[int, int]] = field(default_factory=set)            # the hours of the text it took: (answer, position)
    taken: bool = False                                                 # it became a fact
    dropped: bool = False                                               # the speaker took it back, or it did not take place
    open: bool = False                                                  # told without saying who: 'It was signed at ten.'

    def agrees(self, other: "Draft") -> bool:
        if self.dropped or other.dropped:
            return False
        if self.kind != other.kind or self.back != other.back or any(a and b and a != b for a, b in ((self.day, other.day), (self.place, other.place), (self.contract, other.contract), (self.flight, other.flight))):
            return False
        if self.clock and other.clock and not set(self.clock.options) & set(other.clock.options):
            return False
        if not self.people or not other.people:
            return True
        if self.kind in ("SIGNATURE", "MEETING"):
            return bool(set(self.people) & set(other.people)) or self.open and not (other.clock or other.dated)        # 'Nazarov signed it at ten, I signed at four': two acts
        return set(self.people) == set(other.people)

    def drop(self) -> None:
        """Not to be written down: the speaker takes it back. Its hour stays on the list for a person."""
        self.people, self.hours, self.dropped = {}, set(), True

    def take(self, other: "Draft") -> None:
        for k, role in other.people.items():
            self.people.setdefault(k, role)
        self.stretch = self.stretch or other.stretch
        if other.clock and (self.clock is None or len(other.clock.options) < len(self.clock.options)):
            self.clock, self.line, self.said = other.clock, other.line, other.said
        elif self.day is None and other.day and not self.clock:
            self.line, self.said = other.line, other.said
        self.day, self.dated = self.day or other.day, self.dated or other.dated
        self.part, self.place, self.contract = self.part or other.part, self.place or other.place, self.contract or other.contract
        self.flight, self.lands, self.whose = self.flight or other.flight, self.lands or other.lands, self.whose or other.whose
        self.unsure = self.unsure or other.unsure
        self.devices += [d for d in other.devices if d not in self.devices]
        self.notes += other.notes
        self.lines |= other.lines
        self.hours |= other.hours


@dataclass
class Case:
    """What the whole case says, as far as a statement needs it."""
    entities: list[dict]
    relations: list[dict] = field(default_factory=list)
    workplace: dict[str, str] = field(default_factory=dict)             # person -> the one place their entrance card is recorded at


@dataclass
class Statements:
    events: list[dict]
    entities: list[dict]                                                # people the case did not know
    unread: list[int]                                                   # lines with a time or a denial that gave no fact
    read_as: list[tuple[str, str]]


class StatementReader:
    def __init__(self, f: Reading, head: Head, speaker: str | None, case: Case):
        self.f, self.head, self.speaker, self.case = f, head, speaker, case
        labels = {k: speaker for k, v in head.labels.items() if v == "speaker" and k.isupper() and speaker}
        self.names = CaseNames(f.text, case.entities, f.locations, case.relations, labels=labels)
        self.shown = {e["id"]: e["name"] for e in case.entities}
        if speaker is None and head.title and len(who := {p.id for p in self.names.people_in(head.title) if p.id}) == 1:
            self.speaker = speaker = next(iter(who))
            if m := re.search(r"\(([A-ZА-ЯЁ]{2,3})\)", head.title):
                self.names.labels[m.group(1)] = speaker
        self.employers = {r["to"] for r in case.relations if r["type"] == "EMPLOYED_BY" and r["from"] == speaker}
        self.here = self._place_of_the_talk()
        self.new: dict[str, dict] = {}
        self.events: list[dict] = []
        self.unread: list[int] = []
        self.read_as: list[tuple[str, str]] = []
        self.last_day: date | None = None                               # the day and the place the conversation is about
        self.last_place: str | None = None
        self.drafts: list[Draft] = []

    def _place_of_the_talk(self) -> str | None:
        """What 'here' means: the one place of the list that the head names, but not as the speaker's post."""
        lines = [ln for ln in self.f.lines[:max(self.head.body - 1, 1)] if not ((m := _FIELD.match(ln)) and (_SPEAKS.search(m.group(1)) or _ASKS.search(m.group(1))))]
        found = {p.id for ln in lines for p in self.names.places_in(ln)}
        return next(iter(found)) if len(found) == 1 else None

    # --- who ---
    def people_in(self, text: str) -> list:
        return self.names.people_in(text)

    def _named(self, *texts: str) -> list[str]:
        """Other people named in the texts, in order."""
        return list(dict.fromkeys(p.id for t in texts for p in self.people_in(t) if p.id and p.id != self.speaker))

    def _stranger(self, text: str, pos: int) -> str | None:
        """A full name at `pos` that the case does not know: a new person. Only where the alphabet has no case endings."""
        m = re.match(r"(?:(?:Mr|Ms|Mrs|Dr)\.?\s+)?((?:[A-Z]\.\s?){1,2}[A-Z][\w'’ʻʼ‘-]{2,}|[A-Z][\w'’ʻʼ‘-]{2,}(?:\s+[A-Z][\w'’ʻʼ‘-]{2,}){1,2})", text[pos:])
        if not m or not surely_person(m.group(1)) or set(norm_name(m.group(1)).split()) & _ORG_WORDS or any(p.start < pos + m.end() and pos < p.end for p in self.people_in(text) + self.names.companies_in(text) + self.names.places_in(text)):
            return None
        name = title_case(m.group(1))
        eid = "person:" + "_".join(norm_name(name).split())
        self.new.setdefault(eid, {"id": eid, "type": "Person", "name": name, "aliases": [], "props": {}})
        return eid

    def _with(self, text: str, verb_end: int, obj: bool) -> list[str]:
        """Who is named as taking part: 'with Mr Aliev and T. Saidov', 'met Saidov', 'Karimov bilan'."""
        out, last = [], None
        for p in self.people_in(text):
            before, after = text[:p.start], text[p.end:]
            joined = last is not None and _AND.search(text[last:p.start]) and len(text[last:p.start].split()) <= 1
            owns = re.match(r"['’]s?(?!\w)", after) is not None
            if p.start > verb_end and not joined and re.search(r"(?<!\w)(?:who|whom|whose|which|that|котор\w+|чь[яеёи])(?!\w)", text[verb_end:p.start], re.I) or p.start > verb_end and not joined and _SOMEONE.search(text[verb_end:p.start]) and not re.search(r",\s*$", before):
                continue                                                # 'I met the man who works with Nazarov'
            direct = obj and p.start >= verb_end and re.fullmatch(r"\s*(?:(?:ли\s+)?вы\s+)?(?:(?:up )?with\s+|by chance\s+|only\s+)?(?:(?:Mr|Mrs|Ms|Dr)\.?\s+|(?:the|their|our|my) [\w\s]{1,30}?,?\s*)?", text[verb_end:p.start], re.I) is not None
            if not owns and p.id and (_WITH.search(before) or joined or direct or re.match(r"\s*(?:bilan|va men|ikkalamiz|ikkimiz)(?!\w)", after, re.I)):
                out.append(p.id)
                last = p.end
                self._note(p)
        for m in re.finditer(r"(?<!\w)(?:with|met|saw)\s+(?:(?:my|our|a|the)\s+(?:\w+\s+){1,2})?(?=[A-Z])", text):
            if eid := self._stranger(text, m.end()):
                out.append(eid)
        return [x for x in dict.fromkeys(out) if x != self.speaker]

    def _by(self, text: str, b: int) -> list[str]:
        """Who signed, in 'was signed by Nazarov and me', 'подписан Назаровым', 'Nazarov tomonidan imzolandi'."""
        out, last = [], None
        for p in self.people_in(text):
            before, after = text[:p.start], text[p.end:]
            joined = last is not None and _AND.search(text[last:p.start]) and len(text[last:p.start].split()) <= 1
            made_by = re.search(r"(?<!\w)by\s+(?:(?:Mr|Mrs|Ms|Dr)\.?\s+)?$", before, re.I) or re.match(r"\s*tomonidan(?!\w)", after, re.I) \
                or p.start >= b and re.search(r"[а-яё](?:ым|им|ой|ою|ом|ем|ей)$", p.text, re.I) and not self._dictionary_form(p) and not _OF.search(before) and not self._unknown(text[b:p.start], p.start - b, start=True)
            if p.id and not re.match(r"['’]s?(?!\w)", after) and (made_by or joined):
                out.append(p.id)
                last = p.end
                self._note(p)
        if re.search(r"(?<!\w)(?:by|and) me(?!\w)|(?<!\w)(?:мной|мною)(?!\w)|(?<!\w)(?:mening |men )tomonim(?:dan)?(?!\w)", text, re.I) and self.speaker:
            out.append(self.speaker)
        return list(dict.fromkeys(out))

    def _whose_meeting(self, text: str, a: int, beside: list[str]) -> list[str]:
        """Who had the meeting, if its verb has no subject: 'у меня была встреча с Назаровым', 'our meeting was at ten'."""
        had = [p for p in self.people_in(text[:a]) if re.search(r"(?<!\w)у\s+$", text[:p.start], re.I)]
        if had:
            return [p.id for p in had if p.id]
        if re.search(r"(?<!\w)(?:у меня|у нас|наша|моя|my|our|bizning|mening)(?!\w)|(?:uchrashuv|yig.?ilish)im(?:iz)?", text, re.I) or beside and not [p for p in self.people_in(text) if p.id not in beside]:
            return [self.speaker] if self.speaker else []
        return []

    def _note(self, p) -> None:
        if not p.sure and p.id and norm_name(p.text) not in (norm_name(self.shown.get(p.id, "")),) and p.text not in self.names.labels:
            x = (p.text, self.shown.get(p.id, p.id))
            if x not in self.read_as:
                self.read_as.append(x)

    def subject(self, text: str, a: int, b: int, unit: "_UnitState", kind: str, asked: bool = False) -> tuple[list[str] | None, bool]:
        """(who does what the verb at a..b says, more people included in 'we'). None: someone or something this reader
        cannot name: 'the driver left', 'the documents came', 'the site was closed'."""
        verb = re.sub(A, "'", text[a:b].lower())
        if re.search(r"(?<!\w)there\s+(?:\w+\s+)?$", text[:a], re.I) and re.match(r"(?:was|were|is|are|had|has|have)(?!\w)", verb):
            return None, False                                          # 'there was a meeting at the office': not who was there
        moves = kind in ("SIGHTING", "ARRIVAL", "DEPARTURE", "SAW", "MEETING")
        latin, russian = bool(re.match(r"[a-z]", verb)), bool(re.search(r"[а-яё]", verb))
        uzbek = latin and self.names.forms.uzbek
        if m := re.search(r"(?:d(im|ik|ingiz\w*)|(?:gan)?(man|miz)|gand(im|ik)|ed(im|ik|ingiz\w*))$", verb) if latin else None:    # the Uzbek ending says who
            ending = next(g for g in m.groups() if g)
            if ending in ("im", "man"):
                return [self.speaker], False
            if ending in ("ik", "miz"):
                return [self.speaker], True
            return ([self.speaker], False) if asked else (None, False)
        if asked and (re.match(r"(?:was|were|is|are|had|has|have)(?!\w)", verb) or russian):       # 'Was Nazarov at the site?', 'Был ли Назаров ...?'
            rest = text[b:]
            rest = rest[len(rest) - len(re.sub(r"^\s*(?:ли\s+)?", "", rest)):]
            at = len(text) - len(rest)
            if (m := _PRONOUN.match(rest)) and m.lastgroup != "no":             # 'nobody', 'they' and 'who' are no one this reader can name
                one = unit.him(text[:a], m.group(0)) if m.lastgroup == "he" else self.speaker if m.lastgroup in ("i", "we", "you") else None
                return ([one], m.lastgroup == "we") if one else (None, False)
            if near := [p for p in self.people_in(text) if p.start == at or re.fullmatch(r"(?:Mr|Ms|Mrs|Dr)\.?\s+|г-н\s+|г-жа\s+", text[at:p.start])]:
                p = near[0]
                if p.id and not self._belongs_to(text, p) and (not russian or self._dictionary_form(p)):
                    self._note(p)
                    return [p.id], False
                return None, False
            if not russian and re.match(r"(?:was|were|is|are)(?!\w)", verb) and not re.search(rf"{_W}", text[:a].replace("Where", "").replace("where", "").replace("When", "").replace("when", "")) or russian and re.match(r"\s+ли(?!\w)", text[b:]):
                return None, False                                      # 'Was the driver at the site?', 'Where was the contract?'
        found = [(m.start(), m.end(), m.lastgroup, None) for m in _PRONOUN.finditer(text[:a])]
        found += [(p.start, p.end, "name", p) for p in self.people_in(text[:a]) if not re.match(r"['’]s?(?!\w)|\s*(?:ning)(?!\w)", text[p.end:]) and not p.text.lower().endswith("ning")]
        after = [(m.start() + b, m.end() + b, m.lastgroup, None) for m in _PRONOUN.finditer(text[b:b + 24]) if len(text[b:b + m.start()].split()) <= 1 and m.lastgroup in ("i", "we", "he") and re.search(r"[а-яё]", m.group(0), re.I)]
        if russian:
            near, end = self.people_in(text[b:b + 60]), 0
            if near and not found and not text[b:b + near[0].start].strip() and not (near[0].id and self._dictionary_form(near[0])) and re.match(rf"\s+(?!{_PREPOSITION.pattern})[а-яё]{{3,}}", text[b + near[0].end:]) and self._unknown(text[b + near[0].end:], 14, start=True):
                return None, False                                      # 'была Назарова жена'
            for p in near:
                if p.id and self._dictionary_form(p) and re.fullmatch(r"\s*" if not end else r"\s*(?:,|и|,\s*и)\s+", text[b + end:b + p.start]):
                    after.append((p.start + b, p.end + b, "name", p))
                    end = p.end
                else:
                    break
            if end and (m := re.match(r"\s*и\s+(я)(?!\w)", text[b + end:])):                                    # 'подписали Назаров и я'
                after.append((b + end + m.start(1), b + end + m.end(1), "i", None))
            elif not end and (m := re.match(r"\s+я\s+и\s+", text[b:])):                                       # 'подписали я и Назаров'
                after += [(p.start + b, p.end + b, "name", p) for p in near[:1] if p.start == m.end() and p.id and self._dictionary_form(p)]
        found = sorted(x for x in found if not (x[2] == "no" and not re.fullmatch(r"\s*(?:\w+\s+){0,2}", text[x[1]:a])) and not (x[2] == "name" and _OF.search(text[:x[0]])) and not (x[2] == "name" and russian and not self._dictionary_form(x[3])))
        x = after[0] if after and not found else found[-1] if found else after[0] if after else None
        if x is None:
            if self._unknown(text, a, things=not moves and not (latin and not uzbek)):
                return None, False
            if russian and moves and (self._noun_after(text, b) or re.search(r"ли(?:сь)?$", verb) and not unit.doers and not asked):
                return None, False                                      # 'приехал водитель', 'пришли документы'
            if uzbek and unit.doer is None:
                return None, False                                      # a third person's verb with nobody named
            return unit.doer if unit.doer is not None else [self.speaker], unit.doers
        s, e, who, p = x
        if self._unknown(text[e:], a - e, start=True) and (who == "name" or s < a):
            return None, False                                          # 'I know the driver left at six'
        joined = [y for y in found if y is not x and _AND.search(text[y[1]:s])] if x in found else [y for y in after if y is not x and y[2] in ("name", "i")]
        if who == "i":
            return [self.speaker] + [y[3].id for y in joined if y[3] and y[3].id], False
        if who == "we":
            return [self.speaker], True
        if who == "you":
            return ([self.speaker] + [y[3].id for y in joined if y[3] and y[3].id], False) if asked else (None, False)
        if who == "he":
            one = unit.him(unit.before_part + text[:s], text[s:e])
            return ([one], False) if one else (None, False)
        if who == "who":                                                # 'with Mr Aliev, who signed for the buyer'
            near = [q for q in self.people_in(unit.before_part + text[:s]) if not (unit.before_part + text[:s])[q.end:].strip(" ,")]
            return ([near[-1].id], False) if near and near[-1].id else (None, False)
        if who == "name" and p.id:
            self._note(p)
            return [p.id] + [self.speaker if y[2] == "i" else y[3].id for y in joined if y[2] == "i" or y[3] and y[3].id], any(y[2] == "we" for y in joined)
        return None, False

    def _dictionary_form(self, p) -> bool:
        """Is a Russian name written as the subject of a sentence: 'пришёл Кравцов', not 'видел Кравцова'?"""
        mine = {norm_name(w) for ws in self.names.people.get(p.id, ()) for w in ws}
        return all(norm_name(w) in mine or _initial(w) for w in words(p.text))

    def _noun_after(self, text: str, b: int) -> bool:
        """Does a word this reader does not know follow a Russian verb at once: 'приехал водитель', 'была закрыта'?"""
        m = re.match(rf"\s+({_W}+)", text[b:])
        if not m or m.group(1).lower() in _FILL or _PREPOSITION.fullmatch(m.group(1)) or _ELSEWHERE.fullmatch(m.group(1)):
            return False
        at = b + m.start(1)
        return not any(s <= at < e for s, e in self._spans(text))

    def _spans(self, text: str, things: bool = True) -> list[tuple[int, int]]:
        """Where the words stand that this reader understands: times, days, people, companies, places with 'at' or 'to'."""
        spans = [(c.start, c.end) for c in clocks(text)] + [(d.start, d.end) for d in days(text, self.head.said_on, self.last_day)]
        spans += [(x.start, x.end) for x in self.people_in(text) + self.names.companies_in(text)] + [(x.start, x.end) for x in self.names.places_in(text) if self.names.way_of(text, x)]
        return spans + [m.span() for pat in ((_THING, _CONTRACT) if things else ()) + (_UNSURE, _WORK, _FLIGHT, _SECRET, _SHIFT, *_WEEKDAYS) for m in pat.finditer(text)]

    def _unknown(self, text: str, a: int, start: bool = False, things: bool = True) -> bool:
        """Does something stand before the verb that this reader does not understand, such as 'the driver'?"""
        spans = self._spans(text, things)
        left = "".join(" " if any(s <= i < e for s, e in spans) else ch for i, ch in enumerate(text[:a]))
        left = _THAT.sub(lambda m: " " * len(m.group(0)), left) if not start else left
        return bool([w for w in re.findall(rf"{_W}+(?:{A}{_W}+)?", left) if re.sub(A, "'", w.lower()) not in _FILL and not _PRONOUN.fullmatch(w)])

    # --- when ---
    def day_of(self, text: str, sentence: str, unit: "_UnitState") -> tuple[date | None, bool]:
        """(the day a clause is about, True if its sentence names it). A day named further on in the sentence belongs to
        what is told there: 'I checked in at one and flew back the next morning'."""
        said, at = self.head.said_on, sentence.find(text)
        if at >= 0:
            sentence = sentence[:at + len(text)]
        if open_day(text) or open_day(sentence):
            return None, False                                          # 'by 20 October', 'on 20 or 21 October'
        for t in (text, sentence):
            if _STRETCH.search(t) and not stretch(t):
                return None, False
            found = {d.day for d in days(t, said, unit.day or self.last_day)}
            if len(found) == 1:
                return next(iter(found)), bool(days(t, said, None))
            if len(found) > 1:
                return None, False
        if _SHIFT.search(sentence):
            return None, False
        named = [i for i, pat in enumerate(_WEEKDAYS) if pat.search(sentence)]
        if named and (unit.day is None or named != [unit.day.weekday()]):
            return None, False
        return unit.day, False

    def clock_of(self, text: str, kind: str, place: str | None = None) -> Clock | None:
        found = clocks(text)
        if len(found) != 1:
            return None
        at_work = place is not None and place in self.case.workplace.values() or bool(_WORK.search(text))
        return working_hour(found[0], kind, at_work) if kind != "FLIGHT" else found[0]

    # --- where ---
    def place_of(self, text: str, kind: str, unit: "_UnitState", d: Draft) -> str | None:
        """The place a clause gives for its event, by how it speaks of it: 'I left the office for the site' is about leaving
        the office. d.whose is set if the clause speaks of some other place, so that nothing else may fill the gap."""
        few_words = not has_verb(text)                                  # 'The head office.'
        fits = {"DEPARTURE": ("from",), "ARRIVAL": ("to", "at"), "SIGHTING": ("at",), "VPN_LOGIN": ("at", "from")}.get(kind, ("at", "to"))
        good, other = [], False
        for p in self.names.places_in(text):
            way = self.names.way_of(text, p)
            if way in fits or few_words and way in (None, "at", "to" if kind == "ARRIVAL" else "at"):
                if p.id is None or self.names.owned_by_other(text, p, self.employers):
                    other = True
                else:
                    good.append(p)
            elif way == "near" or way is None and not few_words and self.names.owned_by_other(text, p, self.employers):
                other = True
        ids = {p.id for p in good}
        if len(ids) == 1 and not other:
            best = max(good, key=lambda p: p.end - p.start)
            if not best.sure:
                d.notes.append((best.text, self._place_name(best.id)))
            return best.id
        if ids or other or (_LEFT_HOME if kind == "DEPARTURE" else _CAME_HOME).search(text):
            d.whose = "?"
            return None
        if m := _THEIR_ROOM.search(text):
            owner = unit.him(unit.before_part + text[:m.start()], m.group(0))
            d.whose = owner or "?"
            if owner and owner in self.case.workplace:
                d.notes.append((m.group(0), self._place_name(self.case.workplace[owner])))
                return self.case.workplace[owner]
            return None
        for m in _WORK.finditer(text):
            if self.speaker in self.case.workplace and not self.names.companies_in(text) and not (kind == "SIGHTING" and self.names.devices_in(text)) and (self._work_way(text, m) in fits or few_words):
                d.notes.append((m.group(0), self._place_name(self.case.workplace[self.speaker])))
                return self.case.workplace[self.speaker]
        if _THERE.search(text) and unit.place:
            return unit.place
        if _HERE.search(text):
            if self.here is None:
                d.whose = "?"
            return self.here
        if self._some_other_place(text):
            d.whose = "?"
        return None

    def _work_way(self, text: str, m: re.Match) -> str | None:
        """'left work', 'с работы' -> from; 'to my office', 'ishga' -> to; 'in the office' -> at."""
        said = re.sub(r"\s+", " ", m.group(0).lower())
        if re.match(r"(?:came|come|got) in", said) or re.search(r"(?:ga)$", said):
            return "to"
        if re.search(r"dan$", said):
            return "from"
        first = re.match(r"(at|to|from|left|leave|в|на|из|с) ", said)
        before = text[:m.start()] + (first.group(0) if first else "")
        if w := re.search(r"(?<!\w)(at|in|inside|to|into|for|from|out of|left|leave|leaving|reached|в|во|на|из|с|со|от|к|до|покинул[аи]?)\s+$", before, re.I):
            return {"at": "at", "in": "at", "inside": "at", "в": "at", "во": "at", "на": "at"}.get(w.group(1).lower()) or ("to" if w.group(1).lower() in ("to", "into", "for", "reached", "к", "до") else "from")
        return "at" if re.search(r"(?:da|desk)$", said) else None

    def _some_other_place(self, text: str) -> bool:
        """'left Almaty at 17:00': a place the case does not list, unless it is the town of the place spoken of."""
        for m in re.finditer(rf"(?<!\w)(?:from|left|leave|leaving|to|in|into|reached|из|в|во|на|до|с|со)\s+([A-ZА-ЯЁ]{_W}{{2,}})(?!\w)|(?<!\w)([A-Z]{_W}{{2,}}(?:dan|ga|da))(?!\w)", text):
            at = m.start(m.lastindex)
            if not any(s <= at < e for s, e in self._spans(text)) and not any(c and norm_name(m.group(m.lastindex))[:5] == norm_name(c)[:5] for c in [self.names.cities.get(unit_place) for unit_place in (self.last_place,)]):
                return True
        return False

    def _place_before(self, kind: str, who: list[str], day: date | None, unit: "_UnitState", back: bool) -> str | None:
        """The place of a clause that names none, from where the same people were before: they leave the place they were at,
        'came back' to the one they had left. Elsewhere only within one sentence."""
        stood = [x for x in unit.stood if set(who) <= set(x[0]) and x[1] == day]
        if not stood:
            to = unit.towards
            return to[0] if kind == "ARRIVAL" and not back and to and to[1] == unit.sentence else None
        _, _, place, last, timed, sentence = stood[-1]
        if kind == "DEPARTURE":
            return place if last != "DEPARTURE" else None
        if kind == "ARRIVAL" and back:
            others = {x[2] for x in stood if x[2] != place}
            away = unit.towards and unit.towards[1] == sentence == unit.sentence and unit.towards[0] != place      # 'I came to the office, went to the bank and was back at three'
            return place if last == "DEPARTURE" or away else next(iter(others)) if len(others) == 1 else None
        if kind == "ARRIVAL":
            return place if last == "ARRIVAL" and not timed and sentence == unit.sentence else None
        return place if sentence == unit.sentence and last != "DEPARTURE" else None

    def _place_name(self, lid: str) -> str:
        return next((names[0] for i, names, _ in self.f.locations if i == lid), lid)

    def _contract(self, text: str, sentence: str, unit: "_UnitState", d: Draft) -> str | None:
        if _OTHER_PAPER.search(text) and not _CONTRACT.search(text):
            return None
        for t in (text, sentence, unit.question, unit.text):
            if len(found := self.names.contracts_in(t)) == 1:
                return next(iter(found))
            if found:
                return None
        for t in (sentence, unit.question, unit.text):
            if m := _CONTRACT.search(t):
                orgs = {c.id for c in self.names.companies_in(t) if c.id}
                if orgs and (found := self.names.contract_with(orgs)):
                    said = re.search(rf"(?:(?:the|our|a)\s+)?(?:[\w.'’«»\"“”-]+\s+){{0,3}}?{re.escape(m.group(0))}$", t[:m.end()])
                    d.notes.append((said.group(0).strip() if said else m.group(0), next((e["name"] for e in self.case.entities if e["id"] == found), found)))
                    return found
        return None

    # --- one clause ---
    def _vouched(self, main: str) -> bool:
        """What stands before 'that ...': does the speaker say it himself ('I confirm that'), not 'it is not true that'?"""
        if not re.search(rf"{_W}", main):
            return True
        if _NOT.search(main) or _PLAN.search(main) or _WAS_TOLD.search(main) or self._reports(main) or _SAID_BEFORE.search(main) or _FIRST_SAID.search(main):
            return False
        people = [p.id for p in self.people_in(main)]
        if _OWN_WORD.search(main) or _TOLD.search(main) and (self.notes or self.speaker in people):        # 'Umarova explained that ...' in notes on what she said
            return True
        return bool(_CONFIRMS.search(main)) and (self.speaker in people or self.notes and not people and bool(_HE_SHE.search(main)))

    def _turned(self, text: str, kind: str, a: int, b: int) -> bool:
        """Is what the verb at a..b says denied, planned, doubted or somebody else's words?"""
        plain = _ONLY.sub(lambda m: " " * len(m.group(0)), text)
        if _NOT.search(plain) or _UZ_NOT.search(plain) or _PLAN.search(plain[:b + 30]) or kind != "SIGHTING" and re.search(r"(?<!\w)(?:moqchi|kerak)", plain):
            return True
        if _FIRST_SAID.search(text[:a]):
            return True                                                 # 'she first said she was at the site, then ...'
        if (that := next(reversed(list(_THAT.finditer(text[:a]))), None)) and not _CLEFT.match(text[:that.start()]) and not self._vouched(text[:that.start()]):
            return True
        return self._reports(text[:a]) or bool(_UZ_TOLD_OF.search(text)) and not re.search(r"(?<!\w)(?:bilaman|eslayman|tasdiqlayman|ko.?rdim|ko.?rganman)(?!\w)", text, re.I)

    def _other_act(self, text: str, b: int) -> bool:
        """Does another act stand between the verb and a time after it: 'I went to sign the papers at ten'?"""
        after = [c.start for c in clocks(text) if c.start >= b] + [d.start for d in days(text, self.head.said_on, self.last_day) if d.start >= b]
        if not after:
            return False
        if to := re.search(r"(?<!\w)to$", text[:b]):                    # 'I came to meet him at three'
            b = to.start()
        between = "".join(" " if any(s <= i < e for s, e in self._spans(text)) else ch for i, ch in enumerate(text[:max(after)]))[b:]
        return bool(_INFINITIVE.search(between)) or has_verb(between)

    def _stays(self, text: str, a: int, b: int) -> bool:
        """'I was at the site' is where somebody was; 'I was near the site', 'on my way to the site' is not: every word between
        the verb and the place must be one this reader understands."""
        places = [(p.start, p.end) for p in self.names.places_in(text) if self.names.way_of(text, p) == "at"] + [m.span() for pat in (_WORK, _THERE, _HERE) for m in pat.finditer(text)]
        places += [(m.start(), m.end()) for x in self.names.devices_in(text) for m in re.finditer(re.escape(self.shown.get(x, x)), text, re.I)]
        if not places:
            return False
        s, e = min(places, key=lambda x: min(abs(x[0] - b), abs(a - x[1])))
        lo, hi = (b, s) if s >= b else (e, a)
        spans = self._spans(text) + [m.span() for m in _COMPANION.finditer(text)]
        left = "".join(" " if any(x <= i < y for x, y in spans) else ch for i, ch in enumerate(text))[lo:hi]
        return not [w for w in re.findall(rf"{_W}+(?:{A}{_W}+)?", left) if re.sub(A, "'", w.lower()) not in _FILL | _STAYING and not _PRONOUN.fullmatch(w) and not _PREPOSITION.fullmatch(w) and not re.fullmatch(_IN_IT, w, re.I)]

    def event_in(self, text: str, sentence: str, unit: "_UnitState", lines: tuple[int, set[int], set], asked: bool = False) -> Draft | None | bool:
        """The event a clause states; False: it speaks of one but denies it, plans it or has it from someone else."""
        if not asked and _HABIT.search(text):
            return False                                                # 'I usually left at six' is no event
        if asked and self.names.forms.uzbek:                            # 'keldimi?' -> 'keldi'
            text = re.sub(r"(?<=di|im|ik|iz|an)mi(?!\w)", "  ", text)
        doubt = bool(_UNSURE.search(text))
        plain = _UNSURE.sub(lambda m: " " * len(m.group(0)), text)
        for kind, pat in _KINDS:
            m = pat.search(plain)
            did = _DID[kind].search(plain) if m is None and asked and kind in _DID else None
            if m is None and did is None:
                continue
            a, b = m.span() if m else did.span("verb")
            acts = re.search(r"(?<!\w)(?:was|were|been|had)(?!\w)", plain[:a], re.I) if kind == "MEETING" and m and re.match(r"(?:at|in|kick)", m.group(0), re.I) else None      # 'she was at the kick-off'
            va, vb = acts.span() if acts else (a, b)
            if kind == "CREDENTIAL_SHARED" and not (_SECRET.search(plain) or re.search(r"(?<!\w)(?:it|его|uni)(?!\w)", plain[b:]) and _SECRET.search(unit.question + " " + unit.text)):
                continue
            if kind == "VPN_LOGIN" and not re.search(r"(?<!\w)vpn", unit.question + " " + unit.text, re.I):
                continue
            if kind == "IN_PERSON_FILING" and not (_PAPERS.search(plain) or re.match(r"\s+(?:them|it|их|его)(?!\w)|.*(?<!\w)(?:ularni|uni)(?!\w)", plain[b:] if re.search(r"^[a-z]+ed$|[а-яё]", plain[a:b], re.I) else plain, re.I) and _PAPERS.search(sentence)):
                continue
            if kind in ("FLIGHT", "LANDED") and not (_FLIGHT.search(sentence) or kind == "LANDED" and self._flight()):
                continue
            if kind == "SIGHTING" and not asked and not self.names.places_in(plain) and not self.names.devices_in(plain) and not _WORK.search(plain) and not (_THERE.search(plain) and unit.place) and not (_HERE.search(plain) and self.here):
                continue
            if self._turned(plain, kind, a, b) if not asked else (_NOT.search(plain[:a]) or _UZ_NOT.search(plain) or _PLAN.search(plain[:b + 30])):
                return False
            if not asked and clocks(text) and kind not in ("SIGHTING", "SAW", "FLIGHT", "LANDED") and (_ALREADY.search(plain[:b + 2]) or (had := re.search(r"(?<!\w)had\s+(?:\w+\s+)?$", plain[:a], re.I)) and clocks(text)[0].start < had.start()):
                return False                                            # 'at three I had already left': before three
            if kind in ("SIGNATURE", "IN_PERSON_FILING") and _CAUSED.search(plain[:a]):
                return False
            if not asked and kind not in ("FLIGHT", "LANDED") and (kind == "SIGHTING" and not self._stays(plain, a, b) or self._other_act(plain, b)):
                return False
            d = Draft("SIGHTING" if kind == "SAW" else "FLIGHT" if kind == "LANDED" else kind, unsure=doubt, said=sentence, line=lines[0], lines=set(lines[1]), hours=set(lines[2]))
            role = _ROLES.get(d.kind, "actor")
            passive = bool(_PASSIVE.search(plain) or asked and _ASKED_PASSIVE.search(plain)) and kind in ("SIGNATURE", "MEETING")
            who, more = ([], False) if passive else self.subject(plain, va, vb, unit, kind, asked) if kind != "FLIGHT" else ([self.speaker], False)
            if who is None or None in who:
                return False
            if not asked and who and self.speaker not in who and (may := _MAYBE.search(text)) and not any(c.start - may.end() in range(0, 14) for c in clocks(text)):
                return False                                            # 'perhaps Nazarov was at the site'
            if kind == "SAW":
                seen = [x for x in self._with(plain, b, True) if x not in who]
                rest = sentence[sentence.find(text) + len(text):] if text in sentence else ""
                if not seen and not plain[b:].strip(" ,") and (how := re.match(r"\s*(?:как|что|how|that)\s+(?:г-н\s+|г-жа\s+|Mr\.?\s+|Ms\.?\s+|Mrs\.?\s+)?", rest, re.I)):
                    seen = [p.id for p in self.people_in(rest) if p.start == how.end() and p.id and p.id not in who and self._dictionary_form(p)]
                if not seen and re.match(r"[a-z'’ʻʼ‘`]+$", plain[a:b], re.I):
                    seen = [p.id for p in self.people_in(plain[:a]) if p.id and p.id not in who and re.search(r"ni$", p.text)]
                if self.speaker not in who or not seen:
                    return False
                d.people = {**{x: "actor" for x in seen}, self.speaker: "witness"}
            else:
                beside = self._with(plain, b, kind == "MEETING" or kind == "SIGNATURE" and passive) if kind in ("MEETING", "SIGNATURE", "ARRIVAL", "DEPARTURE", "SIGHTING") else []
                if passive:
                    beside += [x for x in self._by(plain, b) if x not in beside]
                    who += self._whose_meeting(plain, a, beside) if kind == "MEETING" else []
                if more and not beside and (others := unit.others(sentence)) and len(others) == 1:
                    beside = others
                d.people = {x: role for x in dict.fromkeys([*who, *(beside if kind in ("MEETING", "SIGNATURE") or more or _TOGETHER.search(plain) else [])])}
            if kind in ("MEETING", "SIGNATURE", "SIGHTING", "SAW", "ARRIVAL", "DEPARTURE") and _NOT_THERE.search(plain):
                return False
            if kind == "CREDENTIAL_SHARED":
                to = [x for x in unit.others(sentence) if x not in who]
                if len(to) != 1:
                    return False
                d.people[to[0]] = "recipient"
            if kind == "IN_PERSON_FILING":
                d.people |= {c.id: "party" for c in self.names.companies_in(sentence) if c.id}
            d.day, d.dated = self.day_of(text, sentence, unit)
            if kind in ("FLIGHT", "LANDED"):
                return self._flight_said(d, kind, text, sentence)
            d.back = kind == "ARRIVAL" and bool(_CAME_BACK.search(plain[a:b]))
            d.place = self.place_of(text, d.kind, unit, d)
            if d.place is None and d.whose is None:
                d.place = self._place_before(d.kind, who, d.day, unit, d.back)
            d.stretch = stretch(text) if d.kind == "SIGHTING" and kind != "SAW" or re.search(r"(?<!\w)(?:between|между)(?!\w)", text, re.I) else None
            d.clock = self.clock_of(text, d.kind, d.place) if not d.stretch else None
            d.hours = d.hours if d.clock or d.stretch else set()
            d.fronted = bool(d.clock) and d.clock.start < a
            if d.clock is None and not d.stretch and not clocks(text):
                d.part = part_of_day(text)
            d.devices = [x for x in self.names.devices_in(text) if d.kind in ("SIGHTING", "VPN_LOGIN")]
            if d.kind == "SIGNATURE":
                d.contract = self._contract(text, sentence, unit, d)
            unit.doer, unit.doers = (who or None), more
            return d
        return None

    def _flight(self) -> Draft | None:
        return next((d for d in reversed(self.drafts) if d.kind == "FLIGHT"), None)

    def _flight_said(self, d: Draft, kind: str, text: str, sentence: str) -> Draft | None | bool:
        times = clocks(text)
        if kind == "LANDED":
            flown = self._flight()
            if flown and len(times) == 1 and len(times[0].options) == 1 and flown.day:
                flown.lands = (d.day if d.dated and d.day else flown.day, times[0], sentence)
                flown.lines |= d.lines
                flown.hours |= d.hours
                return None
            return False
        m = _FLIGHT.search(sentence)
        if not m or len(times) != 1:
            return False
        d.flight, d.clock = (m.group(1) + m.group(2)).lower(), times[0]
        return d

    # --- denials ---
    def denial_in(self, sentence: str, unit: "_UnitState", line: int) -> bool:
        """Takes what the speaker denies: a tie, a share, a post, having a USB stick. True if a fact was taken. A denial
        by somebody else, one the speaker takes back ('it is not true that I have no shares') and one with a limit ('no
        longer', 'not well', 'in 2019') are listed as unread."""
        taken = False
        flat = re.sub(r"\s+", " ", re.sub(r"[\"«»“”„()]", "", sentence))
        for relation, (pat, knows) in _DENIED.items():
            m = pat.search(flat)
            if not m and knows is not None and (k := knows.search(flat)) and (self._whom(flat, k) or re.match(r"\s+(?:him|her|them|его|её|ее|их)(?!\w)", flat[k.end():])):
                m = k
            if not m:
                continue
            if relation == "RELATED_TO" and self.names.companies_in(flat[:m.start()]) and not _PRONOUN.search(flat[:m.start()]) and not self.people_in(flat):
                continue                                        # 'Kestrel has no relation to any foreign company'
            if not self._speaks_of_self(flat, m, relation) or self._taken_back(flat[:m.start()]) or re.match(r"den(?:y|ie)|отрица", m.group(0), re.I) and re.search(r"(?:(?<!\w)(?:not|never|не)|n['’]t)\s+(?:\w+\s+)?$", flat[:m.start()], re.I) or self._limited(flat, m, relation):
                self._left(line)
                continue
            target = self._denied_target(relation, flat, unit, m)
            if target is None and relation == "RELATED_TO" and (org := self._company_denied(flat, unit, m)):
                self._deny("OWNS", org, line)                   # no connection with a company: neither owns nor runs it
                self._deny("DIRECTOR_OF", org, line)
                taken = True
                continue
            if target is None:
                if relation != "OWNS" or re.search(r"(?<!\w)(?:shares?|stakes?|interests?|owner\w*|founder\w*|shareholder\w*|дол[яиюей]\w*|акци\w+|учредител\w*|владел\w*|ulush\w*|ta['’ʻʼ‘]sischi\w*|aksiya\w*)(?!\w)", flat, re.I):
                    self._left(line)
                continue
            self._deny(relation, target, line)
            taken = True
        return taken

    def _whom(self, flat: str, k: re.Match) -> list:
        """Who stands next to 'I do not know' as the one who is not known: right after it, or before it in Russian and Uzbek."""
        between = r"\s+(?:(?:Mr|Ms|Mrs|Dr)\.?\s+|г-на\s+|г-жу\s+|(?:any|a|an|the)\s+|(?:the|its|their|his|her)\s+[\w ]{3,28},?\s*)?"
        ahead = r"\s+(?:(?:я|мы|лично|вообще|совсем|никогда|men|biz|umuman|shaxsan|hech|qachon|ham)\s+)*"
        return [p for p in self.people_in(flat) if p.id != self.speaker and not self._belongs_to(flat, p)
                and (p.start >= k.end() and re.fullmatch(between, flat[k.end():p.start]) or p.end <= k.start() and re.search(r"[а-яё]|tani\w+$", k.group(0), re.I) and re.fullmatch(ahead, flat[p.end:k.start()], re.I) and not (re.search(r"[а-яё]", p.text, re.I) and self._dictionary_form(p)))]

    def _belongs_to(self, text: str, p) -> bool:
        """Is a person named only to say whose something is: 'Nazarov's brother', 'брат Назарова', 'Nazarovning akasi'?"""
        return bool(re.match(rf"{A}s?(?!\w)", text[p.end:]) or p.text.lower().endswith("ning") or _KIN_OF.search(text[:p.start]))

    def _limited(self, flat: str, m: re.Match, relation: str) -> bool:
        """'I do not know him well', 'I no longer have shares', 'I was not the director in 2019', 'not related by blood'."""
        a, b = next(((a, b) for a, b in clauses(flat) if a <= m.start() < b), (0, len(flat)))
        said = flat[a:max(b, m.end())]
        if _LIMITED.search(said) or clocks(said) or days(said, self.head.said_on) or re.match(r"\s*(?:before|after|until|till|when|while|since|if|unless|as|до|пока|когда|если|после|с тех пор)(?!\w)", flat[b:], re.I) and not said.rstrip().endswith(","):
            return True
        if relation in ("OWNS", "DIRECTOR_OF"):
            for c in self.names.companies_in(flat):
                between = flat[m.end():c.start] if c.start >= m.end() else flat[c.end:m.start()] if c.end <= m.start() else ""
                if not _OF_COMPANY.fullmatch(between) and not _PRONOUN.search(between):
                    return True                                 # 'not the head of the laboratory of Temir Beton'
            return False
        if relation != "RELATED_TO":
            return False
        whom = [p for p in self.people_in(flat) if p.id != self.speaker]
        if any(self._belongs_to(flat, p) for p in whom) or re.search(r"(?<!\w)(?:well|closely|much|хорошо|близко|yaxshi|yaqindan)(?!\w)", flat, re.I):
            return True
        if knows := [p for p in whom if p.start >= m.end()]:
            return not _NO_MORE.match(flat[knows[-1].end:])
        if him := re.match(r"\s+(?:(?:to|with|of|с|со)\s+)?(?:him|her|them|his|ним|ней|нею|его|её|ее|их)(?!\w)", flat[m.end():]):
            return not _NO_MORE.match(flat[m.end() + him.end():])
        return False

    def _taken_back(self, before: str) -> bool:
        """'I never said that I did not know her', 'it is not true that', 'whether': what stands before the denial."""
        that = next(reversed(list(_THAT.finditer(before))), None)
        if that and re.fullmatch(r"whether|ли", that.group(0), re.I) or re.search(r"(?<!\w)(?:if|unless|если|agar|неправда|не ?верно|untrue|false)(?!\w)", before, re.I):
            return True
        return bool(that and not self._vouched(before[:that.start()])) or self._reports(before) or bool(_WAS_TOLD.search(before))

    def _speaks_of_self(self, text: str, m: re.Match, relation: str) -> bool:
        """'I have no shares', 'Долей не имею', 'she has none' in notes on what she said. Not 'Nazarov has no shares'."""
        at, flat = m.start(), re.sub(A, "'", text)
        if re.match(r"neither I(?!\w)", m.group(0), re.I):
            return True
        if (somebody := next(reversed(list(_MY_PEOPLE.finditer(text[:at]))), None)) and not re.search(r"(?<!\w)(?:I|we|я|мы|у меня|у нас|men|menda)(?!\w)", text[somebody.end():at], re.I):
            return False                                        # 'my wife has no shares'
        if re.search(r"(?<!\w)(?:me|mine|my|us|our|мне|меня|мной|мною|мой|моя|моей|нам|нас|нами|menga|mening|menda|mendan|men bilan|bizga|bizning)(?!\w)", flat, re.I) and (relation == "RELATED_TO" or not self.people_in(text[:at])):
            return True
        if re.search(r"(?<!\w)(?:ulush|aksiya\w*)(im|imiz)(?!\w)", flat, re.I):
            return True
        if re.search(r"(?<!\w)(?:ulush|aksiya)(?:si|lari|i)(?!\w)", flat, re.I) and not re.search(r"(?<!\w)men\w*", flat, re.I):
            return False
        if re.search(r"[a-z](?:man|miz|masdim|misiz)(?!\w)", flat, re.I) and self.names.forms.uzbek:
            return True
        who = [(x.start(), x.lastgroup, x.group(0)) for x in _PRONOUN.finditer(text[:at + 3]) if x.lastgroup not in ("no", "any")]
        who += [(p.start, "name:" + (p.id or ""), p.text) for p in self.people_in(text[:at]) if not _OF.search(text[:p.start]) and (not re.search(r"[а-яё]", p.text, re.I) or self._dictionary_form(p))]
        who += [(p.start, "name:" + (p.id or ""), p.text) for p in self.people_in(text) if p.start >= m.end() and re.search(r"[а-яё]", p.text, re.I) and p.id != self.speaker and self._dictionary_form(p) and re.fullmatch(r"\s*", text[m.end():p.start])]
        if not who:
            return relation == "RELATED_TO" or not self.names.companies_in(text[:at]) or bool(re.search(r"(?<!\w)(?:в|во|of|in|da)(?!\w)|da(?!\w)", text[:at], re.I)) and not re.match(rf"\s*{_W}+\s+(?:has|had|is|was|имеет|имел\w*|не)(?!\w)", text[:at + 12], re.I)
        last = max(who)[1]
        return last in ("i", "we", "name:" + (self.speaker or "?")) or last == "he" and self.notes

    def sex(self, pid: str) -> str | None:
        """'m' or 'f' as the surname or the patronymic says it ('Осмонова', 'Saidovich'), else None."""
        ws = {norm_name(w) for n in self.names.people.get(pid, ()) for w in n}
        f = any(re.search(r"(?:ov|ev|in|yn|sk)a(?:ya)?$|(?:ovna|evna|ichna|qizi|kizi|kyzy)$", w) for w in ws)
        m = any(re.search(r"(?:ov|ev|ovich|evich|ogli|ugli|uulu|skiy|sky|skij)$", w) for w in ws)
        return None if f == m else "f" if f else "m"

    def _second_hand(self, text: str) -> bool:
        """'I was told', 'it turned out', 'according to Nazarov': not what the speaker knows himself."""
        if _WAS_TOLD.search(text):
            return True
        for m in _IN_WORDS_OF.finditer(text):
            near = [p for p in self.people_in(text) if 0 <= p.start - m.end() <= 12 or m.start() <= p.start < m.end()]
            if not (near and near[0].id == self.speaker or not near and self.notes):
                return True
        return False

    def _its_head(self, text: str, unit: "_UnitState", role: str) -> str | None:
        """'I do not know its director': the one director, or founder, of the company spoken of."""
        kind = "OWNS" if re.match(r"(?:\w+ )?(?:founder|owner|учредител|владел|ta['’ʻʼ‘]sischi|ega)", role, re.I) else "DIRECTOR_OF"
        for t in (text, unit.question, unit.text):
            orgs = {c.id for c in self.names.companies_in(t) if c.id}
            if orgs:
                who = {r["from"] for r in self.case.relations if r["type"] == kind and r["to"] in orgs and r["from"].startswith("person:")}
                return next(iter(who)) if len(orgs) == 1 and len(who) == 1 else None
        return None

    def _company_denied(self, text: str, unit: "_UnitState", m: re.Match) -> str | None:
        """'I have no connection with Temir Beton', or a 'No, none' to a question about it."""
        if not re.search(_TIE_WORD, m.group(0), re.I) or self._named(text) or _ITS_HEAD.search(text):
            return None
        for t in (text, unit.question):
            orgs = {c.id for c in self.names.companies_in(t) if c.id}
            if orgs:
                return next(iter(orgs)) if len(orgs) == 1 and not (t is not text and self._named(t)) else None
        return None

    def _denied_target(self, relation: str, text: str, unit: "_UnitState", m: re.Match) -> str | None:
        if relation == "ISSUED_TO":
            return "device:any_usb"
        if relation == "RELATED_TO":
            near = self._named(text)
            if len(near) == 1:
                return near[0]
            if near:
                return None
            if head := _ITS_HEAD.search(text):
                who = self._its_head(text, unit, head.group(0))
                if who and who != self.speaker:
                    self.read_as.append((head.group(0), self.shown.get(who, who)))
                    return who
                return None
            said = _HIM.search(text) or _HIM.search(unit.question)
            if not said and len(unit.named) != 1:
                return None
            if self.names.companies_in(text) and not re.search(r"(?<!\w)(?:him|her|them|he|she|us|ней|ним|нами|он|она|uni|unga|u)(?!\w)", text, re.I):
                return None
            return unit.him(None, said.group(0) if said else "")
        for t in (text, unit.question, unit.text):
            orgs = {c.id for c in self.names.companies_in(t) if c.id}
            if len(orgs) == 1:
                return next(iter(orgs))
            if orgs:
                return None
        return None

    def _deny(self, relation: str, target: str, line: int) -> None:
        h = self.head
        if h.said_on is None or self.speaker is None or target == self.speaker:
            self._left(line)
            return
        if any(e["kind"] == "DENIAL" and e["denies"] == {"relation": relation, "target": target} for e in self.events):
            return
        parts = [{"id": self.speaker, "role": "claimant"}] + ([{"id": target, "role": "subject"}] if target != "device:any_usb" else [])
        self._add("DENIAL", line, self._said_at(), parts, denies={"relation": relation, "target": target})

    def _said_at(self) -> tuple[str, int]:
        h = self.head
        minutes, precision = (h.begins[0], 60) if h.begins else (720, 720)
        when = f"{h.said_on.isoformat()}T{minutes // 60:02d}:{minutes % 60:02d}:00"
        return when + (self.f.offset("", when) or self.f.offset(self.f.lines[h.begins[1] - 1] if h.begins else "", when) or "+00:00"), precision

    def _add(self, kind: str, line: int, at: tuple[str, int], parts: list[dict], **more) -> None:
        self.events.append({"kind": kind, "at": at[0], "precision_min": at[1], "basis": "testimony", "claimant": self.speaker, "participants": parts, "summary": "", "line": line, "quote": self.f.quote(line),
                            **{k: v for k, v in more.items() if v}})

    def _left(self, line: int) -> None:
        if line not in self.unread:
            self.unread.append(line)

    # --- the whole document ---
    def read(self) -> Statements:
        parts, conversation = units(self.f, self.head)
        self.notes = not conversation and self.head.kind == "interview"
        body = " ".join(u.answer.text for u in parts)
        self.third = self.notes and bool(self.speaker) and (any(re.search(rf"(?<!\w){re.escape(k)}(?!\w)", body) for k in self.names.labels) or any(p.id == self.speaker for p in self.people_in(body))
                                                                or bool(re.search(r"(?<!\w)(?:[Hh]e|[Ss]he|[Оо]на?)(?!\w)", body)) and not re.search(r"(?<!\w)(?:I|[Яя]|[Mm]en|[Ww]e|[Мм]ы|[Bb]iz)(?!\w)", body))
        before: list[Draft] = []
        for n, ln in enumerate(self.f.lines[:self.head.body - 1], 1):   # 'I, Oybek Rajabov, driver of Zar Clay LLC, state:'
            if self.speaker and not _ASKS.search(ln) and any(p.id == self.speaker for p in self.people_in(ln)) and self._own_post(ln, head=True) is not None:
                self._left(n)
        self.author = False                                             # the rest of the notes is the writer's own opinion
        self.asked: Draft | None = None                                 # the event the last question was about
        self.answers = 0
        self.hours: dict[tuple[int, int], int] = {}                     # every hour the answers name: (answer, position) -> line
        self.named_days: list[tuple] = []                               # sentences that name a day, with what they gave
        self.questions: list[tuple] = []                                # questions about a day or an hour, with what the answer gave
        self.spoken_of: list[str] = []
        for u in parts:
            now = self.read_unit(u, before)
            before = now or before
        for d in self.drafts:
            self.emit(d)
        # what a person should read: every hour, day and question about a day that gave no fact
        used = {h for d in self.drafts if d.taken for h in d.hours}
        for h, line in self.hours.items():
            if h not in used:
                self._left(line)
        for line, named, mine, drafts in self.named_days:               # 'On Friday the 22nd of May.' is read if the event of the next sentence took its day
            if not any(d.taken for d in mine) and not named <= {d.day for d in drafts if d.taken} | {self.head.said_on}:
                self._left(line)
        for lines, drafts in self.questions:
            if not any(d.taken for d in drafts) and not any(e["line"] in lines for e in self.events) and not set(lines) & set(self.unread):
                self._left(lines[0])
        return Statements(self.events, list(self.new.values()), sorted(self.unread), self.read_as)

    def read_unit(self, u: Unit, before: list[Draft]) -> list[Draft]:
        q = u.question.text if u.question else ""
        unit = _UnitState(self, q)
        unit.earlier = self.spoken_of if q else []
        asked = self._question(u.question, unit) if q else None
        if q and asked is None and before and _BARE.match(q):
            asked, unit.day, unit.place = before[-1], before[-1].day, self.last_place
        if asked and asked.kind in ("ARRIVAL", "DEPARTURE") and (near := next((d for d in reversed(before) if d.place and d.kind in ("SIGHTING", "ARRIVAL", "DEPARTURE", "MEETING")), None)) \
                and set(asked.people) <= set(near.people) and asked.day in (None, near.day):
            if asked.day is None and near.day:                          # 'When did you leave?' after 'At the plant.'
                asked.notes.append((q if len(q) <= 60 else q[:57] + "...", near.day.isoformat()))
            asked.day, unit.day = near.day, unit.day or near.day
            if asked.place is None and asked.whose is None and not _ELSEWHERE.search(q):
                asked.place = near.place
        drafts: list[Draft] = []
        latest: list[Draft] = []                                        # what the last sentence gave that gave anything
        spans = sentences(u.answer.text)
        self.answers += 1
        for i, (s, e) in enumerate(spans):
            text = _QUOTED.sub(lambda m: " " * len(m.group(0)) if has_verb(m.group(0)) else m.group(0), u.answer.text[s:e])      # a quotation is somebody's words
            line = u.answer.line(s)
            unit.text, unit.sentence = u.answer.text[:e], i + 1
            if i == 0 and (yes := _YES.match(text)) and q:
                self._confirmed(before, asked, unit, drafts, u, text, s)
                text = " " * yes.end() + text[yes.end():]
            here = {u.answer.line(p) for p in range(s, e)}
            if i and latest:
                self._corrects(text, latest, unit)
            denied = self.denial_in(text, unit, line)
            if i == 0 and not denied and _NO.match(text) and q:
                denied = self._denies_question(q, u, unit, line)
            admitted = not denied and self._admits(text, unit, line)
            if not denied and not admitted and (at := self._tells_a_tie(text) if (own := self._own_post(text)) is None else own) is not None:
                self._left(u.answer.line(s + at))
            if self.third and _CONCLUDES.match(text):
                self.author = True                                      # from 'Conclusion:' on the writer speaks
            told = self.author or self.third and bool(_AUTHOR_THINKS.search(text) or _REMARKS.match(text)) or self._second_hand(text) or text.rstrip().endswith("?") or self.third and bool(re.search(r"(?<!\w)(?:I|my|me|[Яя]|мне|меня|мо[йяюе]|[Mm]en|mening|menga)(?!\w)", text))
            previous: Draft | None = None
            main, mine = "", []                                         # the clause before; what this sentence gave
            for a, b in clauses(text):
                part = text[a:b]
                unit.before_part = text[:a]
                if mine and _TAKES_BACK.match(part):                    # 'at 18:00, no, at 19:00'
                    self._take_back(mine, unit)
                times = clocks(part)
                at = s + a + (times[0].start if times else next((d.start for d in days(part, self.head.said_on, unit.day)), 0))
                hours = {(self.answers, s + a + c.start) for c in clocks(part, every=True)}
                hangs = re.match(r"\s*(?:that|что|чтобы|будто|whether|if)\s", part, re.I) and main and not self._vouched(main)      # 'I never said that ...'
                got = self.event_in(part, text, unit, (u.answer.line(at), here, hours)) if not told and not hangs else False
                if got:
                    if asked and asked.kind == got.kind and set(got.people) <= set(asked.people) and not any(set(d.people) & set(got.people) for d in drafts):        # 'When did he leave the plant?' - 'He left at six.'
                        if got.place is None and got.whose is None and got.day in (None, asked.day):
                            got.place = asked.place
                        got.contract = got.contract or asked.contract
                    if previous and got.clock is None and not got.dated and got.kind in ("SIGNATURE",) and previous.kind == "MEETING" and _JOINS.match(part):
                        got.clock, got.place, got.line = previous.clock and Clock(0, 0, previous.clock.options, max(30, previous.clock.precision)), got.place or previous.place, previous.line     # 'we met there at six and signed'
                    if previous and previous.kind == "SIGHTING" and "witness" in previous.people.values() and previous.place is None and previous.clock and not clocks(part) and re.match(r"\s*(?:как|что|that|how)\s", part, re.I) \
                            and set(got.people) == {x for x, role in previous.people.items() if role != "witness"}:
                        got.clock, got.hours, previous.people = previous.clock, set(previous.hours), {}       # 'At three I saw how Nazarov left the site'
                    if previous and got.kind == previous.kind == "SIGHTING" and previous.clock and not (got.clock or got.stretch or got.part) and got.place and got.day == previous.day and not set(got.people) & set(previous.people) \
                            and (previous.fronted and _JOINS.match(part) or re.match(r"\s*(?:while|whereas|when|а|в то время|пока|esa)\s", part, re.I) or previous.fronted and re.search(r"(?<!\w)esa(?!\w)", part)):
                        got.clock, got.hours = previous.clock, set(previous.hours)      # 'At three Nazarov was at the site and I was at the office'
                    same = next((d for d in reversed(drafts) if d.agrees(got)), None)
                    if same:
                        same.take(got)
                        got = same
                    else:
                        got.open = not got.people
                        drafts.append(got)
                    previous = got
                    mine.append(got)
                    unit.stands(got)
                elif got is None and (times or self.names.places_in(part) or _THERE.search(part) and unit.place or days(part, self.head.said_on, unit.day)) and (not has_verb(part) or _IT_WAS.match(part)):
                    target = drafts[-1] if drafts else asked
                    if target is not None and self._complete(target, part, text, unit, (u.answer.line(at), here, hours)):
                        if not drafts and target not in self.drafts:
                            drafts.append(target)
                        unit.stands(target)
                        mine.append(target)
                    elif i == 0 and drafts == [asked]:                  # 'Were you there at ten?' - 'Yes, at about eleven.'
                        asked.drop()
                if not got and self._reports(part):
                    told = True
                if not got and _CALLED_OFF.search(part) and drafts and drafts[-1].kind in ("MEETING", "SIGNATURE"):
                    drafts[-1].drop()
                unit.goes_to(part)
                main = part
            latest = list(drafts) if i == 0 else list(mine) or latest
            self.hours |= {(self.answers, s + c.start): u.answer.line(s + c.start) for c in clocks(u.answer.text[s:e], every=True)}
            if not denied and not admitted and (named := {d.day for d in days(text, self.head.said_on, None, every=True)}):
                self.named_days.append((line, named, mine, drafts))
            for d in days(text, self.head.said_on, unit.day or self.last_day, every=True):
                unit.day = self.last_day = d.day
            if open_day(text):
                unit.day = None                                         # 'I was away until 20 October. At nine I came in.': not surely that day
            unit.remember(text)
        self._who_else(q, u, drafts, before)
        if asked and asked.then and drafts and (d := drafts[0]).kind in ("SIGHTING", "MEETING") and not (d.clock or d.stretch or d.part) and d.day in (None, asked.day):
            d.clock, d.stretch, d.part, said = asked.then       # 'Where were you at 14:00?' - 'At the plant.'
            d.day, d.said, d.dated = asked.day, d.said + " " + said, True
        if q and (clocks(q) or stretch(q) or days(q, self.head.said_on, None)) and not _KNOWS_NOTHING.match(u.answer.text):
            self.questions.append((u.answer.lines, drafts))
        if q and unit.named:
            self.spoken_of = list(unit.named)
        self.drafts += drafts
        return drafts

    def _take_back(self, said: list[Draft], unit: "_UnitState") -> None:
        for d in said:
            d.drop()
        said.clear()
        unit.stood.clear()
        unit.place = None

    def _corrects(self, text: str, latest: list[Draft], unit: "_UnitState") -> None:
        """'I left at six. No, wait, at seven.': what the sentence before gave is taken back, and a person reads both."""
        if _TAKES_BACK.match(text) or _WAS_WRONG.search(text) or _MAYBE_OTHERWISE.match(text) \
                or _IN_FACT.match(text) and (clocks(text, every=True) or days(text, self.head.said_on, None, every=True) or self.names.places_in(text)):
            self._take_back(latest, unit)
        elif _UNSURE.search(text) and not (clocks(text) or self.names.places_in(text) or has_verb(_UNSURE.sub(" ", text))):
            for d in latest:
                d.unsure = True                                         # 'I left at six. I do not remember exactly.'

    def _reports(self, text: str) -> bool:
        """Does a clause give what somebody else said ('Nurlan told me that ...', 'как сказал Нурлан')?"""
        for m in _TOLD.finditer(text):
            before, after = text[:m.start()], text[m.end():]
            mine = [x.lastgroup for x in _PRONOUN.finditer(before)]
            other = [p for p in self.people_in(before) if p.id != self.speaker]
            other += [p for p in self.people_in(after) if p.id != self.speaker and re.fullmatch(r"\s+(?:(?:мне|нам|me|us)\s+)?", after[:p.start]) and (not re.search(r"[а-яё]", p.text, re.I) or self._dictionary_form(p)) and not (mine and mine[-1] in ("i", "we"))]
            if other or mine and mine[-1] in ("he", "many", "who", "no", "any") and not self.notes or _SOMEONE.search(before):
                return True
        return False

    def _question(self, q: Said, unit: "_UnitState") -> Draft | None:
        """What the question asks about: its event, day, place and contract, for an answer in a few words."""
        out = None
        goes_on = bool(_GOES_ON.match(q.text))
        if (goes_on or _BACK.search(q.text)) and not days(q.text, self.head.said_on):
            unit.day, unit.place = self.last_day, self.last_place
        for s, e in sentences(q.text):
            text = q.text[s:e]
            found = days(text, self.head.said_on, self.last_day)
            if len({d.day for d in found}) == 1 and not (_STRETCH.search(text) and not stretch(text)):
                unit.day = self.last_day = found[0].day
            for a, b in clauses(text):
                got = self.event_in(text[a:b], text, unit, (q.line(s + a), set(), set()), asked=True)
                if isinstance(got, Draft):
                    out = got
                    if (out.clock or out.stretch or out.part) and not _WHEN_ASKED.search(text) and (out.clock is None or len(out.clock.options) == 1):
                        out.then = (out.clock, out.stretch, out.part, text)
                    out.clock, out.stretch, out.part, out.lines = None, None, None, set()
            unit.goes_to(text)
            if re.search(r"(?<!\w)(?:land|landed|прилетел\w*|приземлил\w*|qo['’ʻʼ‘]n\w+)(?!\w)", text, re.I) and self._flight():
                out = Draft("LANDED")
        if out is None and self.asked and not has_verb(q.text) and not self.people_in(q.text) and not self._unknown(q.text, len(q.text)) and (clocks(q.text) or stretch(q.text) or part_of_day(q.text) or days(q.text, self.head.said_on, self.last_day) or self.names.places_in(q.text)):
            last = self.asked                                   # 'And at four?': the same is asked about another hour, day or place
            out = Draft(last.kind, dict(last.people), day=unit.day or self.last_day, contract=last.contract, place=unit.place if self.names.places_in(q.text) else None, line=q.line(0))
            unit.day, unit.place = out.day, unit.place or self.last_place
            if not _WHEN_ASKED.search(q.text):
                out.then = (self.clock_of(q.text, out.kind, out.place), stretch(q.text), part_of_day(q.text) if not clocks(q.text) else None, q.text)
        unit.doer, unit.doers = None, False
        unit.remember(q.text)
        if out:
            out.open = not out.people
        self.asked = out or self.asked
        return None if _HABIT.search(q.text) else out

    def _complete(self, d: Draft, part: str, sentence: str, unit: "_UnitState", lines: tuple[int, set[int], set]) -> bool:
        """An answer in a few words, or 'That was at 9:40', gives the time or the place of an event already spoken of."""
        if d.kind == "LANDED":
            return self._flight_said(Draft("FLIGHT", lines=set(lines[1]), hours=set(lines[2])), "LANDED", part, sentence) is None
        more = Draft(d.kind, said=sentence, line=lines[0], lines=set(lines[1]), unsure=bool(_UNSURE.search(part)))
        more.day, more.dated = self.day_of(part, sentence, unit)
        more.place = self.place_of(part, d.kind, unit, more)
        more.stretch = stretch(part) if d.kind == "SIGHTING" else None
        more.clock = self.clock_of(part, d.kind, more.place or d.place) if not more.stretch else None
        more.hours = set(lines[2]) if more.clock or more.stretch else set()
        if not (more.clock or more.stretch or more.dated or more.place) or _NOT.search(part):
            return False
        if more.day and d.day and more.day != d.day and not d.dated:
            d.day = None
        if not d.agrees(more):
            return False
        if d.kind == "SIGNATURE" and d.contract is None:
            d.contract = self._contract(part, sentence, unit, d)
        d.take(more)
        return True

    def _own_post(self, text: str, head: bool = False) -> int | None:
        """Where the speaker names their own post at a company that no other paper of the case ties them to: 'I am the night
        guard of Reed Pottery'. No fact is made of it, and a person is shown the line."""
        firms = self.names.companies_in(text)
        m = (_POST_HELD if head else _MY_POST).search(re.sub(A, "'", text))
        if not m or not (firms or companies_in(text)) or _NOT.search(text) or _UZ_NOT.search(text):
            return None
        mine = {r["to"] for r in self.case.relations if r["type"] in ("EMPLOYED_BY", "DIRECTOR_OF", "OWNS") and r["from"] == self.speaker}
        return None if mine and (not firms or any(x.id in mine for x in firms)) else m.start()

    def _tells_a_tie(self, text: str) -> int | None:
        """Where a sentence tells of somebody's kinship, share or post at the head of a company, if the speaker tells it of
        others: 'Saidova is the sister of his wife'. It is hearsay, so no fact is made of it, and a person is shown the line."""
        flat = re.sub(A, "'", re.sub(r"[\"«»“”„]", " ", text))
        firms, inside = bool(self.names.companies_in(text)), self._spans(text, True)
        named = any(p.id is None or p.id != self.speaker for p in self.people_in(text)) or any(not any(a <= m.start() < b for a, b in inside) and not days(m.group(0), self.head.said_on) for m in _A_NAME.finditer(text))
        for a, b in (x for c, d in clauses(flat) for x in _but(flat, c, d)):
            part = flat[a:b]
            denied = _NOT.search(part) or _UZ_NOT.search(part) or _WHETHER.match(part)
            for pat, enough in ((_KIN, named), (_SHARE, named or firms or bool(_SOMEBODY.search(part))), (_HEADS, named and firms)):
                for m in pat.finditer(part):
                    before = part[:m.start()]
                    he = pat is _KIN and any(len(before[x.end():].split()) <= 4 for x in _SOMEBODY.finditer(before))
                    if (enough or he) and not denied and not (pat is _KIN and _BESIDE.search(re.sub(r"(?<!\w)(?:они|мы|оба|обе)\s+со?\s", "", " ".join(before.split()[-3:]), flags=re.I))):
                        return a + m.start()
        return None

    def _confirmed(self, before: list[Draft], asked: Draft | None, unit: "_UnitState", drafts: list[Draft], u: Unit, text: str, s: int) -> None:
        """'Yes': to 'Were you at the warehouse at three?' the speaker says what the question says; to 'The CFO's office,
        here?' it gives the place of the meeting spoken of before."""
        q = u.question.text if u.question else ""
        if not q:
            return
        rest = text[_YES.match(text).end():]
        if _NOT.search(rest) or _UNSURE.search(rest) or re.match(r"\s*[,.;:–—-]*\s*(?:but|only|though|almost|but only|но|только|правда|почти|lekin|ammo|faqat|deyarli)(?!\w)", rest, re.I):
            return                                                      # 'Yes, but not at ten', 'Yes, I think so'
        last = sentences(q)[-1]
        ask = q[last[0]:last[1]]
        open_ended = re.search(r"(?<!\w)(?:when|where|who|what|why|how|which|когда|где|кто|что|почему|как|куда|откуда|qachon|qayer\w*|kim\w*|nima\w*|nega|qanday)(?!\w)", ask, re.I)
        if asked and asked.kind != "LANDED" and asked.people and not open_ended and not (_NOT.search(ask) and not re.match(r"\s*(?:did|were|was|have|is|are)n", ask, re.I)):
            asked.clock, asked.line, asked.lines, asked.said = self.clock_of(ask, asked.kind, asked.place), u.answer.line(s), {u.answer.line(s)}, ask
            drafts.append(asked)
            unit.stands(asked)
            return
        if before and before[-1].place is None and before[-1].whose and not has_verb(ask):
            ids = {p.id for p in self.names.places_in(ask) if p.id}
            if len(ids) == 1:
                before[-1].place = next(iter(ids))

    def _who_else(self, q: str, u: Unit, drafts: list[Draft], before: list[Draft]) -> None:
        """'Who signed for the seller?' - 'Their director, Ms Yusupova': she took part in the signing spoken of before."""
        m = re.search(r"(?<!\w)(?:who|кто|kim)(?!\w)", q, re.I)
        if not m or not before:
            return
        d = next((x for x in reversed(before) if x not in drafts), before[-1])
        kind = next((k for k, pat in _KINDS if pat.search(q[m.end():])), None)
        if d.kind not in ("SIGNATURE", "MEETING") or not (kind == d.kind or re.search(r"(?<!\w)(?:else|with you|there|present|ещё|еще|с вами|там|yana|siz bilan)(?!\w)", q, re.I)):
            return
        s, e = sentences(u.answer.text)[0]
        text = u.answer.text[s:e]
        for p in self._named(text):
            if not _NOT.search(text) and not _PLAN.search(text):
                d.people.setdefault(p, _ROLES[d.kind])

    def _denies_question(self, q: str, u: Unit, unit: "_UnitState", line: int) -> bool:
        """A bare 'No' to 'Are you related to her?', 'Do you own shares in X?', 'Do you know Mr X?'. Not to a question about
        somebody else, nor to one with a limit ('Did you know her well?', 'in 2019', 'with you that day')."""
        s, e = sentences(q)[-1]
        ask = q[s:e]
        first = sentences(u.answer.text)[0]
        if _LIMITED.search(ask) or clocks(ask) or days(ask, self.head.said_on) or re.search(r"(?<!\w)(?:still|well|closely|ещё|еще|хорошо|близко|yaxshi|yaqindan|hali(?: ham)?)(?!\w)", ask, re.I) \
                or _NOT.search(ask) and not re.match(r"\s*(?:did|were|was|have|is|are|do)n", ask, re.I) or _GAVE_UP.search(u.answer.text[first[0]:first[1]]) or not self._about_you(ask):
            return False
        named = [p for p in self.people_in(ask) if p.id and p.id != self.speaker]
        if any(self._belongs_to(ask, p) for p in named):
            return False                                                # 'Do you know Qodirova's sister?'
        if len(named) == 1 and (_KNOWS.search(ask[:named[0].start]) and re.match(r"\s*(?:personally|лично|before|раньше)?\s*\?", ask[named[0].end:], re.I) or _KNOWS_HIM.match(ask[named[0].end:])):
            self._deny("RELATED_TO", named[0].id, line)
            return True
        for relation, pat in _ASKED.items():
            if not pat.search(ask):
                continue
            target = "device:any_usb" if relation == "ISSUED_TO" else None
            if relation == "RELATED_TO":
                target = named[0].id if len(named) == 1 else unit.him(None, ask) if not named else None
            elif target is None:
                orgs = {c.id for t in (ask, q) for c in self.names.companies_in(t) if c.id}
                target = next(iter(orgs)) if len(orgs) == 1 else None
            if target:
                self._deny(relation, target, line)
                return True
        return False

    def _about_you(self, ask: str) -> bool:
        """Does a question ask about the one who answers, not 'your husband' or 'Nazarov'?"""
        flat = re.sub(A, "'", ask)
        if re.search(rf"(?<!\w)(?:your|ваш\w*) (?:\w+ )?(?:{_KINDRED}|{_MEN}|parents|family|colleagues?|жен[аыуе]|муж\w*|брат\w*|сестр\w*|мать|отец|сын\w*|доч\w*|коллег\w*)(?!\w)(?! of)", flat, re.I) and not re.search(r"(?<!\w)(?:you|вы|siz)(?!\w)", flat, re.I) \
                or re.search(r"(?:xotin|er|aka|uka|opa|singl|o'gl|qiz|ota|ona|do'st)(?:i)?ngiz", flat, re.I):
            return False
        return bool(re.search(r"(?<!\w)(?:you|yours|yourself|вы|вам|вас|вами|ваш\w*|siz\w*)(?!\w)", flat, re.I) or re.search(r"[а-яё](?:ете|ите|ёте)(?:сь)?(?!\w)", flat, re.I)
                    or self.names.forms.uzbek and re.search(r"(?:ingiz\w*|[a-z]siz(?:mi)?)(?!\w)", flat, re.I))

    def _admits(self, text: str, unit: "_UnitState", line: int) -> bool:
        """'She is a relative of my wife': a tie of the speaker's own. 'She is the sister of his wife' is somebody else's."""
        m = _TIE_SAID.search(text)
        if not m or _NOT.search(text[:m.end() + 8]) or _PLAN.search(text) or self.head.said_on is None or self.speaker is None:
            return False
        if not _MINE.search(re.sub(A, "'", text[max(0, m.start() - 40):m.end() + 30])) and (re.match(r"\s*(?:of|to|['’]s)(?!\w)|\s+(?!и\b|а\b|но\b)[а-яё]+|\s+[А-ЯЁ]", text[m.end():]) or re.search(r"['’ʻʼ‘]s\s|(?<!\w)(?:his|her|their|its)\s", m.group(0), re.I) or self._named(text[m.end():])):
            return False
        near = self._named(text)
        he = re.match(r"\s*(?:\w+\s+)?(he|she|он|она|u)(?!\w)", text, re.I)
        who = near[0] if len(near) == 1 else unit.him(None, he.group(1)) if not near and he else None
        if who is None or any(e["kind"] == "ADMISSION" and e["participants"][1]["id"] == who for e in self.events):
            return False
        self._add("ADMISSION", line, self._said_at(), [{"id": self.speaker, "role": "claimant"}, {"id": who, "role": "subject"}])
        return True

    # --- from drafts to facts ---
    def emit(self, d: Draft) -> None:
        window = None
        if d.clock is None and d.stretch:
            a, b = d.stretch
            window = ((a + b) // 2, (b - a) // 2)
        elif d.clock is None and d.part and d.day:
            window = (OFFICE_HOURS if d.kind == "IN_PERSON_FILING" else WINDOWS).get(d.part)
        weighty = d.kind in ("SIGNATURE", "IN_PERSON_FILING", "CREDENTIAL_SHARED") or d.kind == "MEETING" and d.place
        ok = bool(d.people) and self.speaker and d.day and (d.clock and len(d.clock.options) == 1 or window or d.clock is None and weighty)
        if ok and d.kind in ("IN_PERSON_FILING", "SIGHTING") and not (d.place or d.devices):
            ok = False
        if not ok:
            return
        if d.clock:
            minutes, precision = d.clock.options[0], max(d.clock.precision, 30 if d.unsure else 0)
        else:
            minutes, precision = window or (720, 720)
        when = f"{d.day.isoformat()}T{minutes // 60:02d}:{minutes % 60:02d}:00"
        off = self.f.offset(d.said, when)
        if off is None:
            self._left(d.line)
            return
        more: dict = {"location": d.place, "devices": d.devices, "contract": d.contract}
        if d.kind == "SIGNATURE" and d.contract:
            more["topic"] = "signing:" + d.contract
        if d.kind in ("DEPARTURE", "ARRIVAL") and d.place:
            more["topic"] = f"{d.kind.lower()}:{d.place.split(':', 1)[1]}:{d.day.isoformat()}"
        if d.kind == "FLIGHT":
            more["location"] = "flight:" + d.flight
            if d.lands:
                ld, lc, said = d.lands
                end = f"{ld.isoformat()}T{lc.options[0] // 60:02d}:{lc.options[0] % 60:02d}:00"
                if (z := self.f.offset(said, end)) and datetime.fromisoformat(end + z) > datetime.fromisoformat(when + off):
                    more["end_at"], precision = end + z, max(precision, lc.precision)
        event = {"kind": d.kind, "line": d.line, "quote": self.f.quote(d.line)}
        if kind_objection(event, self.f.lines):
            self._left(d.line)
            return
        for x in d.notes:
            if x not in self.read_as:
                self.read_as.append(x)
        d.taken = True
        self._add(d.kind, d.line, (when + off, precision), [{"id": k, "role": v} for k, v in d.people.items()], **more)


class _UnitState:
    """What is known while an answer or a point is read: its day, its place, who has been named."""

    def __init__(self, reader: StatementReader, question: str):
        self.r, self.question, self.text = reader, question, ""
        self.day: date | None = None
        self.place: str | None = None                           # what 'there' means
        self.sentence = 0                                       # the number of the sentence read now
        self.before_part = ""                                   # what stands in it before the clause read now
        self.doer: list[str] | None = None                      # who did what was told last
        self.doers = False
        self.stood: list[tuple] = []                            # who was where: (people, day, place, kind, at a time, sentence)
        self.towards: tuple[str, int] | None = None             # (place, sentence) a clause leads to that is no event: 'I took the bus to the site'
        self.named: list[str] = []
        self.someone = False                                    # a person without a name was spoken of last
        self.earlier: list[str] = []                            # who was named in the answer before

    def stands(self, d: Draft) -> None:
        """Keeps where the people of an event are after it."""
        if d.place and d.kind in ("SIGHTING", "ARRIVAL", "MEETING", "DEPARTURE") and "witness" not in d.people.values():
            self.stood.append((list(d.people), d.day, d.place, d.kind, bool(d.clock or d.stretch), self.sentence))

    def goes_to(self, part: str) -> None:
        """Keeps the place a clause speaks of, for 'there' in the next one."""
        found = [(self.r.names.way_of(part, p), p.id) for p in self.r.names.places_in(part) if p.id]
        for ways in (("at", "to"), ("from",)):
            if at := [x for way, x in found if way in ways]:
                self.place = self.r.last_place = at[-1]
                break
        if to := [x for way, x in found if way in ("to", "at")]:
            self.towards = (to[-1], self.sentence)

    def remember(self, text: str) -> None:
        for x in self.r._named(text):
            if x in self.named:
                self.named.remove(x)
            self.named.append(x)
        self.someone = self._someone_last(text, self.someone)

    def _someone_last(self, text: str, before: bool) -> bool:
        """Is the person spoken of last one without a name: 'I met Nazarov. A man came up to us.'?"""
        people = [p for p in self.r.people_in(text) if p.id != self.r.speaker]
        strangers = [m for m in _SOMEONE.finditer(text) if not any(re.fullmatch(r"\s*,?\s*(?:(?:Mr|Ms|Mrs)\.?\s*)?", text[m.end():p.start]) and p.start >= m.end() or p.end <= m.start() and re.fullmatch(r"\s*,?\s*", text[p.end:m.start()]) for p in people)]
        if not people and not strangers:
            return before
        return max((m.start() for m in strangers), default=-1) > max((p.start for p in people), default=-1)

    def others(self, sentence: str) -> list[str]:
        if self._someone_last(sentence, self.someone):
            return []                                           # 'I met the foreman. We left at six.'
        found = list(dict.fromkeys(self.named + self.r._named(sentence)))
        if not found and re.search(r"(?<!\w)(?:him|her|he|she|его|её|ее|ним|ней|нею|он|она|uni|unga|u|bu kishi)(?!\w)", self.question, re.I) and len(self.earlier) == 1:
            return self.earlier                                 # 'When did you last meet her?'
        return found

    def him(self, before: str | None, said: str = "") -> str | None:
        """Whom 'he' or 'she' means: in notes on an interview whoever acted last, else the interviewee; in the speaker's own
        words the only other person spoken of. Nobody if somebody without a name was spoken of after them, or if the
        surname says it is a man and the word a woman. `said`: the words with the pronoun."""
        m = _HE_SHE.search(said)
        sex = None if m is None else m.lastgroup
        ahead = self.text if before is None else before                 # what was said before the pronoun
        if before is None and m and (at := self.text.rfind(m.group(0))) >= 0:
            ahead = self.text[:at]
        if self._someone_last(ahead, self.someone) and not self.r.notes:
            return None
        if self.r.notes:
            found = self.doer if self.doer and len(self.doer) == 1 else [self.r.speaker] if before is not None else self.named[-1:] if len(self.named) == 1 else []
        else:
            found = list(dict.fromkeys(self.named + (self.r._named(before) if before else [])))
            if not found and (before is not None or _HIM.search(self.question) or _HIM.search(self.text)):
                found = self.earlier                            # 'And what is she to you?'
        found = [x for x in found if x and (sex is None or self.r.sex(x) in (None, sex))]
        return found[0] if len(found) == 1 else None


def read_statements(f: Reading, head: Head, speaker: str | None, case: Case) -> Statements:
    """The facts a person states in this document. `speaker`: the id the case gives the speaker."""
    return StatementReader(f, head, speaker, case).read()


__all__ = ["Case", "Head", "Statements", "clauses", "read_head", "read_statements", "units"]
