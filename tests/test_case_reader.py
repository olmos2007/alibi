# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""A whole case read by code (D45): build, the audit trail, and the score of such a reading against a reference."""
import json
from pathlib import Path

import pytest

from alibi import audit, graph, pipeline
from alibi.evaluate import evaluate
from alibi.pipeline import build
from alibi.rules import run_rules
from alibi.settings import load_settings
from tests.invented_cases import DAIRY, SCHOOL, write_case

ROOT = Path(__file__).resolve().parent.parent
quiet = lambda *a: None  # noqa: E731


@pytest.fixture
def no_model(monkeypatch):
    def forbidden(*a, **k):
        pytest.fail("a model was contacted")
    for name in ("chat", "chat_json"):
        monkeypatch.setattr(f"alibi.llm.LLM.{name}", forbidden)


def found(path):
    db = graph.connect(path)
    try:
        return [f["title"] for f in run_rules(db)]
    finally:
        db.close()


def test_four_planted_contradictions_of_an_invented_case_without_a_model(tmp_path, no_model):
    res = build(write_case(tmp_path / "docs", DAIRY), tmp_path / "case.rl", source="code", log=quiet)
    assert found(tmp_path / "case.rl") == [
        "Money paid to Erga Trade LLC came back to Эргашев Сардор Акмалович's own account: USD 9,000 via 1 route(s)",
        "Эргашев Сардор Акмалович approved USD 18,400 to Erga Trade LLC, run by the approver's sister",
        "formula_2026.docx copied to USB TS128-44120 on PC-PURCH-02",
        "Эргашев Сардор Акмалович placed in Dairy plant while staying in Tbilisi"]
    assert res["ungrounded"] == 0 and res["quarantined"] == 1       # the payment order, which is not a payment


def test_what_two_brothers_did_is_not_blamed_on_one_of_them(tmp_path, no_model):
    """B. Tursunov of the door log and of the approvals is Baxrom or his brother Bekzod: no finding may say which.
    The notary wrote the name in full, so that one visit does contradict the hotel in Batumi."""
    build(write_case(tmp_path / "docs", SCHOOL), tmp_path / "case.rl", source="code", log=quiet)
    assert [t.split(" placed ")[1] for t in found(tmp_path / "case.rl")] == ["in Notary office of G. Sharipova while staying in Batumi"]


def test_the_audit_trail_says_who_was_taken_for_whom(tmp_path):
    build(write_case(tmp_path / "docs", DAIRY), tmp_path / "case.rl", source="code", log=quiet)
    db = graph.connect(tmp_path / "case.rl")
    docs = {d["id"]: d for d in audit.trail(db)[0]["details"]["documents"]}
    db.close()
    assert docs["stay"]["read_as"] == [["Ergashev S.", "Эргашев Сардор Акмалович"]] and docs["stay"]["extraction"] == "code"
    assert "read_as" not in docs["pc"]


def test_bank_formats_are_read_by_their_own_readers_among_other_papers(tmp_path, no_model):
    from alibi.judge import sample_documents
    case = write_case(tmp_path / "docs", DAIRY)
    for name, content in sample_documents(True, 1200).items():
        (case / name).write_bytes(content)
    res = build(case, tmp_path / "case.rl", source="code", log=quiet)
    origins = {c["id"]: c["source"] for c in res["coverage"]}
    assert sorted(set(origins.values())) == ["code", "structured:alibi-ledger-v1"]


CLINIC = ROOT / "unseen_cases" / "clinic"


@pytest.mark.parametrize("case, least", [("demo", (94, 29, 16)), ("clinic", (56, 26, 12))])
def test_the_two_opened_cases_without_a_model(case, least, no_model):
    """What code alone reads of the two cases whose documents were seen while it was written: a floor, not a score of
    how it does on a new case (unseen_cases/README.md has that)."""
    kw = {} if case == "demo" else dict(cases=CLINIC / "documents", reference=CLINIC / "reference.json", expected=CLINIC / "expected.json",
                                        settings=load_settings(CLINIC / "case_settings.json"))
    res = evaluate(source="code", **kw)
    events, relations, findings = least
    assert res["events"]["tp"] >= events and res["events_strict"]["tp"] >= events
    assert res["relations"]["admitted_correct"] >= relations
    assert res["findings"]["found"] >= findings and res["findings"]["false_positives"] == 0
    assert res["entities"]["one_taken_for_several"] == []
    if case == "clinic":                # the demo's reference leaves out facts that are true (other rows of the same lists)
        assert res["events"]["fp"] == 0 and res["relations"]["admitted_wrong"] == 0
        assert res["entities"]["not_found"] == [] and res["entities"]["not_in_reference"] == []


def test_the_score_says_what_became_of_each_fact_that_was_not_read(tmp_path, no_model):
    """Listed for a person, held for review, read but otherwise, or lost in silence (D50)."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "gate.txt").write_text("Depot, 3 Canal Road. Gate journal\n\n04.03.2026 08:10  Nodir Yakubov  IN\n04.03.2026 17:05  Nodir Yakubov  OUT\nAt 02:30 on 05.03.2026 Nodir Yakubov came back to the Depot.\nNodir Yakubov brought the keys back.\n", encoding="utf-8")
    (docs / "staff.txt").write_text("STAFF LIST, 1 May 2026\nName               Position     Since\nNodir Yakubov      Cashier      01.02.2020\nRano Saidova       Engineer     15.06.2018\n", encoding="utf-8")
    (docs / "case_settings.json").write_text(json.dumps({"name": "Depot", "timezone": "+05:00", "locations": [{"id": "loc:depot", "name": "Depot, 3 Canal Road", "city": "Jizzakh", "aliases": ["the Depot"]}]}), encoding="utf-8")
    who, other, firm = "person:nodir_yakubov", "person:rano_saidova", "org:depot"
    people = [{"id": who, "type": "Person", "name": "Nodir Yakubov"}, {"id": other, "type": "Person", "name": "Rano Saidova"}, {"id": firm, "type": "Organization", "name": "Depot LLC"}]

    def event(kind, at, quote, person=who):
        return {"kind": kind, "at": at, "basis": "record", "participants": [{"id": person, "role": "actor"}], "location": "loc:depot", "quote": quote}
    reference = {"gate": {"doc_type": "access_log", "entities": people, "relations": [], "events": [
                     event("BADGE_IN", "2026-03-04T08:10:00+05:00", "04.03.2026 08:10  Nodir Yakubov  IN", other),                     # read, as somebody else's
                     event("ARRIVAL", "2026-03-05T02:30:00+05:00", "At 02:30 on 05.03.2026 Nodir Yakubov came back to the Depot."),
                     event("OTHER", "2026-03-05T12:00:00+05:00", "Nodir Yakubov brought the keys back.")]},
                 "staff": {"doc_type": "hr_record", "entities": people, "events": [], "relations": [{"type": "EMPLOYED_BY", "from": who, "to": firm, "quote": "Nodir Yakubov      Cashier      01.02.2020"}]}}
    (tmp_path / "reference.json").write_text(json.dumps(reference), encoding="utf-8")
    (tmp_path / "expected.json").write_text('{"contradictions": []}', encoding="utf-8")
    got = evaluate(source="code", cases=docs, reference=tmp_path / "reference.json", expected=tmp_path / "expected.json", settings=load_settings(docs / "case_settings.json"))["not_read"]
    assert [(x["document"], x["line"], x["became"]) for x in got["items"]] == [("gate", 3, "read_otherwise"), ("gate", 5, "listed_for_a_person"), ("gate", 6, "silent"), ("staff", 3, "held_for_review")]
    assert got["facts"] == 4 and got["silent"] == 1 and got["lines_for_a_person"] == 2


def test_another_case_needs_its_own_reference(tmp_path):
    with pytest.raises(ValueError, match="reference"):
        evaluate(cases=write_case(tmp_path / "docs", DAIRY), source="code")


def test_the_cache_source_says_which_documents_it_lacks(tmp_path):
    case = tmp_path / "docs"
    case.mkdir()
    (case / "old.txt").write_text("Some text", encoding="utf-8")
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "old.json").write_text(json.dumps({"doc_type": "other", "events": [], "_alibi": {"source_sha256": "0" * 64}}), encoding="utf-8")
    with pytest.raises(SystemExit, match="old .*stale"):
        build(case, tmp_path / "case.rl", source="cache", cache_dir=cache, log=quiet)


def test_sources_are_checked(tmp_path):
    with pytest.raises(ValueError, match="Unsupported"):
        build(tmp_path, tmp_path / "case.rl", source="guess")
    assert set(pipeline.SEPARATE) <= set(pipeline.SOURCES)
