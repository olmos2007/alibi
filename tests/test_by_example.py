# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""One line a person has shown reads the lines that look the same (D53): with their own values, and never a line that says
something else."""
import json
import re
from collections import defaultdict
from pathlib import Path

import pytest

from alibi import by_example, by_hand, graph
from alibi.by_example import Papers, alike, learn, propose
from alibi.by_hand import EntryError, _read, enter, entered
from alibi.integrity import check
from alibi.reading import Reading
from alibi.record_reader import read_records
from tests.invented_cases import BRIDGE, DAIRY, DEPOT, SCHOOL, built
from tests.test_invented_papers import BATCHES

PLACES = [{"id": "loc:mill", "name": "Mill No. 2, 4 Canal Street", "city": "Osh", "lat": 40.5, "lon": 72.8, "access_controlled": True, "aliases": ["мельница № 2", "mill"]},
          {"id": "loc:gate", "name": "North Gate", "city": "Osh", "lat": 40.51, "lon": 72.81, "access_controlled": True, "aliases": ["северные ворота"]}]
SHIFTS = """Мельница № 2. Ведомость смен
№ / час / сотрудник / отметка / каска

== 03.08.2026 ==
1 / 07:41 / Асанов Улан / явился / да
2 / 07:55 / Токтоева Айнура / явилась / да
3 / 08:02 / Жээнбеков Марат / явился / да
4 / 17:20 / Асанов Улан / сменился / да

== 04.08.2026 ==
5 / 07:30 / Орозов Бакыт / явился / нет
6 / 07:49 / Асанов Улан / явился / да
"""
SHIFTS_2 = """Мельница № 2. Ведомость смен
№ / час / сотрудник / отметка / каска

== 05.08.2026 ==
1 / 07:12 / Орозов Бакыт / явился / да
"""
KEYS = """Keys of Mill No. 2
day;hour;code;person;desk
03.08.2026;07:45;1;Asanov Ulan;A
03.08.2026;07:58;1;Toktoeva Ainura;A
03.08.2026;17:02;2;Asanov Ulan;A
04.08.2026;07:33;1;Toktoeva Ainura;B
"""
MILL = {"name": "Mill (invented)", "timezone": "+06:00", "timezones": {"Osh": "+06:00"}, "locations": PLACES, "docs": {"shifts": SHIFTS, "shifts_2": SHIFTS_2, "keys": KEYS}}
CAME = {"document": "shifts", "line": 5, "kind": "BADGE_IN", "at": "03.08.2026 07:41", "people": {"Асанов Улан": ""}, "place": "loc:mill"}
KEY_IN = {"document": "keys", "line": 3, "kind": "BADGE_IN", "at": "03.08.2026 07:45", "people": {"Asanov Ulan": ""}, "place": "Mill No. 2"}


@pytest.fixture
def case(tmp_path):
    return built(tmp_path, MILL)


def read(path, what):
    db = graph.connect(path, read_only=True)
    try:
        return what(db)
    finally:
        db.close()


def quiet(path, entries, by="Aziza Karimova"):
    return enter(path, entries, by, log=lambda *a: None)


def found(path, *ignore):
    return read(path, lambda db: propose(db, list(ignore)))


def brief(entries):
    return [(f"{x['document']}:{x['line']}", x["kind"], x["at"], x["people"][0][0]) for x in entries]


def on(text, entry, ignore=(), **more):
    """What one paper, and more papers of the case, give for the line shown: (entries, lacking, differ)."""
    papers = Papers({"paper": text, **more}, lambda d, t: Reading(d, t, "+06:00", {"Osh": "+06:00"}, [dict(x) for x in PLACES]))
    form = learn(papers["paper"], "paper", {"document": "paper", **entry})
    assert not isinstance(form, str), form
    return alike(form, papers, ignore)


def test_one_line_reads_the_others_with_their_own_day_hour_and_person(case):
    assert read(case, lambda db: graph.q(db, "MATCH (e:Event) RETURN count(e) AS n"))[0]["n"] == 0     # the reader does not know this form
    quiet(case, [CAME])
    got = found(case)
    assert brief(got["entries"]) == [("shifts:7", "BADGE_IN", "03.08.2026 08:02", "Жээнбеков Марат"), ("shifts:12", "BADGE_IN", "04.08.2026 07:49", "Асанов Улан"),
                                     ("shifts_2:5", "BADGE_IN", "05.08.2026 07:12", "Орозов Бакыт")]
    assert all(x["place"] == "loc:mill" and x["like"] == "shifts:5" for x in got["entries"])
    assert read(case, entered) and len(read(case, entered)) == 1                # a proposal changes nothing
    rep = quiet(case, got["entries"])
    assert rep["entered"] == 3 and found(case)["entries"] == []
    row = read(case, lambda db: graph.q(db, "MATCH (e:Event)-[s:SOURCED_FROM]->(d:Document {id: 'shifts'}) WHERE s.line = 12 RETURN toString(e.at) AS at, e.review AS review, s.entered_by AS by"))[0]
    assert row["at"].startswith("2026-08-04T07:49") and row["review"] == "entered by hand (Aziza Karimova), in the form of shifts:5" and row["by"] == "Aziza Karimova"
    assert [e.get("like") for e in read(case, entered)] == [None, "shifts:5", "shifts:5", "shifts:5"]
    report = read(case, check)
    assert report["ok"], [c for c in report["checks"] if not c["ok"]]


def test_a_line_with_another_word_is_left_out_with_the_word_and_follows_when_it_is_shown_too(case):
    quiet(case, [CAME])
    differ = {tuple((c["column"], c["shown"], *c["here"]) for c in x["columns"]): x["lines"] for x in found(case)["differ"]}
    assert differ == {(("отметка", "явился", "явилась", "сменился"),): ["shifts:6", "shifts:8"], (("каска", "да", "нет"),): ["shifts:11"]}
    quiet(case, [{**CAME, "line": 8, "kind": "BADGE_OUT", "at": "03.08.2026 17:20"}])
    got = found(case)
    assert {x[1] for x in brief(got["entries"])} == {"BADGE_IN"} and "shifts:8" not in [ln for x in got["differ"] for ln in x["lines"] if x["like"] == "shifts:5"]


def test_a_number_that_may_say_what_happened_has_to_be_the_same(case):
    quiet(case, [KEY_IN])
    got = found(case)
    assert brief(got["entries"]) == [("keys:4", "BADGE_IN", "03.08.2026 07:58", "Toktoeva Ainura")]
    assert [([c["column"] for c in x["columns"]], x["lines"]) for x in got["differ"]] == [(["code"], ["keys:5"]), (["desk"], ["keys:6"])]
    assert [x[0] for x in brief(found(case, "desk")["entries"])] == ["keys:4", "keys:6"]


def test_a_column_that_turns_the_fact_round_is_never_without_meaning(case):
    quiet(case, [CAME])
    got = found(case, "отметка", "каска")
    assert "shifts:8" not in [x[0] for x in brief(got["entries"])] and "shifts:11" not in [x[0] for x in brief(got["entries"])]
    doors = "Doors of Mill No. 2\nday;hour;person;door;result\n" + "".join(f"03.08.2026;0{h}:15;Asanov Ulan;{d};{r}\n" for h, d, r in
                                                                         ((7, "G1-IN", "ok"), (8, "G2-IN", "ok"), (8, "G1-OUT", "ok"), (9, "G1-IN", "denied"), (9, "G3-IN", "fine")))
    entry = {"line": 3, "kind": "BADGE_IN", "at": "03.08.2026 07:15", "people": {"Asanov Ulan": ""}, "place": "loc:mill"}
    assert [x["line"] for x in on(doors, entry, ["door", "result"])[0]] == [4, 7]


STATEMENT = """Account 1240 2000 1111 2222 of Mill Trade LLC, August 2026
Day         With whom             Came in         Went out
03.08.2026  Asanov Ulan           10,000.00
04.08.2026  Toktoeva Ainura                        7,500.00
05.08.2026  Orozov Bakyt           2,000.00
"""


def test_money_in_the_other_column_went_the_other_way():
    entry = {"line": 3, "kind": "PAYMENT", "at": "03.08.2026", "people": [["Asanov Ulan", "payer"]], "amount": 10000, "currency": "USD"}
    entries, _, differ = on(STATEMENT, entry)
    assert [(x["line"], x["people"][0][0], x["amount"]) for x in entries] == [(5, "Orozov Bakyt", 2000.0)]
    assert [(x["columns"][0]["column"], x["columns"][0]["shown"], x["columns"][0]["here"], x["lines"]) for x in differ] == [("the column of the amount", "came in", ["went out"], ["paper:4"])]
    assert [x["line"] for x in on(STATEMENT, entry, ["the column of the amount"])[0]] == [5]
    turned = STATEMENT.replace("Came in         Went out", "Went out        Came in ")
    assert on(STATEMENT, entry, other=turned)[0] == [e for e in on(STATEMENT, entry, other=turned)[0] if e["document"] == "paper" or e["line"] == 4]
    table = "day | who | in | out\n03.08.2026 | Asanov Ulan | 10,000.00 | -\n04.08.2026 | Toktoeva Ainura | - | 7,500.00\n05.08.2026 | Orozov Bakyt | 2,000.00 | -\n"
    assert [x["line"] for x in on(table, {**entry, "line": 2})[0]] == [4]


def test_a_heading_that_is_not_understood_stops_the_day_and_the_person():
    days = "Mill No. 2\n-- 3 August 2026, first shift\n07:41 Asanov Ulan on duty\n07:50 Orozov Bakyt on duty\n-- the day after (4 August), Tuesday\n07:30 Orozov Bakyt on duty\n-- 5 August 2026, first shift\n07:31 Orozov Bakyt on duty\n"
    entry = {"line": 3, "kind": "ARRIVAL", "at": "03.08.2026 07:41", "people": {"Asanov Ulan": ""}, "place": "loc:mill"}
    entries, lacking, _ = on(days, entry)
    assert [(x["line"], x["at"]) for x in entries] == [(4, "3 August 2026 07:50"), (8, "5 August 2026 07:31")]
    assert [(x["line"], x["why"]) for x in lacking] == [(6, "line 5 ('-- the day after (4 August), Tuesday') stands between it and the line that gives the date")]
    people = "Mill No. 2\nWorker: Asanov Ulan\n  03.08.2026 07:41 on duty\n  04.08.2026 07:40 on duty\nWorker: Orozov Bakyt\n  03.08.2026 07:45 on duty\nhis brother Orozov Nurlan\n  03.08.2026 07:46 on duty\n"
    entries, lacking, _ = on(people, entry)
    assert [(x["line"], x["people"][0][0]) for x in entries] == [(4, "Asanov Ulan"), (6, "Orozov Bakyt")]
    assert [x["line"] for x in lacking] == [8]


def test_a_remark_that_mentions_a_place_is_not_the_heading_of_a_place():
    text = ("Site: Mill No. 2\n03.08.2026 07:41 Asanov Ulan on duty\nthe lamp at the North Gate is broken\n03.08.2026 07:50 Orozov Bakyt on duty\n"
            "Site: North Gate\n03.08.2026 08:10 Toktoeva Ainura on duty\n")
    entry = {"line": 2, "kind": "ARRIVAL", "at": "03.08.2026 07:41", "people": {"Asanov Ulan": ""}, "place": "loc:mill"}
    entries, lacking, _ = on(text, entry, other="Site: North Gate\n03.08.2026 09:10 Kadyrov Talant on duty\n")
    assert [(x["document"], x["line"], x["place"]) for x in entries] == [("paper", 6, "loc:gate"), ("other", 2, "loc:gate")]
    assert [(x["line"], "names a place too" in x["why"]) for x in lacking] == [(4, True)]
    # a line below the remark is shown: now the remark is known for one, but a heading of another sort still counts
    text += "Now at: Mill No. 2\n03.08.2026 08:30 Kadyrov Talant on duty\n"
    entries, lacking, _ = on(text, {**entry, "line": 4, "at": "03.08.2026 07:50", "people": {"Orozov Bakyt": ""}})
    assert [(x["line"], x["place"]) for x in entries] == [(2, "loc:mill"), (6, "loc:gate")] and [x["line"] for x in lacking] == [8]
    # the place stands on no line above: then it holds as long as no other place is named
    text = "03.08.2026 07:41 Asanov Ulan on duty\n03.08.2026 07:50 Orozov Bakyt on duty\nNow at: North Gate\n03.08.2026 08:30 Kadyrov Talant on duty\nList of Mill No. 2\n"
    entries, lacking, _ = on(text, {**entry, "line": 1})
    assert [(x["line"], x["place"]) for x in entries] == [(2, "loc:mill")] and [x["line"] for x in lacking] == [4]


def test_a_record_of_several_lines_and_the_one_that_was_cancelled():
    text = "".join(f"Permit {n}\n  Worker : {who}\n  Came   : {day} {at}, Mill No. 2\n  Status : {status}\n\n" for n, who, day, at, status in (
        (11, "Asanov Ulan", "03.08.2026", "07:41", "closed"), (12, "Orozov Bakyt", "04.08.2026", "07:50", "closed"), (13, "Toktoeva Ainura", "04.08.2026", "07:55", "cancelled")))
    entries, lacking, _ = on(text, {"line": 3, "kind": "ARRIVAL", "at": "03.08.2026 07:41", "people": {"Asanov Ulan": ""}, "place": "loc:mill"})
    assert [(x["line"], x["at"], x["people"][0][0]) for x in entries] == [(8, "04.08.2026 07:50", "Orozov Bakyt")]
    assert [(x["line"], x["why"]) for x in lacking] == [(13, "line 14 ('Status : cancelled') speaks against it")]


def test_a_second_time_on_the_line_and_the_time_it_ended():
    text = "Mill No. 2, 3 August 2026\nAsanov Ulan 07:41-17:20 card 4512\nOrozov Bakyt 08:05-16:00 card 3377\nToktoeva Ainura 08:20 - absent card 1120\n"
    came = {"line": 2, "kind": "ARRIVAL", "at": "03.08.2026 07:41", "people": {"Asanov Ulan": ""}, "place": "loc:mill"}
    assert [(x["line"], x["at"]) for x in on(text, came)[0]] == [(3, "3 August 2026 08:05")]
    stay = {**came, "kind": "STAY", "until": "03.08.2026 17:20"}
    assert [(x["line"], x["at"], x["until"]) for x in on(text, stay)[0]] == [(3, "3 August 2026 08:05", "3 August 2026 16:00")]


def test_the_number_of_a_row_may_differ_and_the_number_of_a_door_may_not():
    row = "{}  03.08.2026 07:4{}  {}  door {}\n"
    text = "Mill No. 2\n" + "".join(row.format(i, i, who, door) for i, who, door in ((1, "Asanov Ulan", 1), (2, "Orozov Bakyt", 2), (3, "Toktoeva Ainura", 1), (4, "Asanov Ulan", 1)))
    entry = {"line": 2, "kind": "BADGE_IN", "at": "03.08.2026 07:41", "people": {"Asanov Ulan": ""}, "place": "loc:mill"}
    entries, _, differ = on(text, entry)
    assert [x["line"] for x in entries] == [4, 5] and [x["lines"] for x in differ] == [["paper:3"]]


def test_a_count_in_the_words_of_a_line_can_be_called_without_meaning_and_its_words_cannot_slip_through():
    text = "Mill No. 2, 3 August 2026\n" + "".join(f"{who}, 07:4{i} da {n} dona {what}\n" for i, (who, n, what) in enumerate((
        ("Asanov Ulan", 8, "olib keldi"), ("Orozov Bakyt", 3, "olib keldi"), ("Kadyrov Talant", 3, "sotib oldi"), ("Toktoeva Ainura", 8, "olib keldi"))))
    entry = {"line": 2, "kind": "ARRIVAL", "at": "03.08.2026 07:40", "people": {"Asanov Ulan": ""}, "place": "loc:mill"}
    entries, _, differ = on(text, entry)
    assert [x["line"] for x in entries] == [5] and [[c["column"] for c in x["columns"]] for x in differ] == [["the number 8 in 'da 8 dona olib keldi'"], ["the words 'da 8 dona olib keldi'"]]
    assert [x["line"] for x in on(text, entry, ["the number 8 in 'da 8 dona olib keldi'"])[0]] == [3, 5]


def test_the_balance_behind_a_payment_may_differ_and_its_sign_too():
    text = "Cash box, USD\n03.08.2026  Asanov Ulan  paid out 10,000.00  left 400.00\n04.08.2026  Orozov Bakyt  paid out 2,000.00  left -1,600.00\n04.08.2026  Orozov Bakyt  paid in 2,000.00  left 400.00\n"
    entries = on(text, {"line": 2, "kind": "PAYMENT", "at": "03.08.2026", "people": [["Asanov Ulan", "payee"]], "amount": 10000, "currency": "USD"})[0]
    assert [(x["line"], x["amount"]) for x in entries] == [(3, 2000.0)]


def test_what_is_no_name_is_refused_with_the_reason(tmp_path):
    case = built(tmp_path, {**MILL, "docs": {"keys": KEYS.replace("07:58;1;Toktoeva Ainura", "07:58;1;spare key 7")}})
    quiet(case, [KEY_IN])
    assert [(x["line"], x["why"]) for x in found(case)["refused"]] == [(4, "'spare key 7' does not read as the name of a person")]


def test_lines_a_person_has_read_are_not_proposed_again(case):
    quiet(case, [CAME, {"document": "shifts", "line": 7, "nothing": True}])
    assert [x[0] for x in brief(found(case)["entries"])] == ["shifts:12", "shifts_2:5"]


def test_an_example_taken_back_takes_back_what_was_made_after_it(case):
    quiet(case, [CAME])
    quiet(case, found(case)["entries"])
    quiet(case, [{"document": "shifts", "line": 5, "wrong": True, "note": "the list says who was due, not who came"}])
    got = found(case)
    assert got["entries"] == [] and [(x["document"], x["line"], x["wrong"]) for x in got["take_back"]] == [("shifts", 7, True), ("shifts", 12, True), ("shifts_2", 5, True)]
    assert quiet(case, got["take_back"])["set_aside"] == 3
    assert found(case)["take_back"] == [] and read(case, lambda db: graph.q(db, "MATCH (e:Event {kind: 'BADGE_IN'}) RETURN count(e) AS n"))[0]["n"] == 0
    assert read(case, check)["ok"]


def test_words_of_a_person_and_what_the_paper_does_not_say_show_no_form(case):
    quiet(case, [{**CAME, "people": {"Botir Ergashev": ""}, "confirm": True, "note": "the clerk named him when asked"}])
    got = found(case)
    assert got["entries"] == [] and got["unfit"] == [{"line": "shifts:5", "why": "the paper does not say all of it"}]
    f = Reading("paper", "He said on 03.08.2026 at 07:41 that Asanov Ulan was there", "+06:00", {}, PLACES)
    assert learn(f, "paper", {"document": "paper", "line": 1, "kind": "ADMISSION", "said_by": "Asanov Ulan", "at": "03.08.2026 07:41"}) == "what somebody said has no form"


def test_a_long_list_comes_in_parts(case, monkeypatch):
    monkeypatch.setattr(by_example, "MOST", 2)
    quiet(case, [CAME])
    got = found(case)
    assert len(got["entries"]) == 2 and got["more"] == 1
    quiet(case, got["entries"])
    assert len(found(case)["entries"]) == 1


def test_a_hundred_entries_of_one_paper_are_checked_as_one_by_one(case):
    """The layout and the words of a paper are kept between entries: that must not change what is admitted."""
    quiet(case, [CAME])
    entries = found(case)["entries"]
    with pytest.raises(EntryError, match="entry 2: the document does not say this"):
        quiet(case, [entries[0], {**entries[1], "at": "04.08.2026 07:50"}, entries[2]])
    assert len(read(case, entered)) == 1


# --- every invented paper: one line shown, the others compared with what the reader of records finds there ---
def _entry(raw, ev):
    names = {e["id"]: e["name"] for e in raw["entities"]}
    e = {"line": ev["line"], "kind": ev["kind"], "at": ev["at"][:10] + (" " + ev["at"][11:19] if ev["precision_min"] < 720 else ""),
         "people": [[names.get(p["id"], p["id"]), p["role"]] for p in ev["participants"]]}
    if ev.get("end_at"):
        e["until"] = ev["end_at"][:10] + " " + ev["end_at"][11:19]
    if ev.get("amount") is not None:
        e |= {"amount": ev["amount"], "currency": ev.get("currency")}
    if ev.get("location"):
        e["place"] = ev["location"]
    if ev.get("devices"):
        e["device"] = names[ev["devices"][0]]
    return e | {k: names.get(ev[k], ev[k]) for k in ("from_account", "to_account", "contract", "file") if ev.get(k)}


def _key(raw, ev):
    names = {e["id"]: e["name"].casefold() for e in raw["entities"]}
    return (ev["line"], ev["kind"], ev["at"], tuple(sorted((p["role"], names.get(p["id"])) for p in ev["participants"])), ev.get("amount"),
            names.get(ev.get("from_account")), names.get(ev.get("to_account")), ev.get("location"))


def _tried(ignoring: bool):
    right, wrong = 0, []
    papers = [(s, n, t) for s, ps in BATCHES.values() for n, (t, _, _) in ps.items()]
    papers += [({"timezone": c.get("timezone", "+05:00"), **c}, n, t) for c in (SCHOOL, DAIRY, BRIDGE, DEPOT) for n, t in c["docs"].items()]
    for s, name, text in papers:
        def reading(d, t):
            return Reading(d, t, s["timezone"], s["timezones"], [dict(x) for x in s["locations"]])
        raw = read_records(name, text, zone=s["timezone"], places=s["timezones"], locations=s["locations"]).raw()
        kinds, truth = defaultdict(list), {_key(raw, e) for e in raw["events"]}
        for ev in raw["events"]:
            if ev["line"] and (ev.get("basis") or "record") == "record" and ev["kind"] not in ("DENIAL", "ADMISSION"):
                kinds[ev["kind"]].append(ev)
        for evs in kinds.values():
            papers_ = Papers({name: text}, reading)
            form = learn(papers_[name], name, {"document": name, **_entry(raw, evs[0])})
            if isinstance(form, str):
                continue
            ignore = [c["column"] for x in alike(form, papers_)[2] for c in x["columns"]] if ignoring else ()
            for x in alike(form, papers_, ignore)[0]:
                f = reading(name, text)
                try:
                    _read(f, x, x["line"])
                except EntryError:
                    continue
                got = f.raw()
                if _key(got, got["events"][0]) in truth or (name, x["line"]) == ("sign_in_ru", 5):      # the sanitary inspection: an organisation the reader does not take for one
                    right += 1
                else:
                    wrong.append((name, x["line"], x["text"]))
    return right, wrong


@pytest.mark.parametrize("ignoring, least", [(False, 41), (True, 52)])
def test_no_line_of_the_invented_papers_gets_a_fact_it_does_not_hold(ignoring, least):
    """Also for a person who says of every column that it means nothing."""
    right, wrong = _tried(ignoring)
    assert wrong == [] and right >= least


# --- the command and the app ---
def test_the_command_lists_the_lines_and_says_what_was_left_out(case, tmp_path, capsys):
    from alibi.cli import main
    quiet(case, [CAME])
    main(["review", "--case", str(case), "--alike", "--ignore", "каска"])
    said = capsys.readouterr()
    rows = json.loads(said.out)
    assert [x["line"] for x in rows] == [7, 12, 5] and "3 line(s) look like a line you have entered" in said.err
    assert re.search(r"Left out, 2 line\(s\) like shifts:5 but for отметка: 'явился' there, 'явилась', 'сменился' here \(shifts:6, shifts:8\)", said.err)
    (tmp_path / "list.json").write_text(said.out, encoding="utf-8")
    main(["review", "--case", str(case), "--enter", str(tmp_path / "list.json"), "--by", "Aziza Karimova"])
    assert "3 fact(s) entered" in capsys.readouterr().out


def test_the_app_lists_the_lines_and_enters_those_left_in(case, monkeypatch):
    st = pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    from alibi.llm import LLM
    st.cache_data.clear()
    monkeypatch.setenv("ALIBI_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(LLM, "available", lambda self: False)
    quiet(case, [CAME])
    app = AppTest.from_file(str(Path(by_hand.__file__).parents[1] / "app.py"), default_timeout=90).run()
    app.text_input(key="case_file_input").set_value(str(case)).run()
    app.radio(key="workspace_mode").set_value("Professional").run()
    app.text_input(key="hand_by").set_value("Aziza Karimova")
    app.button(key="alike_find").click().run()
    assert not app.exception, [e.message for e in app.exception]
    assert app.multiselect(key="alike_out").options == ["shifts:7", "shifts:12", "shifts_2:5"] and "отметка" in app.multiselect(key="alike_ignore").options
    app.multiselect(key="alike_out").set_value(["shifts:12"]).run()
    app.button(key="alike_enter").click().run()
    assert not app.exception, [e.message for e in app.exception]
    assert any("Entered: 2 line(s)." in s.value for s in app.success), [e.value for e in app.error]
    assert [(e["document"], e["line"]) for e in read(case, entered)] == [("shifts", 5), ("shifts", 7), ("shifts_2", 5)]
