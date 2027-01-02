# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Nothing is lost in silence (D50): a line that may hold a fact and gave none, or not all of it, is listed for a person;
an account of which no document says whose it is is named; and the forms that showed the silence are read."""
import pytest

from alibi import graph
from alibi.by_hand import enter, todo
from alibi.case_reader import read_case
from alibi.inflect import from_genitive
from alibi.pipeline import build, ingest_new
from alibi.reading import Reading
from alibi.record_reader import read_records
from alibi.settings import parse_settings
from alibi.unread import accounts_on, unread_lines

SETTINGS = parse_settings({"name": "Ferry company", "timezone": "+05:00", "locations": [{"id": "loc:pier", "name": "Pier office, 2 Lake Street", "city": "Qarshi", "aliases": ["Pier office", "причал"]}]}, "a test")
quiet = lambda *a: None  # noqa: E731


def reading(text, name="paper") -> Reading:
    return read_records(name, text, zone=SETTINGS.timezone, places=SETTINGS.timezones, locations=[dict(x) for x in SETTINGS.locations])


def listed(text, name="paper") -> list[str]:
    return [text.splitlines()[n - 1].strip() for n in unread_lines(reading(text, name))]


def ties(text, kind) -> set:
    f = reading(text)
    return {(f.entities[a]["name"], f.entities[b]["name"]) for t, a, b in f.relations if t == kind}


@pytest.mark.parametrize("line", [
    "It rained on 14.05.2026 and the ferry stood still", "The engine was off at 03:15", "Repair of the second engine 18,400.00", "they agreed on 300 000 UZS for the paint",
    "All the rest, 35 %, is hers", "A/C 2020 8000 7001 2345 6789", "счёт 4081 7810 0999 1000", "Pump, serial no. KX-77120", "Login of Gulnora Ismatova: g.ismatova@ferry.example",
    "Gulnora Ismatova is the sister of Oybek Hamidov", "Утверждаю: Исматова Гулнора Бахтиёровна", "Ismatova G. B. bilan Hamidov O. qarindosh", "Owner of Lake Trade LLC: the same family"])
def test_a_line_that_may_hold_a_fact_is_listed_whatever_the_paper_is(line):
    assert listed(f"Ferry company, various papers\n\nThe paint is dry now and the boat is back in the water.\n{line}\nThe crew is well.\n") == [line]


@pytest.mark.parametrize("line", [
    "The paint is dry", "Call +998 90 123 45 67 in the morning", "Form 12 of the ferry company, sheet 3", "Total 18,400.00", "Итого: 1 200 000 сум", "Gulnora Ismatova brought the keys", "Telephone directory of the ferry company"])
def test_a_line_without_a_sign_of_a_fact_is_not_listed(line):
    """The list is for a person to read: totals, telephones and lines that only mention somebody would bury the rest."""
    text = f"Ferry company, various papers\n\nOn 14.05.2026 it rained.\n{line}\nThe crew is well.\n"
    assert listed(text) == ["On 14.05.2026 it rained."]


def test_a_paper_that_gave_nothing_is_listed_by_its_first_line():
    assert listed("\nMemo on the colour of the boat\nWhite is better than blue.\n") == ["Memo on the colour of the boat"]


def test_the_head_and_the_foot_of_a_printout_are_not_listed():
    text = "User log\nPrinted 15.05.2026 10:00\nTime zone UTC+5\nDate        Time   User         Computer  Event\n14.05.2026  08:10  g.ismatova   PC-7      Logon\n14.05.2026  17:02  g.ismatova   PC-7      Logoff\nReport generated 15.05.2026 10:01\n"
    f = reading(text)
    assert len(f.events) == 2 and unread_lines(f) == []


def test_an_account_is_told_from_a_telephone_a_day_and_a_ticket():
    assert accounts_on("IBAN GB82 WEST 1234 5698 7654 32") == ["gb82west12345698765432"]
    assert accounts_on("20208000700123456789 UZS") == ["20208000700123456789"]
    assert accounts_on("счёт 4081 7810 0999") == ["408178100999"]
    assert accounts_on("+998 90 123 45 67 89 01 23 45") == accounts_on("ticket 408178100999") == accounts_on("14.05.2026 15.05.2026") == []


def test_what_a_template_left_of_a_row_is_listed():
    """The reader takes the payment; who entered it stands in the same line and is not used."""
    text = ("PAYMENT ORDERS\nDate         Payer              Payee             Amount, USD   Entered by\n"
            "14.05.2026   Ferry Lines LLC    Lake Trade LLC    9,300.00      Gulnora Ismatova\n15.05.2026   Ferry Lines LLC    Lake Trade LLC    9,100.00      -\n")
    f = reading(text)
    assert f.read >= {3, 4}
    assert unread_lines(f) == ([3] if not any("Ismatova" in e["name"] for e in f.entities.values()) else [])


def test_a_staff_list_that_does_not_say_whose_staff_it_is_says_so_once():
    f = reading("STAFF LIST, 1 May 2026\nName                 Position        Since\nGulnora Ismatova     Cashier         01.02.2020\nOybek Hamidov        Captain         15.06.2018\n")
    assert [(h["kind"], h["reason"]) for h in f.held] == [("EMPLOYED_BY", "the list does not say whose staff this is")] and not f.relations


def test_a_gate_journal_in_plain_words_is_a_door_log():
    f = reading("Pier office, 2 Lake Street. Gate journal\n\n03.03.2026 21:55  Oybek Hamidov  IN\n04.03.2026 01:10  Oybek Hamidov  OUT\n")
    assert [(e["kind"], e["at"], e["location"]) for e in f.events] == [("BADGE_IN", "2026-03-03T21:55:00+05:00", "loc:pier"), ("BADGE_OUT", "2026-03-04T01:10:00+05:00", "loc:pier")] and unread_lines(f) == []


@pytest.mark.parametrize("title, column", [("Visitors' book, Pier office", "To see"), ("Журнал посетителей, причал", "К кому"), ("Tashrif buyuruvchilar daftari, Pier office", "Kimga")])
def test_whom_a_visitor_came_to_see_is_kept_as_mentioned_not_as_present(title, column):
    heads = {"To see": ("Date", "Visitor", "In", "Out"), "К кому": ("Дата", "Посетитель", "Приход", "Уход"), "Kimga": ("Sana", "Mehmon", "Kirish", "Chiqish")}[column]
    f = reading(f"{title}\n{heads[0]:<13}{heads[1]:<22}{column:<18}{heads[2]:<9}{heads[3]}\n14.05.2026   Oybek Hamidov         G. Ismatova       10:05    10:40\n")
    assert [[(f.entities[p["id"]]["name"], p["role"]) for p in e["participants"]] for e in f.events] == [[("Oybek Hamidov", "actor"), ("G. Ismatova", "mentioned")]] * 2
    assert unread_lines(f) == []


@pytest.mark.parametrize("text, who, company", [
    ("SUPPLY CONTRACT 7\nLake Trade LLC (the Seller), represented by its director Gulnora Ismatova, and the Ferry company agree.\n", "Gulnora Ismatova", "Lake Trade LLC"),
    ("AGREEMENT\nThis Agreement is made between Lake Trade LLC, acting through Mr. Oybek Hamidov, its Managing Director, and another company.\n", "Oybek Hamidov", "Lake Trade LLC"),
    ("ДОГОВОР № 7\nООО «Озеро», именуемое «Продавец», в лице\nгенерального директора Исматовой Гулноры Бахтиёровны, действующей на основании Устава.\n", "Исматова Гулнора Бахтиёровна", "ООО «Озеро»"),
    ("АКТ\nИсполнитель: ООО «Озеро», в лице Хамидова О. Р., директора, с одной стороны.\n", "Хамидов О. Р.", "ООО «Озеро»"),
    ("SHARTNOMA\n\"Ko'l Savdo\" MChJ nomidan direktor O. Hamidov ushbu shartnomani tuzdi.\n", "O. Hamidov", "\"Ko'l Savdo\" MChJ")])
def test_a_contract_says_who_directs_a_company(text, who, company):
    assert ties(text, "DIRECTOR_OF") == {(who, company)}


@pytest.mark.parametrize("text, who", [
    ("CONTRACT\nLake Trade LLC, represented by Operations Director Oybek Hamidov, agrees.\n", "Oybek Hamidov"), ("CONTRACT\nLake Trade LLC, represented by director of sales Oybek Hamidov, agrees.\n", "Oybek Hamidov"),
    ("CONTRACT\nThe Lake Cooperative LLC (the Buyer), represented by its chairman Oybek Hamidov, agrees.\n", "Oybek Hamidov"),
    ("ДОГОВОР\nООО «Озеро», в лице заместителя директора Хамидова О. Р., согласно.\n", "Хамидов О. Р."), ("ДОГОВОР\nООО «Озеро», в лице главного бухгалтера Исматовой Г. Б., согласно.\n", "Исматова Г. Б."),
    ("ДОГОВОР\nООО «Озеро», в лице директора филиала Хамидова О. Р., согласно.\n", "Хамидов О. Р."), ("SHARTNOMA\n\"Ko'l Savdo\" MChJ nomidan rais o'rinbosari O. Hamidov ushbu shartnomani tuzdi.\n", "O. Hamidov")])
def test_a_deputy_and_a_director_of_sales_work_for_the_company_and_do_not_direct_it(text, who):
    assert ties(text, "DIRECTOR_OF") == set() and {a for a, _ in ties(text, "EMPLOYED_BY")} == {who}


@pytest.mark.parametrize("text", ["ДОГОВОР\nООО «Озеро», в лице Хамидова О. Р., директора филиала, согласно.\n", "ДОГОВОР\nООО «Озеро», в лице директора Цоя В. П., согласно.\n", "CONTRACT\nLake Trade LLC, represented by its lawyer, the director Oybek Hamidov being ill, agrees.\n"])
def test_who_acts_for_a_company_is_listed_if_the_reader_is_not_sure(text):
    """'Цоя В. П.' is Цой in the genitive, or Цоя: a wrong name would become a person of the case."""
    assert ties(text, "DIRECTOR_OF") == ties(text, "EMPLOYED_BY") == set() and len(listed(text)) >= 1


def test_a_russian_name_in_the_genitive_gets_its_dictionary_form():
    for genitive, name in {"Абдуллаева Ж. К.": "Абдуллаев Ж. К.", "Токтогуловой А. Б.": "Токтогулова А. Б.", "Лапина Игоря Олеговича": "Лапин Игорь Олегович", "Ковальской Марии Ильиничны": "Ковальская Мария Ильинична",
                           "Павлова Павла Павловича": "Павлов Павел Павлович", "Ильиной Натальи Юрьевны": "Ильина Наталья Юрьевна", "Кима Александра Сергеевича": "Ким Александр Сергеевич",
                           "Цоя В. П.": "Цоя В. П.", "Meerim Osmonova": "Meerim Osmonova"}.items():       # no ending that shows the sex: left as written
        assert from_genitive(genitive) == name


STATEMENT = "ACCOUNT STATEMENT\nAccount 2020 8000 7001 2345 6789, USD\nDate         Details              Debit        Credit       Counterparty account\n14.05.2026   Paint                9,300.00                  2020 8000 1002 2221 1101\n"


def test_an_account_of_nobody_is_named_once_for_the_case(tmp_path):
    """Money that came back to its owner is found through the holder of the account, so a missing holder is worth a line."""
    got = read_case([("bank_may", STATEMENT), ("bank_june", STATEMENT.replace("14.05.2026", "14.06.2026")), ("note", "Requisites\nLake Trade LLC\nAccount: 2020 8000 1002 2221 1101\n")], SETTINGS)
    said = [(d, h["line"], h["reason"]) for d, r in got.documents.items() for h in r.held if h["kind"] == "HOLDS"]
    assert said == [("bank_may", 2, "no document of the case says whose account 2020 8000 7001 2345 6789 is")]


def test_a_later_paper_that_names_the_holder_takes_the_note_away(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "bank_may.txt").write_text(STATEMENT, encoding="utf-8")
    build(docs, tmp_path / "case.rl", source="code", log=quiet)

    def open_items():
        db = graph.connect(tmp_path / "case.rl", read_only=True)
        try:
            return [(t["document"], t["line"], t["why"]) for t in todo(db) if "whose account" in t["why"]]
        finally:
            db.close()
    assert sorted(line for _, line, _ in open_items()) == [2, 4]
    (docs / "requisites.txt").write_text("Requisites of the company\nFerry Lines LLC\nAccount: 2020 8000 7001 2345 6789\n", encoding="utf-8")
    ingest_new(tmp_path / "case.rl", [docs / "requisites.txt"], source="code", log=quiet)
    assert [why[-27:] for *_, why in open_items()] == ["2020 8000 1002 2221 1101 is"]
    (docs / "requisites.txt").write_text("Requisites of the company\nTo be written.\n", encoding="utf-8")            # the next version does not say it any more
    ingest_new(tmp_path / "case.rl", [docs / "requisites.txt"], source="code", log=quiet)
    assert sorted(line for _, line, _ in open_items()) == [2, 4]
    enter(tmp_path / "case.rl", [{"document": "bank_may", "line": 2, "relation": "HOLDS", "from": "Ferry Lines LLC", "to": "2020 8000 7001 2345 6789", "confirm": True, "note": "the bank said so by telephone"}], "Aziza Karimova", log=quiet)
    assert [line for _, line, _ in open_items()] == [4]
