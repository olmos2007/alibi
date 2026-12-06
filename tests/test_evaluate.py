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
    """Right rule and words but evidence from other documents is not the planted contradiction."""
    from alibi.expected import score
    good = {"id": "f1", "rule": "R8", "title": "file copied to USB", "evidence_docs": ["27_usb_device_log"]}
    wrong = {"id": "f2", "rule": "R8", "title": "file copied to USB", "evidence_docs": ["03_email"]}
    exp = [("R8", r"usb", ("27",))]
    assert score([good], exp)["found"] == 1
    s = score([wrong], exp)
    assert s["found"] == 0 and s["unexpected"] == ["file copied to USB"]


def test_model_ids_are_mapped_by_name_not_compared_literally(tmp_path):
    """A model cannot guess the reference's ids. The reference extraction with every person id renamed
    must still score 99/99 events: names decide, and an id once mapped stays mapped in later documents."""
    import json
    from alibi.evaluate import evaluate
    from alibi.pipeline import ROOT
    gt = json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8"))
    for doc_id, raw in gt.items():
        if doc_id.startswith("_"):
            continue
        text = json.dumps(raw, ensure_ascii=False)
        for pid in sorted({p for p in __import__("re").findall(r"person:[a-z_]+", text)}):
            text = text.replace(f'"{pid}"', f'"person:model_{pid.split(":")[1]}"')
        (tmp_path / f"{doc_id}.json").write_text(text, encoding="utf-8")
    res = evaluate(cache_dir=tmp_path)
    for key in ("events", "events_strict"):
        ev = res[key]
        assert (ev["tp"], ev["fp"], ev["fn"]) == (99, 0, 0), (key, ev)


def test_id_without_prefix_is_repaired_from_its_type():
    from alibi.extract import Registry, normalise
    reg = Registry()
    reg.add({"id": "person:dilnoza_karimova", "type": "Person", "name": "Dilnoza Karimova", "aliases": ["KARIMOVA D."]})
    text = "08:51:07  0003  KARIMOVA D.    MAIN-TURNSTILE-1    IN" + chr(10)
    raw = {"entities": [{"id": "d_karimova", "type": "Person", "name": "KARIMOVA D."}],
           "events": [{"kind": "BADGE_IN", "at": "2026-03-12T08:51:07+05:00", "basis": "record",
                       "quote": "08:51:07  0003  KARIMOVA D.    MAIN-TURNSTILE-1    IN",
                       "participants": [{"id": "d_karimova", "role": "holder"}]}]}
    ev = normalise(raw, "16_x", text, reg)["events"][0]
    assert ev["participants"] == [{"id": "person:dilnoza_karimova", "role": "holder"}] and ev["admissible"]


def test_strict_match_needs_every_participant_with_its_role():
    """Partial match: one shared participant is enough. Strict: same participants, same roles."""
    ref = ev(participants=[{"id": "org:aurelis_freight_group", "role": "payer"},
                           {"id": "org:tashkent_pallet_works", "role": "payee"}])
    swapped = ev(participants=[{"id": "org:aurelis_freight_group", "role": "payee"},
                               {"id": "org:tashkent_pallet_works", "role": "payer"}])
    one_missing = ev(participants=[{"id": "org:aurelis_freight_group", "role": "payer"}])
    extra = ev(participants=ref["participants"] + [{"id": "person:rustam_aliev", "role": "approver"}])
    assert _match(ref, copy.deepcopy(ref), strict=True)
    assert _match(ref, extra, strict=True)
    for pred in (swapped, one_missing):
        assert _match(ref, pred) and not _match(ref, pred, strict=True)


def test_readme_table_gets_partial_and_strict_columns(tmp_path):
    from alibi.evaluate import write_readme
    readme = tmp_path / "README.md"
    readme.write_text("x\n<!-- EVAL:START -->\n| old | row |\n<!-- EVAL:END -->\ny\n", encoding="utf-8")
    part = {"precision": 0.5, "recall": 0.25, "tp": 1, "fp": 1, "fn": 3, "ungrounded": 2}
    res = {"events": part, "events_strict": {**part, "tp": 0, "fn": 4, "precision": 0.0, "recall": 0.0},
           "findings": {"precision": 1.0, "recall": 0.5, "found": 1, "planted": 2}}
    write_readme(res, "model x", readme)
    text = readme.read_text(encoding="utf-8")
    assert "Events matched (strict)" in text and "| model x | 0.500 | 0.250 | 1/4 | 0.000 | 0.000 | 0/4 | 2 |" in text
    assert "| old | row |" not in text
