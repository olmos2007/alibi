# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""D44: tables and records are read from their layout, and names in other grammatical cases are recognised.

The first run on a case the program had not seen held back six true approvals (the amount stood three lines
above 'Approved by') and lost places written 'на складе'. The texts here are from neither case."""
import pytest

from alibi.extract import Registry, normalise
from alibi.inflect import DocWords, is_form_of
from alibi.layout import DocLayout, field_of, pairs_in
from alibi.pipeline import seed_registry

PEOPLE = [("person:botir_umarov", "Botir Umarov", ["Ботир Умаров"]), ("person:nilufar_umarova", "Nilufar Umarova", ["Нилуфар Умарова"]),
          ("person:viktor_lanskoy", "Viktor Lanskoy", ["Виктор Ланской"]), ("person:aygul_seitova", "Aygul Seitova", ["Айгуль Сеитова"])]
FIRMS = [("org:sirdaryo_gips", "Sirdaryo Gips LLC", []), ("org:orion_lab", "Orion Lab LLC", [])]


def registry():
    reg = Registry()
    seed_registry(reg, {"locations": [{"id": "loc:depot", "name": "Depot No. 3, 8 Zavodskaya Street", "aliases": ["склад", "the depot"]},
                                      {"id": "loc:centre", "name": "Civil Registry Centre", "aliases": ["Центр государственных услуг"]}]})
    for eid, name, aliases in PEOPLE + FIRMS:
        reg.add({"id": eid, "name": name, "aliases": aliases})
    return reg


def admit(text, event=None, relation=None, entities=(), reg=None):
    raw = {"entities": list(entities), "events": [event] if event else [], "relations": [relation] if relation else []}
    norm = normalise(raw, "doc", text, reg or registry())
    x = (norm["events"] or norm["relations"] or [None])[0]
    return norm, x


# --- layouts ---
FIXED = """OUTGOING PAYMENTS
Day         Payee                        Paid out      Paid in   Note
----------  ---------------------------  ----------  ----------  ------------------
03.02.2026  Orion Lab LLC                  1,250.00              reagents
            UZ11 0001 2222 3333 4444
05.02.2026  Sirdaryo Gips LLC                          3,400.00  returned deposit
17.02.2026  Orion Lab LLC, second branch    980.00
"""


def test_a_fixed_width_table_gives_each_value_its_column():
    [t] = DocLayout(FIXED.splitlines()).tables
    assert t.fields == ["date", "payee", "debit", "credit", "text"]
    assert [(t.value(r, "payee"), t.value(r, "debit"), t.value(r, "credit")) for r in t.rows] == [
        ("Orion Lab LLC UZ11 0001 2222 3333 4444", "1,250.00", ""), ("Sirdaryo Gips LLC", "", "3,400.00"),
        ("Orion Lab LLC, second branch", "980.00", "")]
    assert t.rows[0].lines() == [4, 5] and t.value(t.rows[2], "text") == ""


@pytest.mark.parametrize("text, kind, cells", [
    ("When | Door | Holder\n---+---+---\n2026-02-03 08:11 | North | Umarov B.\n", "pipe", ["2026-02-03 08:11", "North", "Umarov B."]),
    ("date;time;holder;reader\n03.02.2026;08:11;Umarov B.;North\n", "delimited", ["03.02.2026", "08:11", "Umarov B.", "North"]),
    ('date,holder,"door, floor",reader\n03.02.2026,"Umarov, Botir",N,3\n', "delimited", ["03.02.2026", "Umarov, Botir", "N", "3"]),
    ("sana\tvaqt\txodim\n03.02.2026\t08:11\tUmarov Botir\n", "delimited", ["03.02.2026", "08:11", "Umarov Botir"]),
])
def test_separated_tables(text, kind, cells):
    [t] = DocLayout(text.splitlines()).tables
    assert (t.kind, t.rows[0].cells) == (kind, cells)


@pytest.mark.parametrize("title, field", [
    ("Approved by", "approver"), ("Утвердил", "approver"), ("Tasdiqladi", "approver"), ("Posted at (UZT)", "posted_at"),
    ("Сумма, USD", "amount"), ("Payment approval limit (USD)", "limit"), ("next_of_kin", "kin"), ("Ближайший родственник", None),
    ("Близкий родственник", "kin"), ("Дата регистрации", "registered_on"), ("Weather", None), ("", None)])
def test_titles_in_three_languages(title, field):
    assert field_of(title) == field


def test_records_of_fields_and_what_is_not_one():
    text = """Order 14
  Supplier ...... Orion Lab LLC
  Amount ........ 1,250.00 USD
  Approved by ... B. Umarov

Order 15
Supplier: Sirdaryo Gips LLC
Amount: 99.00 USD
Supplier: Orion Lab LLC
Amount: 12.00 USD
"""
    found = DocLayout(text.splitlines()).records
    assert [(r.first, r.last, r.title, r.get("payee").value, r.get("amount").value) for r in found] == [
        (1, 4, "Order 14", "Orion Lab LLC", "1,250.00 USD"), (6, 8, "Order 15", "Sirdaryo Gips LLC", "99.00 USD"),
        (9, 10, "", "Orion Lab LLC", "12.00 USD")]
    for line in ("EB: Where were you?", "В: Где вы были?", "10:20: gate opened", "see https://example.org/a", "12.03.2026: paid",
                 "We met. He left."):
        assert not pairs_in(line, 1), line


# --- facts checked against the layout ---
BLOCKS = """PURCHASE REQUESTS, February 2026. Times UTC+05:00.

Request 31
Payee ........ Orion Lab LLC
Amount ....... 1,250.00 USD
Purpose ...... reagents, invoice 2026/880
Entered by ... N. Umarova, 02.02.2026 09:10
Approved by .. V. Lanskoy, 03.02.2026 11:40

Request 32
Payee ........ Sirdaryo Gips LLC
Amount ....... 7,400.00 USD
Purpose ...... plaster
Entered by ... A. Seitova, 04.02.2026 10:00
Approved by .. B. Umarov, 05.02.2026 16:05
"""


def approval(**change):
    return {"kind": "APPROVAL", "at": "2026-02-03T11:40:00+05:00", "precision_min": 0, "basis": "record", "amount": 1250.0, "currency": "USD",
            "participants": [{"id": "person:viktor_lanskoy", "role": "approver"}, {"id": "person:nilufar_umarova", "role": "requester"},
                             {"id": "org:orion_lab", "role": "payee"}],
            "quote": "Approved by .. V. Lanskoy, 03.02.2026 11:40", **change}


def test_an_approval_in_a_block_of_fields_is_admitted_with_its_roles_confirmed():
    _, ev = admit(BLOCKS, approval())
    assert ev["admissible"], ev["quarantine"]
    assert ev["field_status"]["amount"] == "SUPPORTED" and ev["field_status"]["roles"] == "PARTIAL"    # approver and requester


@pytest.mark.parametrize("change, why", [
    ({"amount": 7400.0}, "amount"),                                     # of the next block
    ({"amount": 880.0}, "amount"),                                      # a number of the purpose, not of the amount
    ({"participants": [{"id": "person:botir_umarov", "role": "approver"}]}, "approver"),          # approved the next one
    ({"participants": [{"id": "person:viktor_lanskoy", "role": "requester"}]}, "requester"),      # approved, did not enter
    ({"participants": [{"id": "org:sirdaryo_gips", "role": "payee"}]}, "payee")])
def test_values_of_another_block_are_held_back(change, why):
    _, ev = admit(BLOCKS, approval(**change))
    assert not ev["admissible"] and why in "; ".join(ev["quarantine"]), ev["quarantine"]


@pytest.mark.parametrize("amount, second, admitted", [(7400.0, "", True), (99.0, "", False), (7400.0, "Amount: 99.00 USD\n", False)])
def test_the_amount_of_a_list_of_approvals_stands_above_it(amount, second, admitted):
    """Who approved one payment, and when, is a list without amounts: every approval of it was held as having an amount
    the source does not support. Of two amounts above the list neither is taken."""
    text = f"""APPROVAL SHEET, payment request 32
Payee: Sirdaryo Gips LLC
Amount: 7,400.00 USD
{second}Times UTC+05:00

Name          Decision   When
N. Umarova    entered    04.02.2026 10:00
V. Lanskoy    approved   05.02.2026 16:05
"""
    _, ev = admit(text, approval(amount=amount, at="2026-02-05T16:05:00+05:00", quote="V. Lanskoy    approved   05.02.2026 16:05",
                                 participants=[{"id": "person:viktor_lanskoy", "role": "approver"}]))
    assert ev["admissible"] == admitted and (admitted or "amount" in "; ".join(ev["quarantine"])), ev["quarantine"]


def test_an_account_on_the_second_line_of_a_statement_row_belongs_to_it():
    text = """TIEN-SHAN BANK, STATEMENT
Client    Orion Lab LLC
Account   UZ90 0001 0000 0000 7777       Currency   USD
Date        Time   Counterparty                 Debit       Credit
-------------------------------------------------------------------
11.02.2026  10:15  Sirdaryo Gips LLC         2,000.00
                   UZ55 0002 0000 0000 1234
12.02.2026  12:00  Nordic Print LLC                        300.00
                   UZ66 0003 0000 0000 9876
"""
    pay = {"kind": "PAYMENT", "at": "2026-02-11T10:15:00+05:00", "precision_min": 0, "basis": "record", "amount": 2000.0, "currency": "USD",
           "from_account": "acct:uz90" + "0001" + "0000" * 2 + "7777", "quote": "11.02.2026  10:15  Sirdaryo Gips LLC         2,000.00",
           "participants": [{"id": "org:orion_lab", "role": "payer"}, {"id": "org:sirdaryo_gips", "role": "payee"}]}
    right, wrong = "acct:uz55" + "0002" + "0000" * 2 + "1234", "acct:uz66" + "0003" + "0000" * 2 + "9876"
    _, ev = admit(text, {**pay, "to_account": right})
    assert ev["admissible"], ev["quarantine"]
    _, ev = admit(text, {**pay, "to_account": wrong})
    assert not ev["admissible"] and "does not give the account" in "; ".join(ev["quarantine"])


CARDS = """staff_id;full_name;position;login;payment_approval_limit_usd
7;Umarov Botir;Director;b.umarov;20000
9;Seitova Aygul;Storekeeper;a.seitova;0
"""


@pytest.mark.parametrize("eid, name, limit, kept", [
    ("person:aygul_seitova", "Aygul Seitova", 0, 0.0), ("person:botir_umarov", "Botir Umarov", 20000, 20000.0),
    ("person:aygul_seitova", "Aygul Seitova", 20000, None),             # the number of another row
    ("person:botir_umarov", "Botir Umarov", 7, None)])                  # a number of the row, not of the column
def test_an_approval_limit_is_the_one_of_the_persons_own_row(eid, name, limit, kept):
    norm, _ = admit(CARDS, entities=[{"id": eid, "type": "Person", "name": name, "props": {"approval_limit_usd": limit}}])
    assert norm["entities"][0]["props"].get("approval_limit_usd") == kept


def test_a_small_limit_in_prose_must_stand_on_a_line_that_names_the_person():
    text = "Botir Umarov approves up to 20,000 USD.\nAygul Seitova: limit 0, no approval rights.\n"
    for name, eid, kept in (("Aygul Seitova", "person:aygul_seitova", 0.0), ("Botir Umarov", "person:botir_umarov", None)):
        norm, _ = admit(text, entities=[{"id": eid, "type": "Person", "name": name, "props": {"approval_limit_usd": 0}}])
        assert norm["entities"][0]["props"].get("approval_limit_usd") == kept


# --- names in other cases ---
def said(text, people, place=None, kind="MEETING"):
    return admit(text, {"kind": kind, "at": "2026-02-03T15:00:00+05:00", "precision_min": 0, "basis": "record", "location": place,
                        "participants": [{"id": p, "role": "attendee"} for p in people], "quote": text.splitlines()[0]})[1]


@pytest.mark.parametrize("text, people", [
    ("03.02.2026 в 15:00 я говорил с Умаровым.", ["person:botir_umarov"]),
    ("03.02.2026 в 15:00 я говорил с Умаровой.", ["person:nilufar_umarova"]),
    ("03.02.2026 в 15:00 встреча с Айгуль Сеитовой.", ["person:aygul_seitova"]),       # a given name that does not change
    ("03.02.2026 в 15:00 звонил Виктору Ланскому.", ["person:viktor_lanskoy"]),
    ("03.02.2026 kuni soat 15:00 da men Umarovga aytdim, bu uchun va u bilan ham uchrashdik.", ["person:botir_umarov"])])
def test_a_person_in_another_case_is_named(text, people):
    ev = said(text, people)
    assert ev["admissible"], ev["quarantine"]


@pytest.mark.parametrize("text, people", [
    ("03.02.2026 в 15:00 я говорил с Умаровой.", ["person:botir_umarov"]),             # his wife, not him
    ("03.02.2026 в 15:00 я говорил с Умаровым.", ["person:nilufar_umarova"]),
    ("03.02.2026 в 15:00 видел Умарову у ворот.", ["person:botir_umarov"]),            # 'to him' or 'her': nobody
    ("03.02.2026 at 15:00 a call with Umarovich.", ["person:botir_umarov"])])
def test_the_other_spouse_is_not(text, people):
    ev = said(text, people)
    assert not ev["admissible"] and "not named in the document" in "; ".join(ev["quarantine"])


def test_a_place_in_another_case():
    assert said("03.02.2026 в 15:00 Умаров был на складе.", ["person:botir_umarov"], "loc:depot")["location"] == "loc:depot"
    assert said("03.02.2026 в 15:00 Умаров был в Центре государственных услуг.", ["person:botir_umarov"], "loc:centre")["location"] == "loc:centre"
    # one word of a longer name fits many places
    assert said("03.02.2026 в 15:00 Умаров был в центре города.", ["person:botir_umarov"], "loc:centre")["location"] is None


@pytest.mark.parametrize("word, base, same", [
    ("складом", "склад", True), ("складской", "склад", False), ("рынка", "рынок", True), ("марии", "мария", True), ("игорем", "игорь", True),
    ("петровский", "петров", False), ("омбордан", "омбор", True), ("park", "park", False)])
def test_endings(word, base, same):
    assert is_form_of(word, base) is same


def test_uzbek_endings_are_not_read_in_an_english_text():
    assert not DocWords("We met at the depot with Ombor staff and went to omborda street").has_phrase("ombor bor")
    assert not is_form_of("omborda", "ombor") and is_form_of("omborda", "ombor", uzbek=True)


# --- a property that describes does not name ---
def test_a_kind_or_a_label_does_not_name_a_device_or_a_file():
    reg = registry()
    reg.add({"id": "device:pc-19", "name": "PC-19", "props": {"kind": "workstation", "serial": "CZX-771"}})
    reg.add({"id": "file:offer.docx", "name": "offer.docx", "props": {"classification": "CONFIDENTIAL", "path": "D:\\Sales\\offer.docx"}})
    line = "03.02.2026 15:00 B. Umarov opened a confidential file of the sales department on a workstation"
    ev = {"kind": "FILE_ACCESS", "at": "2026-02-03T15:00:00+05:00", "precision_min": 0, "basis": "record", "devices": ["device:pc-19"],
          "file": "file:offer.docx", "participants": [{"id": "person:botir_umarov", "role": "credential"}], "quote": line}
    _, got = admit(line, ev, reg=reg)
    assert {"device device:pc-19 is not named in the document", "file file:offer.docx is not named in the document"} <= set(got["quarantine"])
    line = "03.02.2026 15:00 B. Umarov opened D:/Sales/offer.docx on the machine with serial CZX-771"
    _, got = admit(line, {**ev, "quote": line}, reg=reg)
    assert got["admissible"], got["quarantine"]
