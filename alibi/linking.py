# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Who is who over the whole case (D45): 'KARIMOVA D.' in a door log, 'd.karimova' in the accounting system and
'Karimova Dilnoza Akmalovna' in the staff list.

The documents are read first, each on its own, with names as written. Then this module decides which written
names are one person, company or device, looking at all documents at once, so the order of the files does not
matter. It joins only what the letters or a document settle:

- a full name with the same full name, in any order and alphabet, with or without a patronymic;
- a login with the person a document gives it to;
- a name with initials, a login by its form, a bare surname, a company without its legal form: only if exactly
  one person or company of the case fits. Such a reading is a supposition ("the only one that fits"), so it is
  reported in `read_as`; if two fit, the name stays on its own with a warning."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .names import _initial, _initial_of, company, names_compatible, norm_name, same_company, same_word, words
from .reading import is_person_like

_CODE = re.compile(r"[A-Z]{1,4}-?\d{2,}(?:-\d+)*")
_REFS = ("location", "file", "contract", "from_account", "to_account", "claimant")


@dataclass
class _Who:
    id: str
    names: list[str] = field(default_factory=list)          # full names, or the only names there are
    short: list[str] = field(default_factory=list)          # names with initials, logins by their form
    logins: set[str] = field(default_factory=set)           # logins a document gives to this person
    codes: set[str] = field(default_factory=set)            # vendor codes, serial numbers, inventory tags
    members: set[tuple[int, str]] = field(default_factory=set)
    known: bool = False                                     # from the case a document is added to: keeps its id and name

    @property
    def all(self) -> list[str]:
        return list(dict.fromkeys([*self.names, *self.short, *sorted(self.logins), *sorted(self.codes)]))

    @property
    def label(self) -> str:
        """What a message calls it: a person the papers know only by a login has no full name."""
        return next(iter(self.all), self.id)


@dataclass
class Linked:
    documents: list[dict]                       # the extractions with the ids of the case
    entities: list[dict]                        # every entity of the case with all its names, without properties
    warnings: list[list[str]]                   # for each document
    read_as: list[list[tuple[str, str]]]        # for each document: (as written, who it is taken to be)


# --- people ---
def _compatible(a: str, b: str) -> bool:
    """names_compatible() with each word used once: the 'A.' of 'A. Aliev' is not the 'Aliev' of 'Rustam Aliev'."""
    if not names_compatible(a, b):
        return False
    short, long_ = sorted((words(a), words(b)), key=len)
    left = list(long_)
    for t in sorted(short, key=_initial):               # full words first, so that an initial does not take a surname
        hit = next((x for x in left if same_word(t, x)), None) or next(
            (x for x in left if (_initial(t) and _initial_of(t, x)) or (_initial(x) and _initial_of(x, t))), None)
        if hit is None:
            return False
        left.remove(hit)
    return _in_order(a, b) and _in_order(b, a)


def _in_order(a: str, b: str) -> bool:
    """Initials stand in the order of the names: 'Рахимов С. А.' is Санжар Алишерович, not Рахимов Алишер, and 'Aliev B.'
    is not Aliev Rustam Bakhtiyorovich. Said only of a name with one full word, its surname."""
    ws, others = words(a), words(b)
    full = [w for w in ws if not _initial(w)]
    at = next((i for i, w in enumerate(others) if not _initial(w) and same_word(w, full[0])), None) if len(full) == 1 else None
    if at is None:
        return True
    return all(_initial_of(x, y) or _initial_of(y, x) for x, y in zip((w for w in ws if _initial(w)), others[:at] + others[at + 1:]))


def _full(name: str) -> bool:
    return sum(not _initial(w) for w in words(name)) >= 2


def _same_person(a: str, b: str) -> bool:
    """Two full names of one person: no word contradicts, at least two are equal."""
    wa, wb = [w for w in words(a) if not _initial(w)], [w for w in words(b) if not _initial(w)]
    return _compatible(a, b) and sum(any(same_word(x, y) for y in wb) for x in wa) >= 2


def login_fits(login: str, name: str) -> bool:
    """'r.aliev', 'aliev.r', 'rustam_aliev', 'raliev', 'alievr', 'aliev' for 'Aliev Rustam Bakhtiyorovich'."""
    parts = [p for p in re.split(r"[._-]", re.sub(r"\d+$", "", login.lower())) if p]
    if len(parts) > 1:
        return any(not _initial(p) for p in parts) and _compatible(" ".join(parts), name)
    s = parts[0] if parts else ""
    cuts = [(s[:i], s[i:]) for i in (1, 2)] + [(s[-i:], s[:-i]) for i in (1, 2)]
    return len(s) >= 4 and _compatible(s, name) or any(
        len(rest) >= 4 and _initial(first) and _compatible(f"{first} {rest}", name) for first, rest in cuts)


def _people(docs: list[dict], who: list[_Who], warn, note) -> dict[tuple[int, str], _Who]:
    full, short = [], []
    for d, raw in enumerate(docs):
        for e in raw["entities"]:
            if e["type"] == "Person":
                login = e["props"].get("login")
                by_login = bool(login) and norm_name(e["name"]) == norm_name(login)
                (full if _full(e["name"]) and not by_login else short).append((d, e, login, by_login))
    at: dict[tuple[int, str], _Who] = {}

    def join(w: _Who, d: int, e: dict, name: str | None, login: str | None) -> None:
        if name and name not in w.names and name not in w.short:
            (w.names if _full(name) else w.short).append(name)
        if login:
            w.logins.add(login)
        w.members.add((d, e["id"]))
        at[d, e["id"]] = w

    # full names, those with the most words first: 'Malika Yusupova' then meets every patronymic there is
    for d, e, login, _ in sorted(full, key=lambda x: -len(words(x[1]["name"]))):
        name = e["name"]
        fits = [w for w in who if w.names and any(_same_person(name, n) for n in w.names) and all(_compatible(name, n) for n in w.names)
                # two rows of one list with one name and different logins are two people
                and not any(k == d and login and w.logins and login not in w.logins for k, _ in w.members)]
        if len(fits) > 1:
            same = [w for w in fits if any(sorted(words(n)) == sorted(words(name)) for n in w.names)]
            if len(same) != 1:
                warn(d, f"'{name}' fits {' and '.join(w.label for w in fits[:3])}: kept as a separate person")
            fits = same
        w = fits[0] if len(fits) == 1 else _Who(e["id"])
        if len(fits) != 1:
            who.append(w)
        join(w, d, e, name, login)

    rest: list[_Who] = [w for w in who if not w.names]
    for d, e, login, by_login in short:
        name = e["name"]
        stated = [w for w in who if login and login in w.logins]
        if by_login:
            fits = stated or [w for w in who if w.names and any(login_fits(login, n) for n in w.names)]
        else:
            fits = [w for w in who if w.names and any(_compatible(name, n) for n in w.names)]
            fits = [w for w in fits if w in stated] or fits
        if len(fits) == 1:
            if not stated:
                note(d, name, fits[0])
            join(fits[0], d, e, None if by_login else name, login)
            continue
        if len(fits) > 1:
            warn(d, f"'{name}' fits {' and '.join(w.label for w in fits[:3])}: kept as a separate person")
        # nobody of the case has this name in full: the same short name, or the login of the same form, is one person
        twins = [w for w in rest if any(sorted(words(n)) == sorted(words(name)) for n in w.short) or login and login in w.logins
                 or not fits and (any(login_fits(x, name) for x in w.logins) if not by_login else any(len(words(n)) > 1 and login_fits(login, n) for n in w.short))]
        w = twins[0] if len(twins) == 1 else _Who(e["id"])
        if len(twins) != 1:
            who.append(w)
            rest.append(w)
        join(w, d, e, None if by_login else name, login)
    return at


# --- companies ---
# one legal form in several languages: a company is 'МЧЖ' in its own papers and 'LLC' in an English contract.
# 'X LLC' and 'X Ltd', both English, stay two companies.
_TRANSLATED = {"ooo": {"llc", "ltd"}, "osoo": {"llc", "ltd"}, "too": {"llc", "ltd"}, "mchj": {"llc", "ltd"}, "ao": {"jsc"}, "aj": {"jsc"}, "oao": {"jsc", "ojsc"},
               "zao": {"jsc", "cjsc"}, "pao": {"jsc", "pjsc"}}


def _same_form(a: str, b: str) -> bool:
    x, y = _TRANSLATED.get(a, {a}), _TRANSLATED.get(b, {b})
    return a == b or a in y or b in x or a in _TRANSLATED and b in _TRANSLATED and bool(x & y)


def _in_translation(a: str, b: str) -> bool:
    return same_company(a, b, form=False) and _same_form(company(a)[1], company(b)[1])


def _initials_of(name: str) -> str:
    return "".join(w[0] for w in words(" ".join(company(name)[0])) if w).upper()


def _companies(docs: list[dict], who: list[_Who], people: list[_Who], warn, note) -> dict[tuple[int, str], _Who]:
    at: dict[tuple[int, str], _Who] = {}
    formed, bare = [], []
    for d, raw in enumerate(docs):
        for e in raw["entities"]:
            if e["type"] == "Organization":
                names = [n for n in [e["name"], *e["aliases"]] if not _CODE.fullmatch(n)]
                codes = {n for n in [e["name"], *e["aliases"]] if _CODE.fullmatch(n)}
                (formed if any(company(n)[1] for n in names) else bare).append((d, e, names, codes))

    def join(w: _Who, d: int, e: dict, names: list[str], codes: set[str]) -> None:
        for n in names:
            if n not in w.names and n not in w.short:
                (w.names if company(n)[1] or len(company(n)[0]) > 1 else w.short).append(n)
        w.codes |= codes
        w.members.add((d, e["id"]))
        at[d, e["id"]] = w

    for d, e, names, codes in formed:
        fits = [w for w in who if any(same_company(a, b) for a in names if company(a)[1] for b in w.names)]
        if not fits and len(other := [w for w in who if any(_in_translation(a, b) for a in names if company(a)[1] for b in w.names if company(b)[1])]) == 1:
            fits = other
            note(d, e["name"], other[0])
        w = next((x for x in fits if x.known), fits[0] if fits else None)
        if w is None:
            w = _Who(e["id"])
            who.append(w)
        for other in fits:                                  # a document that gives both names makes two into one
            if other is not w and not other.known:
                who.remove(other)
                w.names += [n for n in other.names if n not in w.names]
                w.short += [n for n in other.short if n not in w.short]
                w.codes |= other.codes
                w.members |= other.members
                at.update({m: w for m in other.members})
        join(w, d, e, names, codes)

    for d, e, names, codes in bare:
        name = e["name"]
        by_code = [w for w in who if codes & w.codes]
        same = [w for w in who if any(same_company(a, b, form=False) for a in names for b in w.names)]
        fits = by_code if len(by_code) == 1 else same
        person = [] if fits or not is_person_like(name) or not _full(name) else [p for p in people if any(_same_person(name, n) for n in p.names)]
        if len(person) == 1:                                # a counterparty without a form that is a person of the case
            person[0].members.add((d, e["id"]))
            at[d, e["id"]] = person[0]
            continue
        if not fits and names:
            letters = [norm_name(n).replace(" ", "").upper() for n in names]
            fits = [w for w in who if any(re.fullmatch(r"[^\W\d_]{2,6}", x) and x in {_initials_of(n) for n in w.names if company(n)[1]} for x in letters)]
            first = company(name)[0]
            if not fits and len("".join(first)) >= 5:       # 'Kestrel' for 'Kestrel Supply LLC'
                fits = [w for w in who if any(len(ws := company(n)[0]) > len(first) and all(map(same_word, first, ws)) for n in w.names if company(n)[1])]
            if len(fits) == 1:
                note(d, name, fits[0])
        elif len(fits) == 1 and not by_code and company(fits[0].names[0])[1]:
            note(d, name, fits[0])
        if len(fits) > 1:
            warn(d, f"'{name}' fits {' and '.join(w.label for w in fits[:3])}: kept as a separate company")
        w = fits[0] if len(fits) == 1 else _Who(e["id"])
        if len(fits) != 1:
            who.append(w)
        join(w, d, e, names, codes)
    return at


def _things(docs: list[dict], who: list[_Who], label: str) -> dict[tuple[int, str], _Who]:
    """Devices by host name, serial number or inventory tag; files, accounts and contracts by their id."""
    at: dict[tuple[int, str], _Who] = {}
    for d, raw in enumerate(docs):
        for e in raw["entities"]:
            if e["type"] != label:
                continue
            keys = {k.lower() for k in (e["props"].get("hostname"), e["props"].get("serial"), e["id"].split(":", 1)[1],
                                        *(a for a in e["aliases"] if re.search(r"\d", a) and " " not in a)) if k} if label == "Device" else {e["id"]}
            fits = [w for w in who if w.codes & keys]
            w = fits[0] if fits else _Who(e["id"])
            if not fits:
                who.append(w)
            for other in fits[1:]:
                who.remove(other)
                w.names += [n for n in other.names if n not in w.names]
                w.codes |= other.codes
                w.members |= other.members
                at.update({m: w for m in other.members})
            w.codes |= keys
            if e["name"] not in w.names:
                w.names.append(e["name"])
            w.short += [a for a in e["aliases"] if a not in w.short]
            w.members.add((d, e["id"]))
            at[d, e["id"]] = w
    if label == "Account":
        _join_ibans(who, at)
    return at


_IBAN = re.compile(r"acct:[a-z]{2}\d{2}([a-z0-9]{11,30})")          # country, check digits, the number of the account itself


def _join_ibans(who: list[_Who], at: dict[tuple[int, str], _Who]) -> None:
    """'UZ20 2020 8000 5555 0000 3003' in one paper and '2020 8000 5555 0000 3003' in another are one account: an IBAN
    is the whole number with a country and two check digits before it. Two IBANs with one number inside stay apart."""
    inside: dict[str, list[_Who]] = {}
    for w in who:
        for number in {m[1] for c in w.codes if (m := _IBAN.fullmatch(c))}:
            inside.setdefault("acct:" + number, []).append(w)
    for code, ibans in inside.items():
        bare = next((w for w in who if code in w.codes), None)
        if bare is None or len(ibans) > 1 or ibans[0] is bare or (bare.known and ibans[0].known):
            continue
        keep, other = (ibans[0], bare) if ibans[0].known else (bare, ibans[0])
        who.remove(other)
        keep.names += [n for n in other.names if n not in keep.names]
        keep.short += [n for n in other.short if n not in keep.short]
        keep.codes |= other.codes
        keep.members |= other.members
        at.update({m: keep for m in other.members})


# --- the case ---
def _shown(w: _Who, label: str) -> str:
    """The name to show: the fullest, rather in mixed case, the earlier of two equal ones."""
    if label == "Organization":
        key = [(bool(company(n)[1]), not all(x.isupper() for x in re.findall(r"[^\W\d_]+", n) if norm_name(x) in map(norm_name, company(n)[0]))) for n in w.names]
    else:
        key = [(len(words(n)), not n.isupper()) for n in w.names]
    if w.names:
        return w.names[max(range(len(key)), key=lambda i: (key[i], -i))]
    return max(w.short, key=lambda n: len(words(n)), default=None) or next(iter(sorted(w.logins | w.codes)), w.id)


def _new_id(label: str, name: str) -> str:
    if label == "Organization":
        ws, form = company(name)
        return "org:" + "_".join([*norm_name(" ".join(ws)).split(), *([form] if form else [])])
    return "person:" + "_".join(norm_name(name).replace("-", " ").split())


def _known_groups(known: list[dict]) -> dict[str, list[_Who]]:
    groups: dict[str, list[_Who]] = {k: [] for k in ("Person", "Organization", "Device", "File", "Account", "Contract")}
    for e in known:
        if e["type"] not in groups:
            continue
        w = _Who(e["id"], known=True)
        for n in [e["name"], *(e.get("aliases") or [])]:
            if e["type"] == "Person":
                is_login = bool(re.fullmatch(r"[a-z][a-z0-9]*(?:[._-][a-z0-9]+)?", n))
                (w.logins.add if is_login else (w.names if _full(n) else w.short).append)(n)
            elif e["type"] == "Organization":
                for x in dict.fromkeys([n, re.sub(r"\s*\([^()]*\)", "", n).strip() or n]):        # 'Fuelnet Cards (agency)' is also 'Fuelnet Cards'
                    (w.codes.add if _CODE.fullmatch(x) else (w.names if company(x)[1] or len(company(x)[0]) > 1 else w.short).append)(x)
            else:
                w.names.append(n)
                w.codes |= {e["id"]} if e["type"] != "Device" else {n.lower(), e["id"].split(":", 1)[1]}
        groups[e["type"]].append(w)
    return groups


def match_entities(entities: list[dict], known: list[dict]) -> dict[str, str]:
    """Which entity of `known` each of `entities` is, by name, login or number: {id: id}. To compare two readings
    of one case, whose ids differ ('person:aliev_rustam_bakhtiyorovich' and 'person:rustam_aliev')."""
    groups, quiet = _known_groups(known), lambda *a: None
    docs = [{"entities": [{**e, "aliases": e.get("aliases") or [], "props": e.get("props") or {}} for e in entities]}]
    at = _people(docs, groups["Person"], quiet, quiet)
    at |= _companies(docs, groups["Organization"], groups["Person"], quiet, quiet)
    for label in ("Device", "File", "Account", "Contract"):
        at |= _things(docs, groups[label], label)
    return {eid: w.id for (_, eid), w in at.items() if w.known}


def link(docs: list[dict], known: list[dict] = ()) -> Linked:
    """`docs`: extractions of one case as reading.Reading.raw() gives them. `known`: the entities of the case the
    documents are added to ({id, type, name, aliases}); they keep their ids and names."""
    warnings, read_as = [[] for _ in docs], [[] for _ in docs]
    notes: list[tuple[int, str, _Who]] = []

    def warn(d, text):
        if text not in warnings[d]:
            warnings[d].append(text)

    def note(d, written, w):
        if not any(a == d and b == written for a, b, _ in notes):
            notes.append((d, written, w))

    groups = _known_groups(known)
    at = _people(docs, groups["Person"], warn, note)
    at |= _companies(docs, groups["Organization"], groups["Person"], warn, note)
    for label in ("Device", "File", "Account", "Contract"):
        at |= _things(docs, groups[label], label)

    # an id for each, from the name shown; two of one name (namesakes) get a number
    entities, taken = [], {w.id for g in groups.values() for w in g if w.known}
    for label, g in groups.items():
        for w in g:
            shown = _shown(w, label) if label in ("Person", "Organization") else w.names[0]
            if not w.known:
                eid = _new_id(label, shown) if label in ("Person", "Organization") else w.id
                n = 2
                while eid in taken:
                    eid, n = re.sub(r"~\d+$", "", eid) + f"~{n}", n + 1
                w.id = eid
                taken.add(eid)
            entities.append({"id": w.id, "type": label, "name": shown,
                             "aliases": [n for n in (w.all if label in ("Person", "Organization") else [*w.names[1:], *w.short]) if n != shown]})
    shown = {e["id"]: e["name"] for e in entities}
    for d, written, w in notes:
        if written != shown[w.id]:
            read_as[d].append((written, shown[w.id]))

    numbers = {re.sub(r"[^\w]+", " ", norm_name(e["name"])).strip(): e["id"] for e in entities if e["type"] == "Contract"}
    return Linked([_rewrite(raw, {k[1]: w for k, w in at.items() if k[0] == d}, shown, numbers) for d, raw in enumerate(docs)], entities, warnings, read_as)


def _rewrite(raw: dict, who: dict[str, _Who], shown: dict[str, str], contracts: dict[str, str]) -> dict:
    """An extraction with the ids of the case instead of its own."""
    def new(x):
        return who[x].id if x in who else x

    ents: dict[str, dict] = {}
    for e in raw["entities"]:
        eid = new(e["id"])
        label = "Person" if eid.startswith("person:") else e["type"]
        out = ents.setdefault(eid, {"id": eid, "type": label, "name": shown.get(eid, e["name"]), "aliases": [], "props": {}})
        out["aliases"] += [a for a in [e["name"], *e["aliases"]] if a != out["name"] and a not in out["aliases"]]
        for k, v in e["props"].items():
            out["props"].setdefault(k, v)
    rels = {}
    for r in raw["relations"]:
        a, b = new(r["from"]), new(r["to"])
        if a != b:
            rels.setdefault((r["type"], a, b), {**r, "from": a, "to": b})
    events = []
    for ev in raw["events"]:
        ev = dict(ev)
        text = ev.pop("_text", "")
        parts = [(new(p["id"]), p["role"]) for p in ev.get("participants") or []]
        ev["participants"] = [{"id": i, "role": role} for i, role in dict.fromkeys(parts)]
        for f in _REFS:
            if ev.get(f):
                ev[f] = new(ev[f])
        if ev.get("devices"):
            ev["devices"] = list(dict.fromkeys(map(new, ev["devices"])))
        if isinstance(ev.get("denies"), dict):
            ev["denies"] = {**ev["denies"], "target": new(ev["denies"].get("target"))}
        if text and not ev.get("contract"):
            flat = f" {re.sub(r'[^\w]+', ' ', norm_name(text))} "
            named = {eid for number, eid in contracts.items() if f" {number} " in flat}
            if len(named) == 1:
                ev["contract"] = next(iter(named))
        events.append(ev)
    return {**raw, "entities": list(ents.values()), "relations": list(rels.values()), "events": events}


__all__ = ["Linked", "link", "login_fits", "match_entities"]
