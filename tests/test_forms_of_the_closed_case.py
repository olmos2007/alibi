# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""What the one run on the closed case showed this reader could not do (D51), on other papers, in three languages."""
import pytest

from alibi.case_reader import read_case
from alibi.record_reader import read_records
from alibi.settings import parse_settings
from alibi.unread import unread_lines

SETTINGS = parse_settings({"name": "Cotton", "timezone": "+05:00"}, "cotton")


def reading(text):
    return read_records("paper", text, zone="+05:00", places={}, locations=[])


def props(f, name):
    return next(e["props"] for e in f.entities.values() if e["name"] == name)


def ties(f, kind):
    return {(f.entities[a]["name"], f.entities[b]["name"]) for t, a, b in f.relations if t == kind}


@pytest.mark.parametrize("title", ["Approval limit", "Approval threshold", "Signing authority", "Authority limit", "May approve up to", "Предельная сумма согласования", "Лимит на утверждение платежей",
                                   "Право подписи до", "To'lovni tasdiqlash chegarasi", "To'lovlarni imzolash limiti", "Tasdiqlash haddi"])
def test_what_a_person_may_approve_alone_is_called_many_names(title):
    f = reading(f"White Cotton LLC - employee record\n\nName:       Laziz Yusupov\nPosition:   Deputy head\n{title}:   15 000 USD\n")
    assert props(f, "Laziz Yusupov")["approval_limit_usd"] == 15000.0 and unread_lines(f) == []


@pytest.mark.parametrize("title", ["Bonus of the year", "Премия за год", "Yillik mukofot", "Fuel threshold"])
def test_another_sum_on_a_card_is_no_limit_and_is_listed(title):
    """Left out in silence before: the card was 'read', and nobody was told of the sum."""
    f = reading(f"White Cotton LLC - employee record\n\nName:       Laziz Yusupov\nPosition:   Deputy head\n{title}:   15 000 USD\n")
    assert "approval_limit_usd" not in props(f, "Laziz Yusupov") and unread_lines(f) == [5]


@pytest.mark.parametrize("text, kin", [
    ("Xodimning shaxsiy varaqasi\n\nF.I.Sh.:  Yusupov Laziz Anvarovich\nLavozimi:  hisobchi\nIsh beruvchi:  \"Oq Paxta\" MChJ\nYaqin qarindoshlari:  Yusupova Nodira - singlisi\n                      Yusupova Feruza - turmush o'rtog'i\n", {"Yusupova Nodira", "Yusupova Feruza"}),
    ("Личная карточка работника ООО «Белый Хлопок»\n\nФИО:  Юсупов Лазиз Анварович\nДолжность:  бухгалтер\nБлизкие родственники:  Юсупова Нодира - сестра; Юсупова Феруза - жена\n", {"Юсупова Нодира", "Юсупова Феруза"}),
    ("White Cotton LLC - employee record\n\nName:  Laziz Yusupov\nPosition:  Accountant\nRelatives:  Nodira Yusupova (sister), Feruza Yusupova (wife)\n", {"Nodira Yusupova", "Feruza Yusupova"})])
def test_every_relative_on_a_card_is_read(text, kin):
    assert {b for _, b in ties(reading(text), "RELATED_TO")} == kin


def test_one_relative_with_more_about_them_stays_one():
    f = reading("White Cotton LLC - employee record\n\nName:  Laziz Yusupov\nPosition:  Accountant\nRelatives:  Nodira Yusupova, sister, Works Abroad\n")
    assert {b for _, b in ties(f, "RELATED_TO")} == {"Nodira Yusupova"}


@pytest.mark.parametrize("title, employer", [("Employee record - White Cotton Cooperative", "White Cotton Cooperative"), ("\"OQ PAXTA\" KOOPERATIVI - XODIM VARAQASI", "\"OQ PAXTA\" KOOPERATIVI"),
                                             ("КООПЕРАТИВ «БЕЛЫЙ ХЛОПОК» - КАРТОЧКА РАБОТНИКА", "КООПЕРАТИВ «БЕЛЫЙ ХЛОПОК»")])
def test_a_cooperative_is_an_employer_on_either_side_of_the_title(title, employer):
    assert ties(reading(f"{title}\n\nName:       Laziz Yusupov\nPosition:   Accountant\n"), "EMPLOYED_BY") == {("Laziz Yusupov", employer)}


AGREEMENT = """SUPPLY AGREEMENT No. KL-5
Khiva, 7 May 2026

Reed Pottery Cooperative (the "Customer"), represented by its chairman Lola Azimova,
and Zar Clay LLC (the "Seller"), represented by its director Kamol Umarov, agree:

1. The Seller supplies clay.

{signed}

For the Customer:  {customer}
For the Seller:    {seller}
"""


def test_a_contract_signed_on_a_day_without_an_hour_is_a_signing_of_that_day():
    got = read_case([("agreement", AGREEMENT.format(signed="This agreement was signed on 8 May 2026 in two copies.", customer="L. Azimova", seller="K. Umarov"))], SETTINGS)
    raw, names = got.documents["agreement"].raw, {e["id"]: e["name"] for e in got.entities}
    (event,) = [e for e in raw["events"] if e["kind"] == "SIGNATURE"]
    assert event["at"] == "2026-05-08"                                                          # no hour is made up
    assert {names[p["id"]] for p in event["participants"] if p["role"] == "signer"} == {"Lola Azimova", "Kamol Umarov"}
    assert [(names[r["from"]], names[r["to"]]) for r in raw["relations"] if r["type"] == "DIRECTOR_OF"] == [("Kamol Umarov", "Zar Clay LLC")]       # the chairman is told of, and listed


@pytest.mark.parametrize("signed, customer", [("The goods are paid within five days of 8 May 2026.", "L. Azimova"), ("This agreement was signed on 8 May 2026 in two copies.", "______________")])
def test_printed_names_alone_or_a_blank_line_sign_nothing(signed, customer):
    f = reading(AGREEMENT.format(signed=signed, customer=customer, seller="______________" if "_" in customer else "K. Umarov"))
    assert [e for e in f.events if e["kind"] == "SIGNATURE"] == []


def said(text):
    """What a statement gives next to the agreement above."""
    return read_case([("agreement", AGREEMENT.format(signed="", customer="", seller="")), ("said", text)], SETTINGS).documents["said"]


@pytest.mark.parametrize("text, line", [
    ("STATEMENT OF OYBEK RAJABOV\nKhiva, 22 July 2026\n\nI am the night guard of Reed Pottery Cooperative. I saw nobody.\n", 4),
    ("STATEMENT OF OYBEK RAJABOV\nKhiva, 22 July 2026\n\nI work as a driver at Zar Clay LLC.\n", 4),
    ("STATEMENT\nI, Oybek Rajabov, driver of Zar Clay LLC, state:\n\nI saw nobody.\n", 2),
    ("ОБЪЯСНЕНИЕ\nЯ, Раджабов Ойбек, водитель ООО «Зар Клей», поясняю:\n\nЯ никого не видел.\n", 2),
    ("ОБЪЯСНЕНИЕ РАДЖАБОВА ОЙБЕКА\nХива, 22.07.2026\n\nЯ работаю водителем в ООО «Зар Клей».\n", 4),
    ("TUSHUNTIRISH XATI\nMen, Rajabov Oybek, quyidagilarni bildiraman.\n\nMen \"Zar Clay\" MChJ tungi qorovuliman. Hech kimni ko'rmadim.\n", 4)])
def test_a_post_a_witness_names_as_their_own_is_shown_to_a_person(text, line):
    got = said(text)
    assert got.unread == [line] and got.raw["relations"] == []


@pytest.mark.parametrize("text", ["I work as a driver.", "I have never worked for Zar Clay LLC.", "I was with the driver of Zar Clay LLC."])
def test_no_post_of_their_own_at_a_company_is_told_here(text):
    assert said(f"STATEMENT OF OYBEK RAJABOV\nKhiva, 22 July 2026\n\n{text}\n").unread == []
