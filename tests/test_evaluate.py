"""Evaluator must not count look-alike events as correct extractions."""
import copy

import pytest

from alibi.evaluate import _match


def ev(**kw):
    base = {"kind": "PAYMENT", "at": "2026-03-12T16:22:00+05:00", "basis": "record", "claimant": None,
            "participants": [{"id": "org:aurelis_freight_group", "role": "payer"}],
            "amount": 49800.0, "currency": "USD",
            "from_account": "acct:uz44ttrb0000100000452201", "to_account": "acct:uz71ttrb0000202600317745",
            "location": None, "devices": [], "file": None, "contract": None}
    base.update(kw)
    return base


def test_identical_payment_matches():
    assert _match(ev(), copy.deepcopy(ev()))


@pytest.mark.parametrize("field,value", [
    ("amount", 49500.0),
    ("currency", "UZS"),
    ("to_account", "acct:ae070331234567890123456"),
    ("from_account", "acct:cy17002001280000001200527600"),
])
def test_payment_differs_in_one_field(field, value):
    assert not _match(ev(), ev(**{field: value}))


@pytest.mark.parametrize("field", ["amount", "to_account"])
def test_missing_value_is_not_a_match(field):
    """'not provided' in the prediction must not count as agreement with the reference."""
    assert not _match(ev(), ev(**{field: None}))


def test_access_event_needs_same_device():
    ref = ev(kind="USB_MOUNT", at="2026-04-02T19:09:12+05:00", amount=None, currency=None,
             from_account=None, to_account=None, devices=["device:ws-proc-07", "device:kst-8gb-0921"],
             participants=[{"id": "person:timur_saidov", "role": "credential"}])
    other = copy.deepcopy(ref)
    other["devices"] = ["device:ws-proc-08", "device:kst-8gb-0922"]
    assert _match(ref, copy.deepcopy(ref))
    assert not _match(ref, other)


def test_extra_device_passes_the_partial_score_and_fails_the_strict_one():
    """Roadmap 1.4, B14: a device the reference does not name is an error the strict score must see."""
    ref = ev(kind="FILE_ACCESS", amount=None, currency=None, from_account=None, to_account=None,
             devices=["device:ws-proc-07"], file="file:tariffs_2026_master.xlsx")
    extra = ev(**{**ref, "devices": ["device:ws-proc-07", "device:kst-8gb-0921"]})
    assert _match(ref, extra) and not _match(ref, extra, strict=True)
    assert _match(ref, copy.deepcopy(ref), strict=True)


def test_file_access_needs_same_file():
    ref = ev(kind="FILE_ACCESS", amount=None, currency=None, from_account=None, to_account=None,
             devices=["device:ws-proc-07"], file="file:tariffs_2026_master.xlsx")
    assert not _match(ref, ev(**{**ref, "file": "file:other.xlsx"}))


def test_presence_event_needs_same_location():
    ref = ev(kind="BADGE_IN", amount=None, currency=None, from_account=None, to_account=None,
             location="loc:afg_hq", participants=[{"id": "person:rustam_aliev", "role": "holder"}])
    assert _match(ref, copy.deepcopy(ref))
    assert not _match(ref, ev(**{**ref, "location": "loc:almaty_branch"}))
    assert not _match(ref, ev(**{**ref, "location": None}))


def test_testimony_is_not_a_record():
    ref = ev(kind="SIGNATURE", basis="testimony", claimant="person:rustam_aliev", amount=None, currency=None,
             from_account=None, to_account=None, location="loc:afg_hq",
             participants=[{"id": "person:rustam_aliev", "role": "signer"}])
    assert not _match(ref, ev(**{**ref, "basis": "record", "claimant": None}))
    assert not _match(ref, ev(**{**ref, "claimant": "person:malika_yusupova"}))


def test_optional_field_absent_in_reference_is_ignored():
    """If the reference has no value, the prediction is not penalised for having one."""
    ref = ev(location=None)
    assert _match(ref, ev(location="loc:afg_hq"))


def test_planted_finding_needs_the_right_documents():
    """Right rule and people but evidence from other documents is not the planted contradiction."""
    from alibi.expected import score
    good = {"id": "f1", "rule": "R8", "title": "file copied to USB", "evidence_docs": ["27_usb_device_log"],
            "subjects": ["person:timur_saidov", "device:kst-8gb-0921"], "facts": {}}
    wrong = {**good, "id": "f2", "evidence_docs": ["03_email"]}
    exp = [("R8", None, ("saidov", "kst 8gb 0921"), ("27",))]
    assert score([good], exp)["found"] == 1
    s = score([wrong], exp)
    assert s["found"] == 0 and s["unexpected"] == ["file copied to USB"] and s["false_positives"] == 1


def test_planted_finding_is_matched_on_structure_not_title_words():
    """Audit A7: the title text does not decide. Same title, other person implicated: not a match;
    right person under an id the model chose and a different title: a match."""
    from alibi.expected import score
    exp = [("R9", None, ("aliev", "yusupova"), ("18",))]
    base = {"id": "f", "rule": "R9", "evidence_docs": ["18_interview"], "facts": {}}
    words_only = {**base, "title": "Rustam Aliev denies any tie to Malika Yusupova",
                  "subjects": ["person:rustam_aliev", "person:timur_saidov"]}
    model_ids = {**base, "id": "g", "title": "R9 finding", "subjects": ["person:p1", "person:p2"]}
    assert score([words_only], exp)["found"] == 0
    assert score([model_ids], exp)["found"] == 0
    assert score([model_ids], exp, names={"person:p1": "R. Aliev", "person:p2": "YUSUPOVA M."})["found"] == 1


def test_rule_variant_must_match():
    from alibi.expected import score
    f = {"id": "f", "rule": "R4", "title": "x", "evidence_docs": ["11_a", "12_b", "13_c"], "subjects": [],
         "facts": {"check": "kickback"}}
    assert score([f], [("R4", "round trip", (), ("11", "12", "13"))])["found"] == 0


@pytest.fixture(scope="module")
def renamed_reference(tmp_path_factory):
    """The reference extraction with every person id renamed, scored as a model's output."""
    import json
    import re
    from alibi.evaluate import evaluate
    from alibi.pipeline import ROOT
    cache = tmp_path_factory.mktemp("renamed")
    gt = json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8"))
    for doc_id, raw in gt.items():
        if doc_id.startswith("_"):
            continue
        text = json.dumps(raw, ensure_ascii=False)
        for pid in sorted({p for p in re.findall(r"person:[a-z_]+", text)}):
            text = text.replace(f'"{pid}"', f'"person:model_{pid.split(":")[1]}"')
        (cache / f"{doc_id}.json").write_text(text, encoding="utf-8")
    return evaluate(cache_dir=cache)


def test_model_ids_are_mapped_by_name_not_compared_literally(renamed_reference):
    """A model cannot guess the reference's ids. The reference extraction with every person id renamed
    must still score 99/99 events: names decide, and an id once mapped stays mapped in later documents."""
    for key in ("events", "events_strict"):
        ev = renamed_reference[key]
        assert (ev["tp"], ev["fp"], ev["fn"]) == (99, 0, 0), (key, ev)


def test_reference_gets_full_marks_on_admission_schema_abstention_and_quote_support(renamed_reference):
    """Roadmap 1.4, B15: the extra metrics are computed, and the reference itself scores perfectly on them
    (a metric the reference fails would be measuring something else)."""
    res = renamed_reference
    assert res["admission"] == {"admitted_correct": 99, "admitted_wrong": 0, "held_correct": 0, "held_wrong": 0,
                                "precision": 1.0, "recall": 1.0, "f1": 1.0, "wrong_held": 0.0}
    assert res["schema"]["validity_rate"] == 1.0 and res["schema"]["problems"] == {}
    assert res["abstention"]["rate"] == 0.0 and res["abstention"]["documents_with_reference_events"] > 0
    assert res["events"]["quote_support_rate"] == 1.0
    fi, n_docs = res["findings"], res["schema"]["documents"]
    assert fi["false_positives_per_100_documents"] == round(100 * fi["false_positives"] / n_docs, 1)
    for f in res["field_accuracy"]["fields"].values():
        assert set(f) == {"correct", "wrong", "missing", "of", "accuracy", "precision", "recall", "f1", "not_evaluable"}
        assert f["correct"] == f["of"] and f["precision"] == f["recall"] == 1.0


def test_id_without_prefix_is_repaired_from_its_type():
    from alibi.extract import Registry, normalise
    reg = Registry()
    reg.add({"id": "person:dilnoza_karimova", "type": "Person", "name": "Dilnoza Karimova", "aliases": ["KARIMOVA D."]})
    text = "Date  : 12.03.2026" + chr(10) + "08:51:07  0003  KARIMOVA D.    MAIN-TURNSTILE-1    IN" + chr(10)
    raw = {"entities": [{"id": "d_karimova", "type": "Person", "name": "KARIMOVA D."}],
           "events": [{"kind": "BADGE_IN", "at": "2026-03-12T08:51:07+05:00", "basis": "record",
                       "quote": "08:51:07  0003  KARIMOVA D.    MAIN-TURNSTILE-1    IN",
                       "participants": [{"id": "d_karimova", "role": "holder"}]}]}
    ev = normalise(raw, "16_x", text, reg)["events"][0]
    assert ev["participants"] == [{"id": "person:dilnoza_karimova", "role": "holder"}] and ev["admissible"]


def test_strict_match_needs_exactly_the_reference_participants_and_roles():
    """Partial match: one shared participant is enough. Strict: same participants, same roles, no extras
    (audit A6: an extra participant used to pass the strict check)."""
    ref = ev(participants=[{"id": "org:aurelis_freight_group", "role": "payer"},
                           {"id": "org:tashkent_pallet_works", "role": "payee"}])
    swapped = ev(participants=[{"id": "org:aurelis_freight_group", "role": "payee"},
                               {"id": "org:tashkent_pallet_works", "role": "payer"}])
    one_missing = ev(participants=[{"id": "org:aurelis_freight_group", "role": "payer"}])
    extra = ev(participants=ref["participants"] + [{"id": "person:rustam_aliev", "role": "approver"}])
    assert _match(ref, copy.deepcopy(ref), strict=True)
    for pred in (swapped, one_missing, extra):
        assert _match(ref, pred) and not _match(ref, pred, strict=True)


PAYER = [{"id": "org:aurelis_freight_group", "role": "payer"}, {"id": "org:tashkent_pallet_works", "role": "payee"}]


@pytest.mark.parametrize("name,change,partial,strict", [
    ("payer and payee swapped", {"participants": [{**PAYER[0], "role": "payee"}, {**PAYER[1], "role": "payer"}]}, True, False),
    ("one digit of the amount", {"amount": 49900.0}, False, False),
    ("currency", {"currency": "EUR"}, False, False),
    ("date moved a day", {"at": "2026-03-13T16:22:00+05:00"}, False, False),
    ("participant removed", {"participants": PAYER[:1]}, True, False),
    ("participant added", {"participants": PAYER + [{"id": "person:rustam_aliev", "role": "approver"}]}, True, False),
    ("approver relabelled", {"participants": [PAYER[0], {**PAYER[1], "role": "approver"}]}, True, False),
    ("account suffix", {"to_account": "acct:uz71ttrb0000202600317746"}, False, False),
    ("same instant in UTC", {"at": "2026-03-12T11:22:00+00:00"}, True, True),
    ("time zone wrong by 5 h", {"at": "2026-03-12T16:22:00+00:00"}, False, False),
])
def test_evaluator_catches_each_mutation(name, change, partial, strict):
    """Plan 1.2, 7.4: one change at a time to a correct payment."""
    ref = ev(participants=PAYER)
    pred = {**copy.deepcopy(ref), **copy.deepcopy(change)}
    assert (_match(ref, pred), _match(ref, pred, strict=True)) == (partial, strict), name


def test_field_accuracy_shows_which_field_is_wrong():
    from alibi.evaluate import _field_accuracy
    ref = {"d": {"events": [ev(participants=PAYER)]}}
    pred = {"d": {"events": [ev(participants=[{**PAYER[0], "role": "payee"}, {**PAYER[1], "role": "payer"}],
                                amount=1.0)]}}
    fa = _field_accuracy(["d"], ref, pred)["fields"]
    assert fa["participants"]["accuracy"] == 1.0 and fa["roles"]["accuracy"] == 0.0
    assert fa["amount"]["accuracy"] == 0.0 and fa["currency"]["accuracy"] == 1.0


def test_field_accuracy_separates_wrong_missing_and_not_evaluable():
    from alibi.evaluate import _field_accuracy
    ref = {"d": {"events": [ev(participants=PAYER), ev(participants=PAYER, at="2026-03-13T10:00:00+05:00")]}}
    pred = {"d": {"events": [ev(participants=PAYER, amount=1.0, location="loc:afg_hq"),
                             ev(participants=PAYER, at="2026-03-13T10:00:00+05:00", amount=None)]}}
    fa = _field_accuracy(["d"], ref, pred)["fields"]
    assert {k: fa["amount"][k] for k in ("correct", "wrong", "missing", "of")} == \
        {"correct": 0, "wrong": 1, "missing": 1, "of": 2}
    assert fa["amount"]["precision"] == 0.0 and fa["amount"]["recall"] == 0.0
    # the reference sets no location: the model's value is neither right nor wrong, but it is reported
    assert fa["location"]["not_evaluable"] == 1 and fa["location"]["of"] == 0 and fa["location"]["accuracy"] is None


def test_admission_counts_wrong_facts_that_reached_the_graph():
    """A fact that is not exactly the reference but was admitted is the validator's miss."""
    from alibi.evaluate import _admission, _pairs
    ref = {"d": {"events": [ev(participants=PAYER), ev(participants=PAYER, at="2026-03-20T10:00:00+05:00")]}}
    right, wrong, held_right, held_wrong = (ev(participants=PAYER), ev(participants=PAYER, amount=1.0),
                                            ev(participants=PAYER, at="2026-03-20T10:00:00+05:00"),
                                            ev(participants=PAYER, currency="EUR"))
    for e, admitted in ((right, True), (wrong, True), (held_right, False), (held_wrong, False)):
        e["admissible"] = admitted
    pred = {"d": {"events": [right, wrong, held_right, held_wrong]}}
    pairs, _ = _pairs(["d"], ref, pred, strict=True)
    adm = _admission(["d"], pred, pairs)
    assert (adm["admitted_correct"], adm["admitted_wrong"], adm["held_correct"], adm["held_wrong"]) == (1, 1, 1, 1)
    assert adm["precision"] == 0.5 and adm["recall"] == 0.5 and adm["wrong_held"] == 0.5


def test_schema_and_abstention_are_reported_per_document():
    from alibi.evaluate import _abstention, _schema
    pred = {"a": {"warnings": ["unknown event kind WIRE -> OTHER"]}, "b": {"warnings": []}, "c": {"warnings": []}}
    sch = _schema(["a", "b", "c"], pred)
    assert sch["valid_documents"] == 2 and sch["problems"] == {"unknown_event_kind": 1}
    ref = {"a": {"events": [ev()]}, "b": {"events": [ev()]}, "c": {"events": []}}
    raw = {"a": {"events": [{}]}, "b": {"events": []}, "c": {"events": []}}
    ab = _abstention(["a", "b", "c"], ref, raw, missing=[])
    assert (ab["documents_with_reference_events"], ab["documents"], ab["rate"]) == (2, ["b"], 0.5)
    assert _abstention(["a", "b", "c"], ref, raw, missing=["b"])["documents"] == []   # not run is not abstained


def test_readme_table_gets_partial_and_strict_columns(tmp_path):
    from alibi.evaluate import write_readme
    readme = tmp_path / "README.md"
    readme.write_text("x\n<!-- EVAL:START -->\n| old | row |\n<!-- EVAL:END -->\ny\n", encoding="utf-8")
    part = {"precision": 0.5, "recall": 0.25, "f1": 0.333, "tp": 1, "fp": 1, "fn": 3, "ungrounded": 2}
    res = {"events": part, "events_strict": {**part, "tp": 0, "fn": 4, "precision": 0.0, "recall": 0.0, "f1": 0.0},
           "findings": {"precision": 1.0, "recall": 0.5, "f1": 0.667, "found": 1, "planted": 2}}
    write_readme(res, "model x", readme)
    text = readme.read_text(encoding="utf-8")
    assert "Matched (strict)" in text
    assert "| model x | 0.500 / 0.250 / 0.333 | 1/4 | 0.000 / 0.000 / 0.000 | 0/4 | 2 | 1.000 / 0.500 / 0.667 | 1/2 |" in text
    assert "| old | row |" not in text


def test_readme_table_of_checks_comes_from_the_scorer(tmp_path):
    """Roadmap 1.4, B15: quote support, schema validity, admission, abstention and false findings reach
    the README through `alibi eval --write-readme`, not by hand; a README without the markers keeps
    only the score table (previous test)."""
    from alibi.evaluate import write_readme
    readme = tmp_path / "README.md"
    readme.write_text("x\n<!-- EVAL:START -->\n<!-- EVAL:END -->\nm\n<!-- EVAL-CHECKS:START -->\n"
                      "<!-- EVAL-CHECKS:END -->\ny\n", encoding="utf-8")
    part = {"precision": 0.5, "recall": 0.25, "f1": 0.333, "tp": 1, "fp": 1, "fn": 3, "ungrounded": 1,
            "quote_support_rate": 0.5}
    res = {"events": part, "events_strict": {**part, "tp": 0, "fn": 4},
           "findings": {"precision": 1.0, "recall": 0.5, "f1": 0.667, "found": 1, "planted": 2,
                        "false_positives_per_100_documents": 3.3},
           "schema": {"documents": 3, "valid_documents": 2},
           "admission": {"admitted_correct": 1, "admitted_wrong": 2, "held_correct": 3, "held_wrong": 4},
           "abstention": {"documents_with_reference_events": 3, "documents_with_no_events": 1}}
    write_readme(res, "model x", readme)
    write_readme(res, "model x", readme)
    text = readme.read_text(encoding="utf-8")
    assert text.count("| model x |") == 2                                   # one row in each table
    assert "| Extraction | Quotes found in their document | Documents that follow the schema |" in text
    assert "| model x | 0.500 | 2/3 | 1/3 | 1/4 | 4/6 | 1/3 | 3.3 |" in text
    assert text.endswith("<!-- EVAL-CHECKS:END -->\ny\n")
    res["findings"]["false_positives_per_100_documents"] = None             # the case was not rebuilt
    write_readme(res, "model x", readme)
    assert "| 1/3 | not run |" in readme.read_text(encoding="utf-8")


@pytest.mark.parametrize("strict", [False, True])
def test_matching_does_not_lose_events_due_to_input_order(strict):
    from alibi.evaluate import _pairs, _score_events
    ref = {"d": {"events": [ev(at="2026-03-12T10:00:00+05:00"),
                            ev(at="2026-03-12T10:03:00+05:00")]}}
    first = ev(at="2026-03-12T10:01:00+05:00")
    second = ev(at="2026-03-12T09:59:00+05:00")
    for events in ([first, second], [second, first]):
        pred = {"d": {"events": events}}
        pairs, ambiguous = _pairs(["d"], ref, pred, strict)
        assert len(pairs["d"]) == 2 and ambiguous == 1
        score = _score_events(["d"], ref, pred, strict)
        assert (score["tp"], score["fp"], score["fn"]) == (2, 0, 0)
