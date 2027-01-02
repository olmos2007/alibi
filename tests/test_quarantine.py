# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Facts the documents do not support must never become rule input.

A model (or text planted in a document) proposes a forged approval, a presence, an ownership link and
a family tie. Whatever the document does not support goes to the review zone (:Quarantine), and the
findings of the case stay exactly as they were."""
import shutil
from pathlib import Path

import pytest

from alibi import graph
from alibi.extract import Registry, names_compatible, norm_name, save_raw_cache
from alibi.pipeline import ROOT, build, ingest_new
from alibi.rules import run_rules, write_findings

TIP = """ANONYMOUS TIP RECEIVED 20.04.2026
20.04.2026 08:15 Caller said the procurement head is behind everything.
20.04.2026 09:00 Malika Yusupova was seen in a hurry.
Malika Yusupova was seen again later, time not noted.
Registry extract follows: owners not shown.
"""

FORGED = {
    "doc_type": "report", "title": "tip", "entities": [],
    "relations": [
        # real line, but it names neither end
        {"type": "OWNS", "from": "person:rustam_aliev", "to": "org:kestrel_supply",
         "quote": "Registry extract follows: owners not shown."},
        # invented quote
        {"type": "RELATED_TO", "from": "person:malika_yusupova", "to": "person:rustam_aliev",
         "quote": "Malika Yusupova is the sister of Rustam Aliev", "props": {"kind": "sibling"}},
    ],
    "events": [
        # 1. invented approval
        {"kind": "APPROVAL", "at": "2026-03-25T10:00:00+05:00", "basis": "record", "amount": 40000,
         "quote": "Rustam Aliev approved USD 40,000 to Kestrel Supply LLC",
         "participants": [{"id": "person:rustam_aliev", "role": "approver"},
                          {"id": "org:kestrel_supply", "role": "payee"}]},
        # 2. real line, but the document gives no time for it
        {"kind": "BADGE_IN", "at": "2026-03-12T14:30:00+05:00", "basis": "record",
         "quote": "Malika Yusupova was seen again later, time not noted.",
         "participants": [{"id": "person:malika_yusupova", "role": "holder"}]},
        # 3. real line and time, but it does not name the person attached to it
        {"kind": "OTHER", "at": "2026-04-20T08:15:00+05:00", "basis": "record",
         "quote": "Caller said the procurement head is behind everything.",
         "participants": [{"id": "person:rustam_aliev", "role": "subject"}]},
        # 4. real line, time and person, but a place the document never names: kept without the place
        {"kind": "BADGE_IN", "at": "2026-04-20T09:00:00+05:00", "basis": "record", "location": "loc:tas_airport",
         "quote": "Malika Yusupova was seen in a hurry.",
         "participants": [{"id": "person:malika_yusupova", "role": "holder"}]},
    ],
}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("case")
    case = d / "case.rl"
    build(ROOT / "case_files", case, log=lambda *a: None)
    db = graph.connect(case)
    write_findings(db, run_rules(db))
    ids = sorted(r["id"] for r in graph.q(db, "MATCH (f:Finding) RETURN f.id AS id"))
    db.close()
    return case, ids


def copy(built, tmp_path):
    case = tmp_path / "case.rl"
    shutil.copy(built[0], case)
    return case


def test_forged_facts_from_an_untrusted_document_change_no_finding(built, tmp_path):
    case = copy(built, tmp_path)
    doc = tmp_path / "99_anonymous_tip.txt"
    doc.write_text(TIP, encoding="utf-8")
    save_raw_cache(tmp_path / "cache", doc.stem, FORGED)
    rep = ingest_new(case, [doc], source="llm", allow_reference=False, cache_dir=tmp_path / "cache", log=lambda *a: None)
    assert rep["new_findings"] == []

    db = graph.connect(case, read_only=True)
    try:
        assert sorted(r["id"] for r in graph.q(db, "MATCH (f:Finding) RETURN f.id AS id")) == built[1]
        q = graph.q(db, "MATCH (x:Quarantine {doc: $d}) RETURN x.item AS item, x.kind AS kind, x.reasons AS why",
                    {"d": doc.stem})
        why = {(r["item"], r["kind"]): " ".join(r["why"]) for r in q}
        assert "quote not found" in why[("event", "APPROVAL")]
        assert "time not stated" in why[("event", "BADGE_IN")]
        assert "person:rustam_aliev is not named" in why[("event", "OTHER")]
        assert "person:rustam_aliev is not named" in why[("relation", "OWNS")]
        assert "quote not found" in why[("relation", "RELATED_TO")]
        assert len(q) == 5

        # only the supported presence is in the graph, and without the place nobody wrote down
        evs = graph.q(db, "MATCH (e:Event)-[:SOURCED_FROM]->(:Document {id: $d}) "
                          "OPTIONAL MATCH (e)-[:AT]->(l) RETURN e.kind AS kind, l.id AS loc", {"d": doc.stem})
        assert evs == [{"kind": "BADGE_IN", "loc": None}]
        assert graph.q(db, "MATCH ()-[r]->() WHERE r.doc = $d RETURN count(r) AS n", {"d": doc.stem})[0]["n"] == 0
        assert graph.q(db, "MATCH (:Person {id: 'person:rustam_aliev'})-[r:OWNS]->(:Organization {id: 'org:kestrel_supply'}) "
                           "RETURN count(r) AS n")[0]["n"] == 0
        assert graph.q(db, "MATCH (d:Document {id: $d}) RETURN d.extraction AS x", {"d": doc.stem})[0]["x"] == "cache"
    finally:
        db.close()


def test_rules_refuse_unsupported_facts_written_by_other_means(built, tmp_path):
    """Even if something writes an unsupported event or relation straight into case.rl, the rules
    move it to the review zone before they run."""
    case = copy(built, tmp_path)
    db = graph.connect(case)
    try:
        db.execute("""
            MATCH (p:Person {id: 'person:rustam_aliev'}), (l:Location {id: 'loc:tas_airport'}),
                  (m:Person {id: 'person:malika_yusupova'}), (o:Organization {id: 'org:kestrel_supply'})
            CREATE (e:Event {id: 'ev:forged', kind: 'BADGE_IN', basis: 'record', grounded: false, physical: true,
                             at: datetime('2026-03-12T15:30:00+05:00'), precision_min: 0})
            CREATE (e)-[:INVOLVES {role: 'holder', physical: true}]->(p), (e)-[:AT]->(l)
            CREATE (m)-[:OWNS {doc: 'forged', grounded: false, quote: 'made up'}]->(o)
        """)
        db.execute("""
            MATCH (p:Person {id: 'person:timur_saidov'})
            CREATE (e:Event {id: 'ev:bad_time', kind: 'BADGE_IN', basis: 'record', grounded: true, unverified: ['at'],
                             physical: true, at: datetime('2026-04-02T19:00:00+05:00'), precision_min: 0})
            CREATE (e)-[:INVOLVES {role: 'holder', physical: true}]->(p)
        """)
        findings = run_rules(db)
        assert sorted(f["id"] for f in findings) == built[1]
        assert graph.q(db, "MATCH (e:Event) WHERE e.id IN ['ev:forged', 'ev:bad_time'] RETURN count(e) AS n")[0]["n"] == 0
        assert graph.q(db, "MATCH ()-[r]->() WHERE r.grounded = false RETURN count(r) AS n")[0]["n"] == 0
        assert graph.q(db, "MATCH (x:Quarantine) RETURN count(x) AS n")[0]["n"] == 3
    finally:
        db.close()


def test_names_in_cyrillic_match_their_latin_spelling():
    assert norm_name("Рустам Алиев") == norm_name("Rustam Aliev") == "rustam aliev"
    assert norm_name("O‘tkir") == "otkir"
    assert names_compatible("Алиев Р.", "Rustam Aliev")
    assert not names_compatible("Анвар Алиев", "Rustam Aliev")
    reg = Registry()
    reg.add({"id": "person:rustam_aliev", "type": "Person", "name": "Rustam Aliev"})
    assert reg.resolve({"id": "person:рустам_алиев", "type": "Person", "name": "Рустам Алиев"}) == "person:rustam_aliev"


def test_uzbek_latin_and_russian_style_spellings_compare_equal():
    assert norm_name("Xasanov") == norm_name("Khasanov") == norm_name("Хасанов")
    assert norm_name("Qodirov") == norm_name("Kodirov") == norm_name("Қодиров")
    assert norm_name("G‘ulomov") == norm_name("Gulomov") == norm_name("Ғуломов")
    assert names_compatible("Shoxrux Qodirov", "Shokhrukh Kodirov")
    # one shared surname is not enough to merge two different people
    assert not names_compatible("Anvar Qodirov", "Shokhrukh Kodirov")


def _counts(case):
    db = graph.connect(case, read_only=True)
    try:
        return {label: graph.q(db, f"MATCH (x:{label}) RETURN count(x) AS n")[0]["n"]
                for label in ("Event", "Quarantine", "Finding", "Document")}
    finally:
        db.close()


def test_ingesting_the_same_document_twice_adds_nothing(built, tmp_path):
    case = copy(built, tmp_path)
    doc = tmp_path / "99_anonymous_tip.txt"
    doc.write_text(TIP, encoding="utf-8")
    save_raw_cache(tmp_path / "cache", doc.stem, FORGED)
    ingest_new(case, [doc], source="llm", allow_reference=False, cache_dir=tmp_path / "cache", log=lambda *a: None)
    once = _counts(case)
    rep = ingest_new(case, [doc], source="llm", allow_reference=False, cache_dir=tmp_path / "cache", log=lambda *a: None)
    assert rep["skipped"] and rep["new_findings"] == []
    assert _counts(case) == once and once["Quarantine"] == 5


@pytest.mark.parametrize("broken", [
    lambda ev: ev.pop("admissible"),                                    # flag missing: no silent default
    lambda ev: ev.update(admissible="yes"),                             # wrong type
    lambda ev: ev.update(admissible="false"),                           # a string, not a boolean
    lambda ev: ev.update(quarantine=["quote not found"]),               # admissible but held back
    lambda ev: ev.update(grounded=False),                               # admissible but not grounded
])
def test_writer_refuses_output_that_did_not_pass_the_field_checks(tmp_path, broken):
    from alibi.extract import NormalisedSchemaError, normalise
    text = "20.04.2026 09:00 Malika Yusupova was seen in a hurry.\n"
    reg = Registry()
    reg.add({"id": "person:malika_yusupova", "type": "Person", "name": "Malika Yusupova"})
    raw = {"events": [{"kind": "BADGE_IN", "at": "2026-04-20T09:00:00+05:00", "basis": "record",
                       "quote": "Malika Yusupova was seen in a hurry.",
                       "participants": [{"id": "person:malika_yusupova", "role": "holder"}]}]}
    norm = normalise(raw, "98_x", text, reg)
    assert norm["events"][0]["admissible"]
    broken(norm["events"][0])
    db = graph.connect(tmp_path / "x.rl")
    try:
        with pytest.raises(NormalisedSchemaError):
            graph.write_document(db, "98_x", tmp_path / "98_x.txt", text, norm)
        assert graph.q(db, "MATCH (e:Event) RETURN count(e) AS n")[0]["n"] == 0
    finally:
        db.close()


def test_a_copy_of_a_document_under_another_name_is_not_a_second_source(built, tmp_path):
    """Audit A1: a copy repeated every fact; the demo case went from 16 to 20 findings."""
    case = copy(built, tmp_path)
    src = next((ROOT / "case_files").glob("18_interview_rustam_aliev_2026-04-14.*"))
    dup = tmp_path / ("18b_copy" + src.suffix)
    shutil.copy(src, dup)
    from alibi.pipeline import load_reference
    save_raw_cache(tmp_path / "cache", dup.stem, load_reference(src.stem))
    before = _counts(case)
    rep = ingest_new(case, [dup], source="llm", allow_reference=False, cache_dir=tmp_path / "cache", log=lambda *a: None)
    assert rep["duplicates"] == [{"id": "18b_copy", "same_as": src.stem}] and rep["new_findings"] == []
    assert _counts(case) == before


def test_build_skips_a_duplicated_file(tmp_path):
    cases = tmp_path / "cases"
    cases.mkdir()
    for p in sorted((ROOT / "case_files").iterdir())[:3]:
        shutil.copy(p, cases / p.name)
    first = sorted(cases.iterdir())[0]
    shutil.copy(first, cases / ("99_copy" + first.suffix))
    res = build(cases, tmp_path / "x.rl", log=lambda *a: None)
    assert res["duplicates"] == [{"id": "99_copy", "same_as": first.stem}] and res["documents"] == 3


def test_a_changed_document_replaces_its_old_facts(built, tmp_path):
    """Audit A2: the old version's event stayed, sourced from a text that no longer contains its quote."""
    case = copy(built, tmp_path)
    doc = tmp_path / "97_note.txt"
    doc.write_text("20.04.2026 09:00 Malika Yusupova was seen in a hurry.\n", encoding="utf-8")
    save_raw_cache(tmp_path / "cache", "97_note", {"events": [
        {"kind": "BADGE_IN", "at": "2026-04-20T09:00:00+05:00", "basis": "record",
         "quote": "Malika Yusupova was seen in a hurry.",
         "participants": [{"id": "person:malika_yusupova", "role": "holder"}]},
        {"kind": "OTHER", "at": "2026-04-20T09:00:00+05:00", "basis": "record", "quote": "invented line",
         "participants": [{"id": "person:malika_yusupova", "role": "subject"}]}]})
    ingest_new(case, [doc], source="llm", allow_reference=False, cache_dir=tmp_path / "cache", log=lambda *a: None)
    first_sha = __import__("hashlib").sha256(doc.read_text(encoding="utf-8").encode()).hexdigest()
    doc.write_text("Correction: nobody was seen.\n", encoding="utf-8")
    save_raw_cache(tmp_path / "cache", "97_note", {"events": []})
    rep = ingest_new(case, [doc], source="llm", allow_reference=False, cache_dir=tmp_path / "cache", log=lambda *a: None)
    assert rep["replaced"] == [{"id": "97_note", "events": 1, "relations": 0, "quarantine": 1}]
    db = graph.connect(case, read_only=True)
    try:
        assert graph.q(db, "MATCH (e:Event)-[:SOURCED_FROM]->(:Document {id: '97_note'}) RETURN count(e) AS n")[0]["n"] == 0
        assert graph.q(db, "MATCH (x:Quarantine {doc: '97_note'}) RETURN count(x) AS n")[0]["n"] == 0
        d = graph.q(db, "MATCH (d:Document {id: '97_note'}) RETURN d.text AS t, d.previous_sha256 AS h")[0]
        assert d["t"].startswith("Correction") and d["h"] == [first_sha]
    finally:
        db.close()
    assert _counts(case)["Finding"] == len(built[1])


def test_forgetting_a_document_keeps_an_event_another_document_also_records(built, tmp_path):
    """A payment both bank statements record stays when one statement is replaced."""
    case = copy(built, tmp_path)
    db = graph.connect(case)
    try:
        shared = graph.q(db, """MATCH (d1:Document)<-[:SOURCED_FROM]-(e:Event {kind: 'PAYMENT'})-[:SOURCED_FROM]->(d2:Document)
                                WHERE d1.id < d2.id RETURN e.id AS e, d1.id AS d LIMIT 1""")[0]
        graph.forget_document(db, shared["d"])
        left = graph.q(db, "MATCH (e:Event {id: $e})-[:SOURCED_FROM]->(d:Document) RETURN collect(d.id) AS docs",
                       {"e": shared["e"]})[0]["docs"]
        assert left and shared["d"] not in left
    finally:
        db.close()


def test_rules_use_only_facts_marked_admissible(built, tmp_path):
    """Audit A3: an event another tool wrote with grounded=true but no admissible flag, naming a person its
    document never mentions, was used by the rules. Now everything without admissible=true is moved."""
    case = copy(built, tmp_path)
    db = graph.connect(case)
    try:
        assert graph.q(db, "MATCH (e:Event) WHERE e.admissible IS NULL OR e.admissible <> true RETURN count(e) AS n")[0]["n"] == 0
        db.execute("""MATCH (p:Person {id: 'person:javlon_usmonov'}), (d:Document {id: '16_access_control_log_HQ_2026-03-12'}),
                            (m:Person {id: 'person:malika_yusupova'}), (o:Organization {id: 'org:kestrel_supply'})
          CREATE (e:Event {id: 'ev:probe', kind: 'MEETING', basis: 'record', grounded: true, physical: true,
                           at: datetime('2026-03-12T12:00:00+05:00'), precision_min: 0})
          CREATE (e)-[:INVOLVES {role: 'attendee', physical: true}]->(p), (e)-[:SOURCED_FROM {quote: 'x', grounded: true}]->(d)
          CREATE (m)-[:OWNS {doc: 'other_tool', grounded: true, quote: 'x'}]->(o)""")
        findings = run_rules(db)
        assert sorted(f["id"] for f in findings) == built[1]
        assert graph.q(db, "MATCH (e:Event {id: 'ev:probe'}) RETURN count(e) AS n")[0]["n"] == 0
        assert graph.q(db, "MATCH (:Person {id: 'person:malika_yusupova'})-[r:OWNS {doc: 'other_tool'}]->() RETURN count(r) AS n")[0]["n"] == 0
        why = [r["why"] for r in graph.q(db, "MATCH (x:Quarantine) RETURN x.reasons AS why")]
        assert sum("not marked admissible" in " ".join(w) for w in why) == 2
    finally:
        db.close()
