# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""D43: a case has its own time zone, places and rule thresholds (case_settings.json).

Before, all three were fixed in the code for the demo case: a record of another city was given the
Tashkent offset, no place of another case could be named, and no threshold could be changed without
editing rules.py. The small case here is in Hamburg, a region with summer time."""
import json
import shutil

import pytest

from alibi import audit, graph
from alibi.cli import main
from alibi.extract import parse_dt, save_raw_cache
from alibi.integrity import check
from alibi.pipeline import ROOT, build, ingest_new
from alibi.rules import RULES, load_findings, rules_for, rules_sha256, run_rules, write_findings
from alibi.settings import SettingsError, default_settings, from_db, load_settings, offset_at, parse_settings, settings_for

QUIET = {"log": lambda *a: None}
SETTINGS = {
    "_comment": "a synthetic case", "name": "Nordhafen", "timezone": "Europe/Berlin",
    "locations": [{"id": "loc:dock_office", "name": "Dock office, 4 Kaistrasse", "city": "Hamburg", "lat": 53.54, "lon": 9.98,
                   "access_controlled": True, "aliases": ["the dock office"]}],
    "timezones": {"Lisbon": "Europe/Lisbon"},
    "rules": {"R7": {"band": 0.85}}}

DOORS = """DOCK OFFICE, DOOR LOG
03.07.2026
08:14:20  ENTRY  HARTMANN LENA
17:45:02  EXIT   HARTMANN LENA
"""
WINTER = """DOCK OFFICE, DOOR LOG
12.01.2026
08:02:11  ENTRY  HARTMANN LENA
"""
APPROVALS = """PURCHASE APPROVALS OF THE DOCK OFFICE
no | vendor              | amount USD | approved by   | approved at
---+---------------------+------------+---------------+-----------------
11 | Kestner Tools GmbH  |   8,600.00 | Lena Hartmann | 01.07.2026 10:00
12 | Kestner Tools GmbH  |   8,700.00 | Lena Hartmann | 06.07.2026 11:30
Lena Hartmann may approve single payments up to 10,000.00 USD.
"""
LENA = {"id": "person:lena_hartmann", "type": "Person", "name": "Lena Hartmann"}


def badge(kind, at, quote):
    return {"kind": kind, "at": at, "precision_min": 0, "location": "loc:dock_office", "basis": "record", "quote": quote,
            "participants": [{"id": LENA["id"], "role": "holder"}]}


def approval(at, amount, quote):
    return {"kind": "APPROVAL", "at": at, "precision_min": 0, "basis": "record", "amount": amount, "currency": "USD", "quote": quote,
            "participants": [{"id": LENA["id"], "role": "approver"}, {"id": "org:kestner_tools", "role": "payee"}]}


FACTS = {
    "doors_july": (DOORS, {"entities": [LENA], "events": [
        badge("BADGE_IN", "2026-07-03T08:14:20", "08:14:20  ENTRY  HARTMANN LENA"),
        badge("BADGE_OUT", "2026-07-03T17:45:02", "17:45:02  EXIT   HARTMANN LENA")]}),
    "doors_january": (WINTER, {"entities": [LENA], "events": [
        badge("BADGE_IN", "2026-01-12T08:02:11", "08:02:11  ENTRY  HARTMANN LENA")]}),
    "approvals": (APPROVALS, {"entities": [
        {**LENA, "props": {"approval_limit_usd": 10000}}, {"id": "org:kestner_tools", "type": "Organization", "name": "Kestner Tools GmbH"}],
        "events": [approval("2026-07-01T10:00:00", 8600.0, "11 | Kestner Tools GmbH  |   8,600.00 | Lena Hartmann | 01.07.2026 10:00"),
                   approval("2026-07-06T11:30:00", 8700.0, "12 | Kestner Tools GmbH  |   8,700.00 | Lena Hartmann | 06.07.2026 11:30")]}),
}


def write_case(folder, names, settings=SETTINGS):
    docs, cache = folder / "documents", folder / "cache"
    docs.mkdir(parents=True, exist_ok=True)
    for name in names:
        text, raw = FACTS[name]
        (docs / f"{name}.txt").write_text(text, encoding="utf-8")
        save_raw_cache(cache, name, raw, text)
    if settings is not None:
        (docs / "case_settings.json").write_text(json.dumps(settings), encoding="utf-8")
    return docs, cache


@pytest.fixture(scope="module")
def hamburg(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hamburg")
    docs, cache = write_case(folder, FACTS)
    out = folder / "case.rl"
    build(docs, out, source="cache", cache_dir=cache, **QUIET)
    db = graph.connect(out)
    try:
        write_findings(db, run_rules(db))
    finally:
        db.close()
    return out


@pytest.fixture
def case(hamburg, tmp_path):
    return shutil.copy2(hamburg, tmp_path / "case.rl")


def read(path, fn):
    db = graph.connect(path, read_only=True)
    try:
        return fn(db)
    finally:
        db.close()


# --- the file ---
@pytest.mark.parametrize("change, named", [
    ({"timezone": "+25:00"}, "+25:00"), ({"timezone": "Hamburg"}, "Hamburg"), ({"timezone": "Europe/Atlantis"}, "Europe/Atlantis"),
    ({"timezones": {"Lisbon": "1 hour"}}, "1 hour"), ({"time_zone": "+01:00"}, "time_zone"),
    ({"locations": {}}, "locations must be a list"),
    ({"locations": [{"id": "office", "name": "Office"}]}, "locations[0].id"),
    ({"locations": [{"id": "loc:office", "name": "Office", "lat": 53.5}]}, "both lat and lon"),
    ({"locations": [{"id": "loc:office", "name": "Office", "lat": 530, "lon": 9.9}]}, "locations[0].lat"),
    ({"locations": [{"id": "loc:a", "name": "A"}, {"id": "loc:a", "name": "B"}]}, "loc:a is given twice"),
    ({"locations": [{"id": "loc:a", "name": "A", "access_controlled": "yes"}]}, "access_controlled"),
    ({"rules": {"R7": {"bandwidth": 0.8}}}, "bandwidth"), ({"rules": {"R77": {"band": 0.8}}}, "R77"),
    ({"rules": {"R7": {"band": 0.2}}}, "rules.R7.band"), ({"rules": {"R7": {"window_days": float("nan")}}}, "rules.R7.window_days"),
    ({"rules": {"R7": {"window_days": True}}}, "rules.R7.window_days"),
])
def test_a_wrong_file_is_refused_and_the_field_is_named(change, named):
    with pytest.raises(SettingsError) as e:
        parse_settings({**SETTINGS, **change}, "x.json")
    assert named in str(e.value)


def test_a_file_that_is_not_json_or_is_missing_gives_a_message_not_a_traceback(tmp_path):
    (tmp_path / "broken.json").write_text("{timezone: +01:00}", encoding="utf-8")
    for name in ("broken.json", "missing.json"):
        with pytest.raises(SettingsError, match=name):
            load_settings(tmp_path / name)
        with pytest.raises(SystemExit, match="Settings: "):
            main(["settings", "--check", str(tmp_path / name)])


def test_what_the_file_leaves_out_keeps_the_default_but_foreign_places_do_not_stay(tmp_path):
    only_rules = parse_settings({"rules": {"R7": {"band": 0.8}}}, "x.json")
    assert (only_rules.timezone, only_rules.locations) == (default_settings().timezone, default_settings().locations)
    own = parse_settings({"locations": [{"id": "loc:a", "name": "A"}]}, "x.json")
    assert own.timezones == {}              # 'Tashkent time' means nothing in a case that names its own places
    assert settings_for(tmp_path) is default_settings()


def test_the_template_is_a_valid_file_that_changes_no_threshold(tmp_path, capsys):
    main(["settings", "--template"])
    (tmp_path / "t.json").write_text(capsys.readouterr().out, encoding="utf-8")
    given = load_settings(tmp_path / "t.json")
    assert all(given.rules[name] == r.params for r in RULES if r.params for name in [r.id + (":" + r.check if r.check else "")])


# --- a region with summer time ---
def test_a_region_gives_the_offset_of_the_day():
    assert (offset_at("Europe/Berlin", "2026-01-12"), offset_at("Europe/Berlin", "2026-07-03")) == ("+01:00", "+02:00")
    assert offset_at("-03:30", "2026-07-03") == "-03:30"
    assert parse_dt("2026-07-03T08:14:20", "Europe/Berlin")[0] == "2026-07-03T08:14:20+02:00"
    assert parse_dt("2026-01-12", "Europe/Berlin") == ("2026-01-12T12:00:00+01:00", 720)


def test_events_get_the_zone_and_the_places_of_their_case(hamburg):
    rows = read(hamburg, lambda db: graph.q(db, """MATCH (e:Event {kind: 'BADGE_IN'})-[:AT]->(l:Location)
                                                   RETURN toString(e.at) AS at, l.city AS city ORDER BY e.at"""))
    assert [r["city"] for r in rows] == ["Hamburg", "Hamburg"]
    assert rows[0]["at"].startswith("2026-01-12T08:02:11") and rows[0]["at"].endswith("+01:00")
    assert rows[1]["at"].startswith("2026-07-03T08:14:20") and rows[1]["at"].endswith("+02:00")
    assert read(hamburg, lambda db: graph.q(db, "MATCH (l:Location) RETURN count(l) AS n"))[0]["n"] == 1
    assert read(hamburg, check)["ok"]


def test_the_winter_offset_on_a_summer_day_is_held_back(tmp_path):
    docs, cache = write_case(tmp_path, ["doors_july"])
    text, raw = FACTS["doors_july"]
    save_raw_cache(cache, "doors_july", {**raw, "events": [dict(raw["events"][0], at="2026-07-03T08:14:20+01:00")]}, text)
    res = build(docs, tmp_path / "case.rl", source="cache", cache_dir=cache, **QUIET)
    assert res["quarantined"] == 1 and res["coverage"][0]["admitted_events"] == 0


# --- thresholds ---
def test_the_thresholds_of_the_case_decide_and_are_recorded(hamburg):
    assert [f["rule"] for f in read(hamburg, load_findings)] == ["R7"]       # 8,600 and 8,700 of 10,000: the default asks for 9,000
    run = read(hamburg, lambda db: graph.q(db, "MATCH (r:RuleRun) RETURN r.params_json AS p, r.rules_sha256 AS sha"))[0]
    assert json.loads(run["p"])["R7"] == {"band": 0.85, "window_days": 14} and run["sha"] != rules_sha256()
    assert read(hamburg, lambda db: [r.params for r in rules_for(db) if r.id == "R1"]) == [r.params for r in RULES if r.id == "R1"]


def test_detect_with_other_thresholds_changes_findings_and_leaves_a_trace(case, tmp_path, capsys):
    strict = tmp_path / "strict.json"
    strict.write_text(json.dumps({"timezone": "Asia/Tokyo", "rules": {"R7": {"band": 0.95}}}), encoding="utf-8")
    main(["detect", "--case", str(case), "--settings", str(strict)])
    assert "0 findings" in capsys.readouterr().out
    entries = read(case, audit.trail)
    assert [e["action"] for e in entries] == ["build", "rules", "settings", "rules"]
    assert entries[2]["details"]["rules"] == {"R7": {"band": 0.95}}
    now = read(case, from_db)
    # the facts were read with the zone and places of the build: a rule run does not change those
    assert now.timezone == "Europe/Berlin" and len(now.locations) == 1 and now.rules == {"R7": {"band": 0.95}}
    assert read(case, check)["ok"]
    main(["settings", "--case", str(case)])
    assert "band 0.95 (default 0.9)" in capsys.readouterr().out


def test_settings_changed_in_the_case_file_by_hand_are_reported(case):
    db = graph.connect(case)
    try:
        db.execute("MATCH (m:CaseMeta) SET m.settings_json = replace(m.settings_json, '0.85', '0.99')")
        with pytest.raises(SettingsError, match="checksum"):
            run_rules(db)
        bad = {c["check"] for c in check(db)["checks"] if not c["ok"]}
        assert bad == {"settings_in_audit_trail"}
        # with a new checksum too: the audit trail still has the one of the build
        text = graph.q(db, "MATCH (m:CaseMeta) RETURN m.settings_json AS j")[0]["j"]
        import hashlib
        db.execute("MATCH (m:CaseMeta) SET m.settings_sha256 = $s", {"s": hashlib.sha256(text.encode()).hexdigest()})
        assert {c["check"] for c in check(db)["checks"] if not c["ok"]} == {"settings_in_audit_trail"}
    finally:
        db.close()


def test_documents_added_later_are_read_with_the_settings_of_the_case(tmp_path):
    docs, cache = write_case(tmp_path, ["approvals", "doors_january"])
    out = tmp_path / "case.rl"
    build(docs, out, source="cache", cache_dir=cache, **QUIET)
    (docs / "case_settings.json").unlink()                     # the file is gone; the case keeps what it was built with
    write_case(tmp_path, ["doors_july"], settings=None)
    ingest_new(out, [docs / "doors_july.txt"], source="llm", cache_dir=cache, **QUIET)
    rows = read(out, lambda db: graph.q(db, "MATCH (e:Event {kind: 'BADGE_OUT'})-[:AT]->(l:Location) RETURN toString(e.at) AS at, l.id AS l"))
    assert len(rows) == 1 and rows[0]["at"].endswith("+02:00") and rows[0]["l"] == "loc:dock_office"
    assert [f["rule"] for f in read(out, load_findings)] == ["R7"] and read(out, check)["ok"]


def test_the_demo_case_runs_on_the_defaults():
    demo = read(ROOT / "case.rl", from_db)
    assert demo.timezone == "+05:00" and not demo.rules and len(demo.locations) == len(default_settings().locations)
    assert read(ROOT / "case.rl", rules_for) == RULES


def test_the_app_shows_times_in_the_zone_of_the_case(hamburg, monkeypatch):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    from alibi.llm import LLM
    st.cache_data.clear()
    monkeypatch.setattr(LLM, "available", lambda self: False)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    app.radio(key="workspace_mode").set_value("Professional").run()
    app.text_input(key="case_file_input").set_value(str(hamburg)).run()
    assert not app.exception, [e.message for e in app.exception]
    assert any("Europe/Berlin" in s.label for s in app.select_slider)
    assert any("rule thresholds set for it: R7 band 0.85" in c.value for c in app.caption)
