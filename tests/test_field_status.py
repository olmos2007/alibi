# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Each checked field of a fact records what its check found (ALIBI 2.0 plan 5, 28.2; G1-3).

Before, an event kept only a list of the fields that failed (`unverified`) and the reasons it was
held back; nothing said which fields were checked and passed, which were not checked at all, or
which failed on an event that was still admitted after the value was cleared."""
import copy
import json

import pytest

from alibi import graph
from alibi.documents import read_document
from alibi.extract import (EVENT_FIELD_CHECKS, FIELD_STATUSES, RELATION_FIELD_CHECKS, NormalisedSchemaError,
                           Registry, load_raw_cache, normalise, validate_normalised)
from alibi.pipeline import ROOT, build, load_gazetteer, seed_registry

GT = json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8"))
STATEMENT = "11_bank_statement_AFG_operating_2026-03"


def registry() -> Registry:
    r = Registry()
    seed_registry(r, load_gazetteer())
    return r


def runs() -> dict:
    """The reference extraction and every stored model run (raw output, as the models wrote it)."""
    out = {"reference": {k: v for k, v in GT.items() if not k.startswith("_")}}
    for d in sorted((ROOT / "data" / "extracted").iterdir()):
        if d.is_dir():
            out[d.name] = {p.stem: load_raw_cache(d, p.stem) for p in sorted(d.glob("*.json"))}
    return out


def value(x: dict, f: str):
    return x.get("at") if f in ("date", "at", "tz") else x.get("participants") if f == "roles" else x.get(f)


@pytest.mark.parametrize("run", sorted(runs()))
def test_every_fact_states_each_field_and_no_admitted_fact_keeps_an_unsupported_value(run):
    """On the reference and on all stored model output: a held-back event names at least one field
    that failed, and an admitted one has every failed field cleared."""
    reg, events = registry(), 0
    for doc, raw in sorted(runs()[run].items()):
        path = next((ROOT / "case_files").glob(doc + ".*"), None)
        if path is None or raw is None:
            continue
        norm = normalise(raw, doc, read_document(path), reg)
        validate_normalised(norm)
        for ev in norm["events"]:
            events += 1
            fs = ev["field_status"]
            assert set(fs) == set(EVENT_FIELD_CHECKS) and set(fs.values()) <= set(FIELD_STATUSES)
            failed = [f for f, s in fs.items() if s == "UNSUPPORTED"]
            if ev["admissible"]:
                assert all(value(ev, f) in (None, "", []) for f in failed), (doc, fs, ev)
            else:
                assert failed, (doc, ev["quarantine"])
        for r in norm["relations"]:
            assert set(r["field_status"]) == set(RELATION_FIELD_CHECKS)
            assert r["admissible"] == ("UNSUPPORTED" not in r["field_status"].values()), (doc, r)
    assert events


def registry_before(doc: str) -> Registry:
    """The registry as a build has it when it reaches `doc`: the earlier documents name the parties."""
    reg = registry()
    for d in sorted(k for k in GT if not k.startswith("_") and k < doc):
        normalise(copy.deepcopy(GT[d]), d, read_document(next((ROOT / "case_files").glob(d + ".*"))), reg)
    return reg


def payment_doc():
    raw = copy.deepcopy(GT[STATEMENT])
    text = read_document(next((ROOT / "case_files").glob(STATEMENT + ".*")))
    i = next(i for i, e in enumerate(raw["events"]) if e["kind"] == "PAYMENT" and e.get("amount"))
    return raw, text, i


def test_a_real_payment_line_with_a_changed_amount_is_marked_and_held_back(tmp_path):
    raw, text, i = payment_doc()
    good = normalise(copy.deepcopy(raw), STATEMENT, text, registry_before(STATEMENT))["events"][i]
    assert good["admissible"] and good["field_status"]["amount"] == "SUPPORTED"
    raw["events"][i]["amount"] = float(raw["events"][i]["amount"]) * 1.01
    reg = registry_before(STATEMENT)
    norm = normalise(raw, STATEMENT, text, reg)
    ev = norm["events"][i]
    assert not ev["admissible"]
    assert ev["field_status"]["amount"] == "UNSUPPORTED"
    assert ev["field_status"]["quote"] == "SUPPORTED" and ev["field_status"]["date"] == "SUPPORTED"
    # the review zone keeps the statuses, so an investigator sees which value failed
    db = graph.connect(tmp_path / "x.rl")
    try:
        graph.init_schema(db)
        graph.write_entities(db, reg.entities)
        graph.write_document(db, STATEMENT, tmp_path / (STATEMENT + ".txt"), text, norm)
        held = [json.loads(r["fs"]) for r in graph.q(db, "MATCH (x:Quarantine {item: 'event'}) "
                                                        "RETURN x.field_status_json AS fs")]
        assert any(fs["amount"] == "UNSUPPORTED" for fs in held)
    finally:
        db.close()


TEXT = "20.04.2026 09:00 Malika Yusupova badge in at the main gate.\n"


def badge(**ev) -> dict:
    base = {"kind": "BADGE_IN", "at": "2026-04-20T09:00:00+05:00", "basis": "record",
            "quote": "Malika Yusupova badge in at the main gate.",
            "participants": [{"id": "person:malika_yusupova", "role": "holder"}]}
    return {"events": [{**base, **ev}]}


def malika() -> Registry:
    r = registry()
    r.add({"id": "person:malika_yusupova", "type": "Person", "name": "Malika Yusupova"})
    return r


def test_a_place_the_document_does_not_name_is_cleared_and_marked_unsupported():
    ev = normalise(badge(location="loc:dubai_office"), "98_x", TEXT, malika())["events"][0]
    assert ev["admissible"] and ev["location"] is None
    assert ev["field_status"]["location"] == "UNSUPPORTED"
    assert ev["field_status"]["participants"] == "SUPPORTED"
    assert ev["field_status"]["roles"] == "NOT_CHECKED"          # only money records have role columns


def test_a_date_only_record_has_no_time_or_offset_to_check():
    text = "20.04.2026 Malika Yusupova badge in at the main gate.\n"
    ev = normalise(badge(at="2026-04-20", quote="Malika Yusupova badge in at the main gate."), "98_x", text,
                   malika())["events"][0]
    assert ev["field_status"]["date"] == "SUPPORTED"
    assert ev["field_status"]["at"] == "NOT_APPLICABLE" and ev["field_status"]["tz"] == "NOT_APPLICABLE"


def test_a_quote_that_is_not_in_the_document_leaves_the_other_fields_unchecked():
    ev = normalise(badge(quote="Malika Yusupova left by the back door."), "98_x", TEXT, malika())["events"][0]
    assert not ev["admissible"]
    assert ev["field_status"]["quote"] == "UNSUPPORTED"
    assert ev["field_status"]["date"] == "NOT_CHECKED" and ev["field_status"]["participants"] == "NOT_CHECKED"


@pytest.mark.parametrize("broken", [
    lambda ev: ev.pop("field_status"),                                         # statuses missing
    lambda ev: ev["field_status"].pop("amount"),                               # one field left out
    lambda ev: ev["field_status"].update(date="VERIFIED"),                     # not a status
    lambda ev: ev["field_status"].update(participants="UNSUPPORTED"),          # admitted, value kept
])
def test_the_writer_refuses_a_fact_whose_field_statuses_break_the_contract(tmp_path, broken):
    norm = normalise(badge(), "98_x", TEXT, malika())
    assert norm["events"][0]["admissible"]
    broken(norm["events"][0])
    db = graph.connect(tmp_path / "x.rl")
    try:
        with pytest.raises(NormalisedSchemaError):
            graph.write_document(db, "98_x", tmp_path / "98_x.txt", TEXT, norm)
        assert graph.q(db, "MATCH (e:Event) RETURN count(e) AS n")[0]["n"] == 0
    finally:
        db.close()


def test_the_case_keeps_each_sources_field_statuses(tmp_path):
    out = tmp_path / "case.rl"
    build(ROOT / "case_files", out, source="ground_truth", log=lambda *a: None)
    db = graph.connect(out, read_only=True)
    try:
        sources = graph.q(db, "MATCH (:Event)-[s:SOURCED_FROM]->(:Document) RETURN s.field_status_json AS fs")
        rels = graph.q(db, "MATCH ()-[r]->() WHERE r.doc IS NOT NULL RETURN r.field_status_json AS fs")
    finally:
        db.close()
    assert sources and all(set(json.loads(r["fs"])) == set(EVENT_FIELD_CHECKS) for r in sources)
    assert rels and all(json.loads(r["fs"]) == {"quote": "SUPPORTED", "from": "SUPPORTED", "to": "SUPPORTED"}
                        for r in rels)
