# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Repairs of form (D37) and the checks that keep them honest (D38). The texts here are not from the demo
case: other names, layouts and languages, so the rules are tested on something they were not written on."""
import pytest

from alibi.extract import Registry, ground_quote, normalise
from alibi.kind_checks import kind_objection, orient, relation_objection
from alibi.repair import TokenText, header_match, layout_match

STATEMENT = """ORION BANK - STATEMENT OF ACCOUNT
Account holder : LINDEN FOODS LTD
Account        : GB11 ORIO 0000 7788 9900 12   Currency: GBP
Times: UTC+00:00

Date        Time   Debit       Credit      Counterparty              Counterparty account          Details
04.05.2026  09:10   7,250.00               MAPLE HAULAGE LTD         GB52 ORIO 0000 1122 3344 55   invoice 88
04.05.2026  09:40   1,180.00               HARBOUR PRINT LTD         GB73 ORIO 0000 5566 7788 99   leaflets
06.05.2026  14:05              30,400.00   NORTHGATE STORES LTD      GB94 ORIO 0000 9988 7766 55   order 1204
"""
LINDEN, MAPLE, HARBOUR, NORTH = ("acct:gb11orio00007788990012", "acct:gb52orio00001122334455", "acct:gb73orio00005566778899",
                                 "acct:gb94orio00009988776655")


def registry():
    r = Registry()
    for eid, name, aliases in (("org:linden", "Linden Foods Ltd", []), ("org:maple", "Maple Haulage Ltd", []),
                               ("org:harbour", "Harbour Print Ltd", []), ("org:northgate", "Northgate Stores Ltd", []),
                               ("person:ines_moreau", "Ines Moreau", ["i.moreau"]), ("person:tom_reed", "Tom Reed", ["t.reed"])):
        r.add({"id": eid, "type": "Person" if eid.startswith("person") else "Organization", "name": name, "aliases": aliases})
    return r


def one(ev, text, reg=None):
    return normalise({"events": [ev]}, "d", text, reg or registry())["events"][0]


def pay(**kw):
    return {"kind": "PAYMENT", "at": "2026-05-04T09:10:00+00:00", "precision_min": 0, "basis": "record", "amount": 7250.0,
            "currency": "GBP", "from_account": LINDEN, "to_account": MAPLE,
            "participants": [{"id": "org:linden", "role": "payer"}, {"id": "org:maple", "role": "payee"}],
            "quote": "04.05.2026  09:10   7,250.00", **kw}


def why(ev):
    return "; ".join(ev["quarantine"])


# --- the quote ---
def test_a_missing_quote_is_found_only_when_one_line_supports_every_value():
    ev = one(pay(quote=None), STATEMENT)
    assert ev["admissible"] and ev["line"] == 7 and ev["quote"].startswith("04.05.2026  09:10") and "gave no quote" in ev["review"]
    for change in ({"amount": 7251.0}, {"currency": "USD"}, {"at": "2026-05-05T09:10:00+00:00"}, {"at": "2026-05-04T11:10:00+00:00"},
                   {"amount": None}):
        assert not one(pay(quote="", **change), STATEMENT)["admissible"], change
    twice = STATEMENT + "04.05.2026  09:10   7,250.00               MAPLE HAULAGE LTD         GB52 ORIO 0000 1122 3344 55   invoice 89\n"
    assert not one(pay(quote=None), twice)["admissible"]            # two lines fit: code does not choose


def test_a_quote_that_is_not_in_the_document_is_never_repaired():
    ev = one(pay(quote="Linden Foods paid Maple Haulage GBP 7,250.00 for services"), STATEMENT)
    assert not ev["admissible"] and "quote not found" in why(ev)


def test_layout_differences_do_not_lose_a_quote_but_every_word_and_number_must_be_there():
    lines = ["Guest: MOREAU I.", "Arrival      : 02.05.2026  18:20", "Departure    : 05.05.2026  09:00",
             "!! Remark: the transfer of 30,400.00", "!! could not be credited -- account closed."]
    text = TokenText(lines)
    assert layout_match("Arrival: 02.05.2026 18:20\nDeparture: 05.05.2026 09:00", text) == 2
    assert layout_match("the transfer of 30,400.00 could not be credited", text) == 4
    assert ground_quote("remark the transfer of 30,400.00 could not be credited", lines) == (4, True)
    for changed in ("Arrival: 03.05.2026 18:20\nDeparture: 05.05.2026 09:00", "the transfer of 30,400.00 could be credited",
                    "Departure: 05.05.2026 09:00 Arrival: 02.05.2026 18:20"):
        assert layout_match(changed, text) is None, changed
    assert layout_match("18:20", text) is None                      # too short to identify a place


def test_a_column_title_before_the_cell_is_understood():
    lines = ["order | created          | supplier      | cleared by | cleared at", "------+------------------+---------------+------------+-----------------",
             "O-1   | 04.05.2026 08:00 | MAPLE HAULAGE | i.moreau   | 04.05.2026 08:30", "O-2   | 04.05.2026 08:10 | HARBOUR PRINT | t.reed     | 04.05.2026 08:41"]
    text = TokenText(lines)
    assert header_match("cleared by i.moreau | 04.05.2026 08:30", text) == 3
    assert header_match("cleared by t.reed | 04.05.2026 08:30", text) is None          # cells of two rows
    assert header_match("supplier i.moreau | 04.05.2026 08:30", text) is None          # another column


# --- who and which account ---
def test_what_the_statement_states_is_filled_in_and_noted():
    ev = one(pay(participants=[], from_account=None), STATEMENT)
    assert ev["admissible"] and ev["from_account"] == LINDEN
    assert {(p["role"], p["id"]) for p in ev["participants"]} == {("payer", "org:linden"), ("payee", "org:maple")}
    assert "read by code, not by the model" in ev["review"]
    credit = one(pay(at="2026-05-06T14:05:00+00:00", amount=30400, from_account=NORTH, to_account=LINDEN, participants=[],
                     quote="06.05.2026  14:05              30,400.00"), STATEMENT)
    assert {(p["role"], p["id"]) for p in credit["participants"]} == {("payer", "org:northgate"), ("payee", "org:linden")}


def test_a_party_or_account_of_the_next_row_is_held_back():
    """Both stand two lines away or less and in the document, which used to be enough."""
    other = one(pay(participants=[{"id": "org:linden", "role": "payer"}, {"id": "org:harbour", "role": "payee"}]), STATEMENT)
    assert not other["admissible"] and "not named on the quoted row" in why(other)
    account = one(pay(to_account=HARBOUR), STATEMENT)
    assert not account["admissible"] and "does not give the account" in why(account)


def test_the_parties_of_a_swift_message_cannot_be_exchanged():
    text = ("Copy of a message\n:20:LF-778\n:32A:260504GBP7250,00\n:50K:/GB11ORIO00007788990012\nLINDEN FOODS LTD\n"
            ":59:/GB52ORIO00001122334455\nMAPLE HAULAGE LTD\n")
    ev = pay(at="2026-05-04", quote=":32A:260504GBP7250,00", precision_min=1440)
    assert one(ev, text)["admissible"]
    ev["participants"] = [{"id": "org:maple", "role": "payer"}, {"id": "org:linden", "role": "payee"}]
    out = one(ev, text)
    assert not out["admissible"] and "field :59:" in why(out) and "field :50:" in why(out)


def test_a_login_record_shows_an_account_in_use_not_its_owner():
    text = "2026-05-04 09:10:00 UTC logon success account=t.reed host=PC-4\n"
    ev = {"kind": "LOGIN", "at": "2026-05-04T09:10:00+00:00", "basis": "record", "quote": text.strip(),
          "participants": [{"id": "person:tom_reed", "role": "actor"}]}
    assert one(ev, text)["participants"] == [{"id": "person:tom_reed", "role": "credential"}]
    said = one({**ev, "basis": "testimony", "claimant": "person:tom_reed"}, text)
    assert said["participants"][0]["role"] == "actor"               # a person who says 'I logged in' means it


# --- kinds and ties ---
@pytest.mark.parametrize("quote,kind,held", [
    ("Ms Moreau did not approve the order", "APPROVAL", True), ("Ms Moreau approved the order", "APPROVAL", False),
    ("Order was never signed by Mr Reed", "SIGNATURE", True), ("Signed by Mr Reed, not by Ms Moreau", "SIGNATURE", False),
    ("Морo не согласовала заказ", "APPROVAL", True), ("Заказ согласован 04.05.2026", "APPROVAL", False),
    ("Mr Reed brought the invoice", "SIGNATURE", True), ("Mr Reed brought the invoice", "MEETING", False)])
def test_the_quoted_text_must_speak_of_the_event_and_not_deny_it(quote, kind, held):
    assert bool(kind_objection({"kind": kind, "line": 1, "quote": quote}, [quote])) == held


@pytest.mark.parametrize("quote,kind,held", [
    ("I have no personal connection to her", "RELATED_TO", True), ("Reed Anna;sister", "RELATED_TO", False),
    ("Т. Рид не является родственником", "RELATED_TO", True), ("Tom Reed, Head of Sales", "OWNS", True),
    ("Tom Reed ........ 60 %", "OWNS", False), ("Tom Reed, sole shareholder", "OWNS", False),
    ("Tom Reed was never a director of Maple", "DIRECTOR_OF", True), ("Директор: Рид Т.", "DIRECTOR_OF", False)])
def test_a_tie_must_be_stated_and_not_denied(quote, kind, held):
    assert bool(relation_objection(kind, quote, [quote], 1)) == held


def test_a_relation_written_backwards_is_turned_only_when_the_schema_leaves_no_doubt():
    assert orient("DIRECTOR_OF", "org:maple", "person:tom_reed") == ("person:tom_reed", "org:maple", None)
    assert orient("OWNS", "org:maple", "org:linden") == ("org:maple", "org:linden", None)      # both ways are possible: as given
    assert "not Person to Device" in orient("OWNS", "person:tom_reed", "device:pc-4")[2]


def test_a_person_only_referred_to_is_matched_to_the_known_one():
    text = "Director ... MOREAU INES CLAUDINE, appointed 04.05.2026\nSecretary ... MOREAU INGRID\n"
    reg = registry()
    raw = {"relations": [{"type": "DIRECTOR_OF", "from": "org:maple", "to": "person:moreau_ines_claudine",
                          "quote": "Director ... MOREAU INES CLAUDINE"},
                         {"type": "DIRECTOR_OF", "from": "person:moreau_ingrid", "to": "org:maple", "quote": "Secretary ... MOREAU INGRID"}]}
    norm = normalise(raw, "d", "MAPLE HAULAGE LTD\n" + text, reg)
    assert [r["from"] for r in norm["relations"]] == ["person:ines_moreau", "person:moreau_ingrid"]
    assert reg.entities["person:moreau_ingrid"]["name"] == "Moreau Ingrid"
    assert all(r["admissible"] for r in norm["relations"])


def test_two_people_with_one_name_are_not_merged_by_a_patronymic():
    reg = registry()
    reg.add({"id": "person:ines_b", "type": "Person", "name": "Ines Moreau Bernard"})
    assert reg.resolve({"id": "person:x", "type": "Person", "name": "Moreau Ines"}) is None       # two candidates
    assert reg.resolve({"id": "person:y", "type": "Person", "name": "I. Moreau Lefevre"}) is None  # an initial is not a name


def test_an_exact_reader_is_not_repaired():
    raw = {"events": [pay(quote=None)]}
    assert not normalise(raw, "d", STATEMENT, registry(), exact=True)["events"][0]["admissible"]
    assert normalise({"events": [], "held": [{"kind": "PAYMENT", "line": 1, "quote": "x", "reason": "y"}]}, "d", "x", registry())["held"] == []


def test_relations_are_scored():
    from alibi.evaluate import _relations
    def rel(t, a, b, ok=True):
        return {"type": t, "from": a, "to": b, "admissible": ok}
    ref = {"d": {"relations": [rel("OWNS", "p", "o"), rel("RELATED_TO", "p", "q"), rel("HOLDS", "o", "a")]}}
    pred = {"d": {"relations": [rel("OWNS", "p", "o"), rel("RELATED_TO", "q", "p"), rel("OWNS", "q", "o"), rel("HOLDS", "o", "a", False)]}}
    r = _relations(["d"], ref, pred)
    assert (r["admitted_correct"], r["admitted_wrong"], r["not_admitted"], r["held_correct"], r["held_wrong"]) == (2, 1, 1, 1, 0)
