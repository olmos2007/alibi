# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Facts a person enters or sets aside (D49): checked against the document, signed, recorded, and used by the rules like
any other fact. What the document does not say is taken only on the person's word, and that stays visible."""
import json
from pathlib import Path

import pytest

from alibi import audit, by_hand, graph
from alibi.agent import evidence_pack
from alibi.by_hand import EntryError, enter, entered, todo
from alibi.integrity import check
from alibi.pipeline import build, ingest_new
from alibi.rules import load_findings, run_rules

from tests.invented_cases import DEPOT, built

@pytest.fixture
def case(tmp_path):
    return built(tmp_path, DEPOT)


def read(path, what):
    db = graph.connect(path, read_only=True)
    try:
        return what(db)
    finally:
        db.close()


def titles(path):
    return sorted(f"{f['rule']} {f['title']}" for f in read(path, load_findings))


def quiet(path, entries, by="Aziza Karimova"):
    return enter(path, entries, by, log=lambda *a: None)


SIGNED = {"document": "notes", "line": 4, "kind": "SIGNATURE", "at": "04.03.2026 09:30", "people": {"Nodir Yakubov": ""}, "place": "Notary Office No. 9"}


def test_a_line_the_program_did_not_understand_becomes_a_fact_and_a_finding(case):
    assert ("notes", 4, "not understood") in [(t["document"], t["line"], t["why"]) for t in read(case, todo)]
    assert titles(case) == []
    rep = quiet(case, [SIGNED])
    assert rep["entered"] == 1 and [f["rule"] for f in rep["new_findings"]] and titles(case)
    assert ("notes", 4) not in [(t["document"], t["line"]) for t in read(case, todo)]
    event = read(case, lambda db: graph.q(db, """MATCH (e:Event)-[s:SOURCED_FROM]->(d:Document) WHERE s.entered_by IS NOT NULL
        RETURN e.kind AS kind, e.review AS review, s.quote AS quote, s.line AS line, s.entered_by AS by, s.field_status_json AS fs"""))[0]
    assert event["by"] == "Aziza Karimova" and event["review"] == "entered by hand (Aziza Karimova)"
    assert event["line"] == 4 and event["quote"] == DEPOT["docs"]["notes"].splitlines()[3] and "CONFIRMED" not in event["fs"]
    finding = read(case, load_findings)[0]
    assert any(e["review"] == "entered by hand (Aziza Karimova)" for e in read(case, lambda db: evidence_pack(db, finding)))
    report = read(case, check)
    assert report["ok"], [c for c in report["checks"] if not c["ok"]]


def test_what_the_document_does_not_say_needs_the_word_of_a_person_and_keeps_it(case):
    waited = {"document": "notes", "line": 5, "kind": "SIGHTING", "at": "04.03.2026 12:00", "give_or_take": 20, "people": {"Said Umarov": "actor"}, "place": "loc:notary"}
    with pytest.raises(EntryError, match="does not say this") as refused:
        quiet(case, [{**waited, "people": {"Botir Ergashev": "actor"}}])
    assert refused.value.missing == ["participant Botir Ergashev is not named in the document"]
    with pytest.raises(EntryError, match="needs a note"):
        quiet(case, [{**waited, "people": {"Botir Ergashev": "actor"}, "confirm": True}])
    with pytest.raises(EntryError, match="time not stated near the quote"):
        quiet(case, [{**SIGNED, "at": "04.03.2026 11:45"}])
    assert read(case, lambda db: [x["action"] for x in audit.trail(db)]) == ["build", "rules"]
    quiet(case, [{**waited, "people": {"Botir Ergashev": "actor"}, "confirm": True, "note": "the clerk named him when asked on 11 March"}])
    row = read(case, lambda db: graph.q(db, "MATCH (e:Event)-[s:SOURCED_FROM]->() WHERE s.entered_by IS NOT NULL RETURN e.review AS review, s.field_status_json AS fs"))[0]
    assert json.loads(row["fs"])["participants"] == "CONFIRMED" and json.loads(row["fs"])["at"] != "CONFIRMED"
    assert "not stated by the document: participant Botir Ergashev is not named" in row["review"] and "the clerk named him when asked" in row["review"]
    assert read(case, entered)[0]["not_stated"] == ["participant Botir Ergashev is not named in the document"]


def test_nothing_rests_on_a_line_that_gives_orders_to_an_ai_even_on_the_word_of_a_person(case):
    order = {"document": "notes", "line": 6, "kind": "APPROVAL", "at": "04.03.2026 10:00", "people": {"Said Umarov": "approver"}, "confirm": True, "note": "the page says it in so many words"}
    with pytest.raises(EntryError, match="instruction to an AI system"):
        quiet(case, [order])


def test_a_fact_read_wrongly_is_set_aside_with_what_follows_from_it(case):
    quiet(case, [SIGNED])
    assert titles(case)
    with pytest.raises(EntryError, match="what is wrong"):
        quiet(case, [{"document": "gate", "line": 3, "wrong": True}])
    rep = quiet(case, [{"document": "gate", "line": 3, "wrong": True, "note": "his card was used by Said Umarov that day"}])
    assert rep["set_aside"] == 1 and rep["gone_findings"] and titles(case) == []
    assert read(case, lambda db: graph.q(db, "MATCH (e:Event {kind: 'ON_SITE'})-[:INVOLVES]->(p) RETURN p.name AS name")) == [{"name": "Said Umarov"}]
    held = read(case, lambda db: graph.q(db, "MATCH (x:Quarantine) RETURN x.doc AS doc, x.line AS line, x.reasons AS reasons, x.settled_by AS by"))
    assert held == [{"doc": "gate", "line": 3, "reasons": ["set aside by Aziza Karimova: his card was used by Said Umarov that day"], "by": "Aziza Karimova"}]
    assert ("gate", 3) not in [(t["document"], t["line"]) for t in read(case, todo)]
    assert read(case, check)["ok"]
    # the same line again: nothing is left to set aside, and the case is not touched
    n = read(case, lambda db: len(audit.trail(db)))
    assert quiet(case, [{"document": "gate", "line": 3, "wrong": True, "note": "his card was used by Said Umarov that day"}])["unchanged"]
    assert read(case, lambda db: len(audit.trail(db))) == n


def test_a_wrong_fact_and_the_right_one_go_in_together(case):
    rep = quiet(case, [{"document": "gate", "line": 4, "wrong": True, "note": "the clock of the gate was one hour ahead"},
                       {"document": "gate", "line": 4, "kind": "BADGE_OUT", "at": "04.03.2026 17:20", "give_or_take": 60, "people": ["Nodir Yakubov"], "place": "loc:depot"}])
    assert (rep["entered"], rep["set_aside"]) == (1, 1)
    row = read(case, lambda db: graph.q(db, "MATCH (e:Event {kind: 'BADGE_OUT'})-[i:INVOLVES]->(p:Person {name: 'Nodir Yakubov'}) RETURN e.precision_min AS around, i.role AS role"))
    assert row == [{"around": 60, "role": "holder"}]


def test_a_limit_entered_by_hand_is_used_and_named_in_the_finding(case):
    assert not [t for t in titles(case) if t.startswith("R7")]
    with pytest.raises(EntryError, match="not stated in the document"):
        quiet(case, [{"document": "money", "line": 7, "limit_of": "Rano Saidova", "amount": 90000000, "currency": "UZS"}])
    rep = quiet(case, [{"document": "money", "line": 7, "limit_of": "Rano Saidova", "amount": 50000000, "currency": "UZS"}])
    split = next(f for f in read(case, load_findings) if f["rule"] == "R7")
    assert split["id"] in [f["id"] for f in rep["new_findings"]] and split["facts"]["limit"] == 50000000
    assert split["explanation"].endswith("The limit was entered by hand (Aziza Karimova) [money:7].")
    assert quiet(case, [{"document": "money", "line": 7, "limit_of": "Rano Saidova", "amount": 50000000, "currency": "UZS"}])["unchanged"]


def test_a_value_entered_by_hand_stays_when_a_later_document_gives_another(case, tmp_path):
    quiet(case, [{"document": "money", "line": 7, "limit_of": "Rano Saidova", "amount": 50000000, "currency": "UZS"}])
    rules = tmp_path / "rules.txt"
    rules.write_text("Signing limits, June 2026\nname            position     approval limit (UZS)\nRano Saidova    head clerk   80,000,000\n", encoding="utf-8")
    ingest_new(case, [rules], source="code", log=lambda *a: None)
    who = read(case, lambda db: graph.q(db, "MATCH (p:Person {name: 'Rano Saidova'}) RETURN p.approval_limit AS limit, p.by_hand AS by"))[0]
    assert who["limit"] == 50000000 and "Aziza Karimova" in who["by"]


def test_a_day_of_registration_entered_by_hand_is_used_by_r3(case):
    company = {"document": "money", "line": 8, "kind": "REGISTRATION", "at": "20.03.2026", "people": {"Sirdaryo Gips LLC": "subject"}}
    before = [t for t in titles(case) if t.startswith("R3")]
    quiet(case, [company])
    ghost = next(f for f in read(case, load_findings) if f["rule"] == "R3")
    assert before == [] and ghost["facts"]["registered_on"] == "2026-03-20"
    assert "The date of registration was entered by hand (Aziza Karimova) [money:8]." in ghost["explanation"]


def test_all_entries_are_taken_or_none(case):
    with pytest.raises(EntryError, match="entry 2: the case has no document 'nowhere'"):
        quiet(case, [SIGNED, {"document": "nowhere", "line": 1, "nothing": True}])
    assert titles(case) == [] and read(case, entered) == []
    with pytest.raises(EntryError, match="say who enters this"):
        quiet(case, [SIGNED], by="")


@pytest.mark.parametrize("change, said", [
    ({"kind": "DANCE"}, "unknown kind 'DANCE'"), ({"at": "soon"}, "not a date and a time"), ({"at": ""}, "needs its time"), ({"people": {"Nodir Yakubov": "boss"}}, "unknown role 'boss'"),
    ({"people": {"Nodir Yakubov": "mentioned"}}, "nobody of these was there"), ({"people": {}}, "names who took part"), ({"place": "the moon"}, "not one place of this case"),
    ({"colour": "red"}, "unknown field 'colour'"), ({"until": "04.03.2026 09:00"}, "not after"), ({"kind": "DENIAL"}, "give 'said_by'"), ({"line": 3}, "no text on line 3"),
    ({"line": 99}, "no text on line 99"), ({"amount": "many"}, "'amount' is a number"), ({"people": "Nodir Yakubov"}, "'people' is written as")])
def test_an_entry_that_makes_no_sense_is_refused_with_the_reason(case, change, said):
    with pytest.raises(EntryError, match=said.replace("(", r"\(")):
        quiet(case, [{**SIGNED, **change}])


def test_a_tie_and_a_denial_of_it(case):
    quiet(case, [{"document": "money", "line": 8, "relation": "OWNS", "from": "Rano Saidova", "to": "Sirdaryo Gips LLC", "share_pct": 40, "confirm": True, "note": "from the founders' agreement shown on 12 March"},
                 {"document": "money", "line": 7, "kind": "DENIAL", "at": "02.03.2026", "said_by": "Rano Saidova", "denies": {"relation": "OWNS", "target": "Sirdaryo Gips LLC"}, "confirm": True, "note": "she said so when the order was signed"}])
    owns = read(case, lambda db: graph.q(db, "MATCH (p)-[r:OWNS]->(o) RETURN p.name AS who, o.name AS what, r.share_pct AS pct, r.entered_by AS by, r.admissible AS ok"))
    assert owns == [{"who": "Rano Saidova", "what": "Sirdaryo Gips LLC", "pct": 40.0, "by": "Aziza Karimova", "ok": True}]
    assert {f["rule"] for f in read(case, load_findings)} >= {"R6", "R9"}


def test_a_case_built_anew_keeps_the_entries_beside_it_and_takes_them_again(case, tmp_path):
    quiet(case, [SIGNED, {"document": "notes", "line": 5, "nothing": True}])
    had, log = titles(case), []
    build(tmp_path / "docs", case, source="code", log=log.append)
    kept = tmp_path / "case.by_hand.json"
    assert kept.is_file() and any("case.by_hand.json" in str(x) for x in log) and read(case, entered) == []
    enter(case, json.loads(kept.read_text(encoding="utf-8")), log=lambda *a: None)          # each entry says itself whose it is
    assert titles(case) == had and [e["by"] for e in read(case, entered)] == ["Aziza Karimova"] * 2


def test_a_case_in_use_is_not_replaced_since_its_entries_could_not_be_kept(case, tmp_path):
    db = graph.connect(case)            # the app or an import is writing to it
    try:
        with pytest.raises(RuntimeError, match="in use by another program"):
            build(tmp_path / "docs", case, source="code", log=lambda *a: None)
    finally:
        db.close()
    assert read(case, check)["ok"] and not (tmp_path / "case.building.rl").exists()


def test_a_new_version_of_a_document_takes_its_hand_facts_with_it_and_says_so(case, tmp_path):
    quiet(case, [SIGNED])
    assert titles(case)
    log = []
    newer = tmp_path / "new" / "notes.txt"
    newer.parent.mkdir()
    newer.write_text(DEPOT["docs"]["notes"].replace("at this counter", "at the other counter"), encoding="utf-8")
    ingest_new(case, [newer], source="code", log=lambda *a: log.append(" ".join(map(str, a))))
    assert any("1 of them entered by hand" in x for x in log) and titles(case) == []
    assert ("notes", 4) in [(t["document"], t["line"]) for t in read(case, todo)] and read(case, check)["ok"]


def test_an_import_that_checks_only_what_changed_agrees_with_the_full_check_after_hand_facts(case, tmp_path):
    quiet(case, [SIGNED, {"document": "money", "line": 7, "limit_of": "Rano Saidova", "amount": 50000000, "currency": "UZS"}])
    more = tmp_path / "more.txt"
    more.write_text("Payment orders approved, late March 2026\ndate        approved by        payee                 amount (UZS)\n12.03.2026  Rano Saidova       Sirdaryo Gips LLC     49,900,000\n", encoding="utf-8")
    ingest_new(case, [more], source="code", reactive=True, log=lambda *a: None)
    db = graph.connect(case)
    try:
        assert sorted(f["id"] for f in load_findings(db)) == sorted(f["id"] for f in run_rules(db)) != []
    finally:
        db.close()


def test_a_fact_said_to_be_entered_by_somebody_without_a_record_of_it_fails_the_check(case):
    db = graph.connect(case)
    try:
        db.execute("MATCH (e:Event)-[s:SOURCED_FROM]->(:Document {id: 'gate'}) WHERE s.line = 3 SET s.entered_by = 'Aziza Karimova'")
        bad = {c["check"]: c["examples"] for c in check(db)["checks"] if not c["ok"]}
    finally:
        db.close()
    assert list(bad) == ["hand_facts_in_audit_trail"] and "gate:3" in str(bad)


def test_the_command_prints_the_lines_and_takes_the_filled_in_list(case, tmp_path, capsys):
    from alibi.cli import main
    main(["review", "--case", str(case)])
    rows = json.loads(capsys.readouterr().out)
    assert {"document", "line", "text", "why"} == set(rows[0])
    for r in rows:
        if (r["document"], r["line"]) == ("notes", 4):
            r.update(SIGNED)
    sheet = tmp_path / "lines.json"
    sheet.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    main(["review", "--case", str(case), "--enter", str(sheet), "--by", "Aziza Karimova"])
    out = capsys.readouterr().out
    assert "1 fact(s) entered" in out and "2 NEW findings (2 total)" in out
    main(["review", "--case", str(case), "--entered"])
    assert json.loads(capsys.readouterr().out)[0]["by"] == "Aziza Karimova"
    rows[0].update(kind="DANCE")
    sheet.write_text(json.dumps(rows[:1], ensure_ascii=False), encoding="utf-8")
    with pytest.raises(SystemExit, match="The case is as it was"):
        main(["review", "--case", str(case), "--enter", str(sheet), "--by", "Aziza Karimova"])


def test_the_form_in_the_app_enters_a_fact(case, monkeypatch):
    st = pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    from alibi.llm import LLM
    st.cache_data.clear()
    monkeypatch.setenv("ALIBI_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(LLM, "available", lambda self: False)
    app = AppTest.from_file(str(Path(by_hand.__file__).parents[1] / "app.py"), default_timeout=90).run()
    app.text_input(key="case_file_input").set_value(str(case)).run()
    app.radio(key="workspace_mode").set_value("Professional").run()
    assert not app.exception, [e.message for e in app.exception]
    rows = read(case, todo)
    app.selectbox(key="hand_line").set_value(next(i for i, r in enumerate(rows) if (r["document"], r["line"]) == ("notes", 4))).run()
    app.text_input(key="hand_by").set_value("Aziza Karimova")
    app.selectbox(key="hand_kind").set_value("SIGNATURE")
    app.text_input(key="hand_at").set_value("04.03.2026 11:45")         # not the time on the line
    app.text_input(key="hand_who_0").set_value("Nodir Yakubov")
    app.selectbox(key="hand_place").set_value("loc:notary")
    app.button(key="hand_enter").click().run()
    assert not app.exception, [e.message for e in app.exception]
    assert any("time not stated near the quote" in w.value for w in app.warning) and app.checkbox(key="hand_confirm") is not None
    app.text_input(key="hand_at").set_value("04.03.2026 09:30")
    app.button(key="hand_enter").click().run()
    assert not app.exception, [e.message for e in app.exception]
    assert any("Entered: notes, line 4." in s.value and "New finding" in s.value for s in app.success), [e.value for e in app.error]
    assert read(case, entered)[0]["at"] == "04.03.2026 09:30" and titles(case)
