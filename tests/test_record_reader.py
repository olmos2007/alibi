# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Records read by code (D45). Until round 3 a local model wrote out every record of every document; on a case it had
not seen it invented payments and lost approvals. The papers here are from no case of the repository."""
import json

import pytest

from alibi.record_reader import read_records
from tests.invented_cases import DAIRY, DAIRY_FACTS, SCHOOL, SCHOOL_FACTS, facts

PLACES = [{"id": "loc:depot", "name": "Depot, 3 Canal Road", "city": "Jizzakh", "aliases": []}]


def read(text, doc_id="paper", case=None):
    case = case or {"timezones": {}, "locations": PLACES}
    return read_records(doc_id, text, zone="+05:00", places=case["timezones"], locations=case["locations"]).raw()


@pytest.mark.parametrize("case, expected", [(SCHOOL, SCHOOL_FACTS), (DAIRY, DAIRY_FACTS)], ids=["school", "dairy"])
def test_every_paper_of_two_invented_cases(case, expected):
    got = {name: facts(read(text, name, case)) for name, text in case["docs"].items()}
    assert got == expected


def test_a_reader_whose_direction_nobody_explains_proves_nothing():
    raw = read("""Depot, 3 Canal Road, 4 March 2026
time    holder        reader
08:01   N. Yakubov    R-7
17:20   N. Yakubov    R-7
""")
    assert raw["events"] == [] and {h["reason"] for h in raw["held"]} == {"the log does not say whether this is an entry or an exit"}


def test_a_door_log_without_a_date_is_held():
    raw = read("""Depot, 3 Canal Road
time    holder        direction
08:01   N. Yakubov    in
""")
    assert raw["events"] == [] and raw["held"][0]["reason"] == "the document gives no single date for this row"


def test_the_day_a_log_was_printed_is_not_the_day_it_records():
    raw = read("""Depot, 3 Canal Road            printed 09.03.2026
Log of 4 March 2026
time    holder        direction
08:01   N. Yakubov    in
""")
    assert [e["at"] for e in raw["events"]] == ["2026-03-04T08:01:00+05:00"]


STATEMENT = """STATEMENT OF ACCOUNT
Account holder: Chilonzor Parts LLC     Account: 2020 8000 7111 2345 6001     Currency: USD

Date        Counterparty and account                         Debit      Credit
{row}
"""


@pytest.mark.parametrize("row, reason", [
    ("05.03.2026  Umid Motors LLC, 2020 8000 7111 9999 1001          500.00               REVERSED", "not an ordinary transfer: the row says 'REVERSED'"),
    ("05.03.2026  Umid Motors LLC                                    500.00", "the row prints no account of the other side"),
])
def test_rows_that_are_not_a_plain_transfer_are_held(row, reason):
    raw = read(STATEMENT.format(row=row))
    assert raw["events"] == [] and [h["reason"] for h in raw["held"]] == [reason]


def test_money_goes_the_way_the_column_says():
    raw = read(STATEMENT.format(row="05.03.2026  Umid Motors LLC, 2020 8000 7111 9999 1001          500.00\n"
                                    "06.03.2026  Umid Motors LLC, 2020 8000 7111 9999 1001                     740.00"))
    own, other = "acct:20208000711123456001", "acct:20208000711199991001"
    assert [(e["from_account"], e["to_account"], e["amount"], e["currency"]) for e in raw["events"]] == [(own, other, 500.0, "USD"), (other, own, 740.0, "USD")]


def test_a_remote_logon_places_nobody():
    raw = read("""Security log, host WS-DEPOT-03
2026-03-04 21:10:05  Logon  user=n.yakubov type=RemoteInteractive
2026-03-04 21:40:12  Logoff  user=n.yakubov
""")
    assert [e["kind"] for e in raw["events"]] == ["LOGOFF"] and "remote logon" in raw["held"][0]["reason"]


def test_a_payment_order_is_a_payment_only_when_the_bank_has_executed_it():
    order = """PAYMENT ORDER 15
Date: 05.03.2026
Payer: Chilonzor Parts LLC
Payer account: 2020 8000 7111 2345 6001
Payee: Umid Motors LLC
Payee account: 2020 8000 7111 9999 1001
Amount: USD 500.00
"""
    assert read(order)["events"] == []
    assert [(e["kind"], e["amount"]) for e in read(order + "Status: executed 05.03.2026\n")["events"]] == [("PAYMENT", 500.0)]
    assert read(order + "Status: not executed, insufficient funds\n")["events"] == []


def test_words_in_brackets_after_a_name_are_a_login_only_if_they_look_like_it():
    raw = read("""Staff list
Name                          Position      Login        Next of kin
Yakubov Nodir (warehouse)     Driver        n.yakubov    Yakubova Sevara (wife)
Saidova Lola (lsaidova)       Clerk         -            -
""")
    assert {e["name"]: e["props"].get("login") for e in raw["entities"]} == {"Yakubov Nodir": "n.yakubov", "Yakubova Sevara": None, "Saidova Lola": "lsaidova"}


def test_as_of_is_not_a_company():
    raw = read("""Employee list of Sports School No. 9 as of 1 September 2026
Name                  Position
Yakubov Nodir         Driver
Saidova Lola          Clerk
""")
    assert [e["name"] for e in raw["entities"] if e["type"] == "Organization"] == ["Sports School No. 9"]


@pytest.mark.parametrize("opening, parties", [
    ('This Agreement is made between Umid and Sons LLC (the "Buyer"), represented by N. Yakubov, Director, and Chilonzor Parts LLC (hereinafter "Supplier").',
     [("Umid and Sons LLC", "Buyer"), ("Chilonzor Parts LLC", "Supplier")]),
    ("Акционерное общество «Умид», в лице директора Якубова Н. Р., действующего на основании Устава, именуемое в дальнейшем «Покупатель», с одной стороны, и "
     "ООО «Чиланзар Партс», далее «Поставщик», с другой стороны", [("АО «Умид»", "Покупатель"), ("ООО «Чиланзар Партс»", "Поставщик")]),
    ("\"UMID\" mas'uliyati cheklangan jamiyati, keyingi o'rinlarda \"Xaridor\", va \"CHILONZOR PARTS\" MChJ, keyingi o'rinlarda \"Sotuvchi\"",
     [('"UMID" MChJ', "Xaridor"), ('"CHILONZOR PARTS" MChJ', "Sotuvchi")]),
])
def test_the_parties_of_a_contract_in_three_languages(opening, parties):
    from alibi.record_reader import contract_parties
    assert contract_parties(opening) == parties


def test_who_declared_nothing_and_who_declared_a_share():
    raw = read("""Declarations of interest 2026
Date         Employee          Company                 Tie
12.01.2026   Yakubov Nodir     none                    -
14.01.2026   Saidova Lola      Umid Motors LLC         founder, 25 %
15.01.2026   Rahimov Timur     Chilonzor Parts LLC     brother is the director
""")
    assert [r for r in facts(raw) if r.startswith(("OWNS", "DIRECTOR"))] == ["OWNS Saidova Lola -> Umid Motors LLC (share_pct 25)"]


def test_a_report_in_prose_gives_no_records():
    raw = read("""Report on the inspection of 4 March 2026

We looked at 14 boxes. The guard said that N. Yakubov came at 08:01 and left at 17:20. About 500 dollars are missing.
The director of Umid Motors LLC did not answer our letter of 2 March 2026.
""")
    assert raw["events"] == [] and raw["relations"] == []


# --- a day's first entry and last exit are not a stay ---
REPORT = """City Museum, 12 Navoi Street
Attendance report, 14 September 2026

Employee            First in   Last out   Hours
Umarov Botir        08:58      18:20      8:40
Karimova Lola       09:14      17:31      7:47
"""
LUNCH = """Registan Plaza Hotel, restaurant, visitors' book
Date         Guest name            Arrived
14.09.2026   Umarov Botir          13:05
"""


def _case(tmp_path, **papers):
    from alibi import graph
    from alibi.pipeline import build
    from alibi.rules import run_rules
    folder = tmp_path / "papers"
    folder.mkdir()
    for name, text in papers.items():
        (folder / f"{name}.txt").write_text(text, encoding="utf-8")
    (folder / "case_settings.json").write_text(json.dumps({"name": "x", "timezone": "+05:00", "locations": [
        {"id": "loc:museum", "name": "City Museum", "city": "Samarkand", "lat": 39.65, "lon": 66.97, "access_controlled": True, "aliases": []},
        {"id": "loc:plaza", "name": "Registan Plaza Hotel", "city": "Samarkand", "lat": 39.66, "lon": 66.95, "access_controlled": False, "aliases": []}]}), encoding="utf-8")
    build(folder, tmp_path / "c.rl", source="code", log=lambda *_: None)
    db = graph.connect(tmp_path / "c.rl")
    return db, run_rules(db)


@pytest.mark.parametrize("report, sure", [(REPORT, False), (REPORT.replace("First in   Last out", "In         Out     ") + "Umarov Botir        19:00      19:20      0:20\n", True)],
                         ids=["first in and last out", "every stay on its own row"])
def test_a_first_entry_and_a_last_exit_do_not_prove_presence_all_day(tmp_path, report, sure):
    from alibi import graph
    db, found = _case(tmp_path, attendance=report, lunch=LUNCH)
    try:
        stays = graph.q(db, "MATCH (s:Event {kind: 'ON_SITE'})-[:INVOLVES]->(p {name: 'Umarov Botir'}) RETURN s.physical AS physical, s.interval_scope AS scope ORDER BY s.at")
    finally:
        db.close()
    assert stays[0] == ({"physical": True, "scope": "site"} if sure else {"physical": False, "scope": None})
    assert [f["rule"] for f in found] == (["R2"] if sure else []), found
