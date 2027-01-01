# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""How people say when and where (D46): hours, days, stretches of time, the end of a sentence, whose name a declined
surname is. What is only a bound ('by six', 'after the 20th') is no time of an event."""
from datetime import date

import pytest

from alibi.inflect import DocWords, settled
from alibi.spoken import CaseNames, clocks, days, open_day, sentences, stretch
from tests.invented_cases import BRIDGE

SAID = date(2026, 6, 12)


def hours(text, **kw):
    return " ".join("|".join("%02d:%02d" % divmod(o, 60) for o in c.options) + f"±{c.precision}" for c in clocks(text, **kw))


@pytest.mark.parametrize("text, said", [
    # in digits: exact
    ("left at 18:05", "18:05±0"), ("at 6:15 p.m. she left", "18:15±0"), ("at 3.15 pm", "15:15±0"), ("at 1830 hrs", "18:30±0"), ("at 14.30.", "14:30±0"),
    ("в 18-00 ушёл", "18:00±0"), ("в 9 часов 40 минут", "09:40±0"), ("soat 18.00 da", "18:00±0"),
    # in words: a quarter of an hour either way; morning or evening only if it is said
    ("at half past six", "06:30|18:30±15"), ("at a quarter to five in the afternoon", "16:45±15"), ("at 9 we met", "09:00|21:00±15"), ("at ten to eight in the evening", "19:50±15"),
    ("в девять утра", "09:00±15"), ("без четверти пять", "04:45|16:45±15"), ("в полдень", "12:00±15"), ("в час дня", "13:00±15"),
    ("soat oltida", "06:00|18:00±15"), ("kechqurun soat olti yarimda", "18:30±15"),
    # 'about'
    ("around 10:00", "10:00±30"), ("Around nine in the evening Istanbul time", "21:00±30"), ("часов в девять вечера", "21:00±30"), ("где-то в 7 вечера", "19:00±30"),
    ("taxminan soat 15:00 larda", "15:00±30"), ("ertalab soat to‘qqizlarda", "09:00±30"),
])
def test_hours_as_people_say_them(text, said):
    assert hours(text) == said


@pytest.mark.parametrize("text", [
    "after six", "until noon", "by 18:00", "no earlier than 15:00", "later than 15:00", "at 15:00 at the latest", "the 15:30 train", "between 9 and 10", "from 09:00 to 11:00",
    "после 18:00 никого не было", "до девяти вечера", "не раньше 15:00", "самое позднее в 15:00", "soat 15:00 dan keyin",
    "about 30 people came", "about three weeks later", "at 5 Kudaibergen Street", "в два экземплярах", "invoice for 149,200 at 12.5%",
])
def test_a_bound_or_another_number_is_no_hour_of_an_event(text):
    assert hours(text) == ""


def test_every_hour_is_listed_for_the_person_who_reads_on():
    assert len(clocks("until noon, after 18:00", every=True)) == 2


@pytest.mark.parametrize("text, said", [
    ("On Monday the 25th of May I signed", ["2026-05-25"]), ("25-го мая 2026 года", ["2026-05-25"]), ("21-may kuni", ["2026-05-21"]), ("on 20 December", ["2025-12-20"]),
    ("20 May last year", ["2025-05-20"]), ("yesterday", ["2026-06-11"]), ("on the 9th", ["2026-04-09"]),
    ("by 20 May", []), ("до 20 мая", []), ("two days after 20 May", []), ("20-maygacha", []), ("20-maydan keyin", []),
])
def test_days_named_and_days_that_are_only_a_bound(text, said):
    assert [str(d.day) for d in days(text, SAID, date(2026, 4, 2))] == said


def test_one_of_two_days_is_neither():
    assert open_day("on 20 or 21 May") and open_day("20 или 21 мая") and open_day("20 yoki 21-may kuni") and not open_day("on 20 May and on 21 May")


def test_a_stretch_of_time():
    assert stretch("from 14:00 to 18:00") == (840, 1080) == stretch("с 14 до 18") and stretch("at 14:00") is None


def test_where_a_sentence_ends():
    text = "On 10 March she was at No. 5. Mr. Aliev came. R. Aliev signed. At 10.00 we left."
    assert [text[a:b] for a, b in sentences(text)] == ["On 10 March she was at No. 5.", "Mr. Aliev came.", "R. Aliev signed.", "At 10.00 we left."]


UZBEK = ". Men bu haqida soat uchun kuni keyin aytdim va ham emas."       # Uzbek endings are looked for in a text that reads as Uzbek
PLACES = [(x["id"], [x["name"], *x["aliases"]], x["city"]) for x in BRIDGE["locations"]]


@pytest.mark.parametrize("text, place, way", [
    ("I was at the site at 15:00", "loc:site", "at"), ("I went to the head office", "loc:head_office", "to"), ("I left the registry and then from the site I drove home", "loc:site", "from"),
    ("I stood near the site", "loc:site", "near"), ("the site was closed", "loc:site", None),
    ("я была на стройплощадке", "loc:site", "at"), ("я приехала на стройплощадку", "loc:site", "at"),        # 'на' is at or to: the verb says which ("я уехала со стройплощадки", "loc:site", "from"),
    ("qurilish maydonida edim", "loc:site", "at"), ("qurilish maydoniga keldim", "loc:site", "to"), ("bosh ofisdan chiqdim", "loc:head_office", "from"),
])
def test_how_a_text_speaks_of_a_place(text, place, way):
    names = CaseNames(text + UZBEK, [], PLACES)
    ways = {p.id: names.way_of(text, p) for p in names.places_in(text)}
    assert ways[place] == way


@pytest.mark.parametrize("text, places", [
    ("I was at the site", ["loc:site"]), ("I was at another site", []), ("I was at the site of another company", []), ("я была в их главном офисе", []),
    ("я была в главном офисе", ["loc:head_office"]), ("qurilish maydonida edim", ["loc:site"]), ("boshqa qurilish maydonida edim", []),
])
def test_another_site_is_not_the_site(text, places):
    names = CaseNames(text + UZBEK, [], PLACES)
    assert [p.id for p in names.places_in(text) if not names.owned_by_other(text, p, set())] == places


def test_whose_a_declined_surname_is():
    """'Назарова' is 'of Назаров' or a woman; the word that asks for the case says which."""
    assert settled("Назарова", "Назаров", "20 октября я видела ") and settled("Назарова", "Назаров", "я была у ")
    assert settled("Назарову", "Назарова", "20 октября я видела ") and not settled("Назарова", "Назарова", "я видела ")
    assert settled("Кодирову", "Кодирова", "", " я не знаю") and not settled("Назарова", "Назаров", "Пришла ")


def test_a_document_names_a_person_by_a_declined_surname_only_if_the_words_around_say_so():
    man, woman = ["Назаров Отабек Шавкатович"], ["Кодирова Феруза Бахтиёровна"]
    assert DocWords("20 октября в 15:00 я видела Назарова на стройплощадке.").names_person(man, set())
    assert DocWords("Кодирову я не знаю.").names_person(woman, set())
    assert not DocWords("Договор подписала Назарова.").names_person(man, set())           # a woman, not Назаров
    assert not DocWords("20 октября я видела Назарова.").names_person(man, {"nazarova"})    # the case knows a woman of that name
