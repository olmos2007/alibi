"""Audit A5: who paid whom must agree with the document's own structure, not only appear in it.

Each test takes a genuine reference fact from the demo case, changes one thing a model could get
wrong, and checks that the fact is held back with a reason; the genuine fact stays admissible."""
import copy
import json

import pytest

from alibi.documents import read_document
from alibi.extract import Registry, normalise
from alibi.money_checks import acct_key, statement_side, swift_accounts
from alibi.pipeline import ROOT, load_gazetteer, seed_registry

GT = json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8"))


def registry():
    reg = Registry()
    seed_registry(reg, load_gazetteer())
    for raw in GT.values():
        if isinstance(raw, dict):
            for e in raw.get("entities", []):
                reg.add(e)
    return reg


def text(doc):
    return read_document(next((ROOT / "case_files").glob(doc + ".*")))


def fact(doc, kind, quote_start):
    return copy.deepcopy(next(e for e in GT[doc]["events"] if e["kind"] == kind and e["quote"].startswith(quote_start)))


def check(doc, ev):
    return normalise({"events": [ev]}, doc, text(doc), registry())["events"][0]


def roles(ev, mapping):
    for p in ev["participants"]:
        p["role"] = mapping.get(p["role"], p["role"])
    return ev


STATEMENT = "11_bank_statement_AFG_operating_2026-03"
SWIFT = "13_swift_mt103_copies"
APPROVALS = "14_erp_payment_run_approvals"
LEDGER = "15_revenue_ledger_Q1_extract"


def test_statement_columns_and_swift_fields_are_read():
    lines = text(STATEMENT).splitlines()
    debit = next(i for i, ln in enumerate(lines) if ln.startswith("02.03.2026  11:40"))
    assert statement_side(lines, debit, 12350.0) == "debit"
    lines12 = text("12_bank_statement_kestrel_excerpt").splitlines()
    credit = next(i for i, ln in enumerate(lines12) if ln.startswith("18.03.2026  11:02"))
    assert statement_side(lines12, credit, 49500.0) == "credit"
    sw = text(SWIFT).splitlines()
    i = next(i for i, ln in enumerate(sw) if ln.startswith(":32A:260331"))
    assert swift_accounts(sw, i) == (acct_key("CY17002001280000001200527600"), acct_key("UZ44TTRB0000100000452201"))


@pytest.mark.parametrize("doc,kind,quote", [
    (STATEMENT, "PAYMENT", "02.03.2026"), (STATEMENT, "PAYMENT", "31.03.2026"), (SWIFT, "PAYMENT", ":32A:260331"),
    (APPROVALS, "APPROVAL", "PR-0318"), (LEDGER, "JOURNAL_ENTRY", "JE-2026-0977"),
])
def test_genuine_money_facts_stay_admissible(doc, kind, quote):
    ev = check(doc, fact(doc, kind, quote))
    assert ev["admissible"], ev["quarantine"]


def test_payment_reversed_on_a_statement_is_held_back():
    """Roles and accounts both swapped: internally consistent, but the amount is in the Debit column."""
    ev = fact(STATEMENT, "PAYMENT", "02.03.2026")
    ev["from_account"], ev["to_account"] = ev["to_account"], ev["from_account"]
    out = check(STATEMENT, roles(ev, {"payer": "payee", "payee": "payer"}))
    assert not out["admissible"] and "debit of its own account" in " ".join(out["quarantine"])


def test_payer_and_payee_swapped_is_held_back():
    """Accounts right, roles swapped: the statement's holder would be the payee of its own debit."""
    out = check(STATEMENT, roles(fact(STATEMENT, "PAYMENT", "02.03.2026"), {"payer": "payee", "payee": "payer"}))
    assert not out["admissible"] and "holds the sending account" in " ".join(out["quarantine"])


def test_swift_accounts_swapped_is_held_back():
    ev = fact(SWIFT, "PAYMENT", ":32A:260331")
    ev["from_account"], ev["to_account"] = ev["to_account"], ev["from_account"]
    out = check(SWIFT, ev)
    why = " ".join(out["quarantine"])
    assert not out["admissible"] and "ordering account (:50)" in why and "beneficiary account (:59)" in why


def test_approver_and_requester_swapped_is_held_back():
    out = check(APPROVALS, roles(fact(APPROVALS, "APPROVAL", "PR-0318"), {"approver": "requester", "requester": "approver"}))
    why = " ".join(out["quarantine"])
    assert not out["admissible"] and "'approved by' column" in why and "'requested by' column" in why


def test_journal_entry_poster_and_approver_swapped_is_held_back():
    out = check(LEDGER, roles(fact(LEDGER, "JOURNAL_ENTRY", "JE-2026-0977"), {"poster": "approver", "approver": "poster"}))
    assert not out["admissible"] and "'posted by' column" in " ".join(out["quarantine"])


def test_participant_named_only_far_from_the_line_is_held_back():
    """Kestrel is named in the statement, but not on the 02.03 line about Tashkent Pallet Works."""
    ev = fact(STATEMENT, "PAYMENT", "02.03.2026")
    for p in ev["participants"]:
        if p["role"] == "payee":
            p["id"] = "org:kestrel_supply"
    out = check(STATEMENT, ev)
    assert not out["admissible"] and "not named on or near the quoted line" in " ".join(out["quarantine"])


def test_account_ids_have_one_canonical_form():
    """'acct:UZ44 TTRB 0000 ...', a bare 'UZ44TTRB0000...' and 'acct:uz44ttrb0000...' are one account."""
    ev = fact(STATEMENT, "PAYMENT", "02.03.2026")
    canonical = ev["from_account"], ev["to_account"]
    ev["from_account"] = "acct:UZ44 TTRB 0000 1000 0045 2201"
    ev["to_account"] = "UZ09 TTRB 0000 1000 0077 1180"
    out = check(STATEMENT, ev)
    assert (out["from_account"], out["to_account"]) == canonical
    assert out["admissible"], out["quarantine"]


def test_money_account_pointing_to_another_entity_type_is_held_back():
    """A model wrote from_account 'file:bank_account'; the words are in the document, the account is not."""
    ev = fact(STATEMENT, "PAYMENT", "02.03.2026")
    ev["from_account"] = "file:bank_account"
    out = check(STATEMENT, ev)
    assert not out["admissible"] and "from_account file:bank_account is not an account" in out["quarantine"]


def test_reference_field_of_the_wrong_type_is_cleared_with_a_warning():
    doc = "16_access_control_log_HQ_2026-03-12"
    ev = fact(doc, "BADGE_IN", "08:51:07")
    ev["location"], ev["devices"] = "person:dilnoza_karimova", ["loc:afg_hq"]
    res = normalise({"events": [ev]}, doc, text(doc), registry())
    out = res["events"][0]
    assert out["location"] is None and out["devices"] == []
    assert any("is not a Location, cleared" in w for w in res["warnings"])
    assert any("not devices, cleared" in w for w in res["warnings"])


def test_payment_account_with_same_suffix_is_not_supported():
    ev = fact(STATEMENT, "PAYMENT", "02.03.2026")
    ev["to_account"] = "acct:uz99fake9999999999991180"
    result = check(STATEMENT, ev)
    assert not result["admissible"] and "to_account" in result["unverified"]


@pytest.mark.parametrize("text,expected", [
    ("Account: AB12 TEST 1234", True),
    ("Account: AB12-TEST-1234", True),
    ("Account: AB99 TEST 1234", False),
    ("Account: AB12 TEST\n1234", False),
    ("Account: XAB12TEST1234", False),
    ("Account: AB12TEST12345", False),
])
def test_full_account_match_does_not_accept_suffix_or_cross_line(text, expected):
    from alibi.extract import account_stated
    assert account_stated("acct:ab12test1234", text) is expected
