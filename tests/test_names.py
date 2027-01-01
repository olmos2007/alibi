# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""One name in several spellings (plan 2.0, 10.4; D41): alphabets, Uzbek letters, accents, romanisations,
patronymics, legal forms. A wrong merge blames one person for another's acts, so every list of names that
must meet has a list that must not."""
import pytest

from alibi import graph
from alibi.extract import Registry, normalise
from alibi.integrity import check, possible_same_entities
from alibi.names import (close_companies, close_people, company, names_compatible, norm_name, possible_same, same_word, skeleton,
                         words)

LABEL = {"person": "Person", "org": "Organization"}


def merged(known, new, kind="person"):
    r = Registry()
    r.add({"id": f"{kind}:known", "type": LABEL[kind], "name": known})
    return r.resolve({"id": f"{kind}:new", "type": LABEL[kind], "name": new}) == f"{kind}:known"


SAME_PEOPLE = [
    # Uzbek Cyrillic and Latin, every apostrophe in use
    ("Ўткир Ғофуров", "Oʻtkir Gʻofurov"), ("Ўткир Ғофуров", "O‘tkir G‘ofurov"), ("Ўткир Ғофуров", "O’tkir G’ofurov"),
    ("Ўткир Ғофуров", "O'tkir G'ofurov"), ("Ўткир Ғофуров", "O`tkir G`ofurov"), ("Ўткир Ғофуров", "Utkir Gofurov"),
    ("Жасур Ёқубов", "Jasur Yoqubov"), ("Жасур Ёқубов", "Zhasur Yokubov"), ("Жавлон Жўраев", "Javlon Jo‘rayev"), ("Джасур Рахимов", "Jasur Rakhimov"),
    ("Хуршида Қодирова", "Xurshida Qodirova"), ("Хуршида Қодирова", "Khurshida Kodirova"), ("Шоҳруҳ Ҳакимов", "Shohruh Hakimov"),
    # Russian: passport, English and older romanisations, ё
    ("Дмитрий Зайцев", "Dmitry Zaitsev"), ("Дмитрий Зайцев", "Dmitrii Zaitsev"), ("Дмитрий Зайцев", "Dmitriy Zaytsev"),
    ("Юлия Щербакова", "Iuliia Shcherbakova"), ("Юлия Щербакова", "Yulia Shcherbakova"), ("Евгений Хабаров", "Yevgeniy Khabarov"),
    ("Алексей Соловьёв", "Алексей Соловьев"), ("Алексей Соловьёв", "Alexey Solovyev"), ("Алексей Соловьёв", "Aleksei Solovev"),
    # accents, hyphens, letters Unicode does not take apart, German transcription
    ("Jean-Pierre Lefèvre", "LEFEVRE Jean Pierre"), ("Łukasz Wójcik", "Lukasz Wojcik"), ("Søren Ødegård", "Soren Odegard"),
    ("Jürgen Groß", "Juergen Gross"), ("Jürgen Groß", "Jurgen Gross"), ("İbrahim Yıldız", "Ibrahim Yildiz"),
    # order, patronymic, case
    ("Севара Юсупова", "YUSUPOVA SEVARA KARIMOVNA"), ("Aziz Karimov", "Karimov, Aziz")]
OTHER_PEOPLE = [
    ("Севара Юсупова", "Sevar Yusupov"), ("Азиза Каримова", "Aziz Karimov"), ("Азиз Каримов", "Azim Karimov"), ("Рустам Алиев", "Rustam Valiev"),
    ("Алия Каримова", "Alya Karimova"), ("Дмитрий Зайцев", "Dmitry Zaitseva"), ("Иван Щербаков", "Ivan Sherbakov"),
    ("Ҳасан Раҳимов", "Husan Rahimov"), ("Jean-Pierre Lefèvre", "Jean Lefebvre"), ("Мария Каримова", "Marina Karimova"),
    ("Карим Цой", "Karim Choi"), ("Aziz Olimovich Karimov", "Азиз Рустамович Каримов")]


@pytest.mark.parametrize("a,b", SAME_PEOPLE)
def test_one_person_in_two_spellings_is_one(a, b):
    assert merged(a, b) and merged(b, a)


@pytest.mark.parametrize("a,b", OTHER_PEOPLE)
def test_two_people_with_similar_names_stay_two(a, b):
    assert not merged(a, b) and not merged(b, a)


def test_common_names_meet_only_their_own_spelling():
    pairs = [p.split() for p in (
        "Азиз Aziz|Азиза Aziza|Азим Azim|Акбар Akbar|Акром Akrom|Алишер Alisher|Алия Aliya|Аля Alya|Анна Anna|Аня Anya|Бобур Bobur|Ботир Botir|"
        "Валерий Valeriy|Валерия Valeriya|Гулчеҳра Gulchehra|Дилноза Dilnoza|Дилором Dilorom|Ёқуб Yoqub|Ёрқин Yorqin|Жавлон Javlon|Жамол Jamol|"
        "Жамила Jamila|Жаҳонгир Jahongir|Жанна Zhanna|Зилола Zilola|Зиёда Ziyoda|Иброҳим Ibrohim|Илҳом Ilhom|Камол Kamol|Комил Komil|Мария Maria|"
        "Марина Marina|Мурод Murod|Нодир Nodir|Нодира Nodira|Олим Olim|Темур Temur|Тимур Timur|Умар Umar|Умид Umid|Умида Umida|Фарҳод Farhod|"
        "Фаррух Farrux|Ҳасан Hasan|Ҳусан Husan|Ҳусайн Husayn|Хуршид Xurshid|Хуршида Xurshida|Шаҳноза Shahnoza|Юлия Yulia|Юсуф Yusuf|Яна Yana|"
        "Ғайрат Gʻayrat|Ғофур Gʻofur|Қодир Qodir|Камолов Kamolov|Комилов Komilov|Раҳимов Rahimov|Раҳмонов Rahmonov|Ҳасанов Hasanov|"
        "Ҳусанов Husanov|Жўраев Joʻrayev|Тўраев Toʻrayev|Щербаков Shcherbakov|Шербаков Sherbakov|Қосимов Qosimov|Касымов Kasymov|"
        "Соловьёв Solovyov|Соловьёва Solovyova|Цой Tsoi|Чой Choi|Хван Khvan").split("|")]
    for i, (cyr, _) in enumerate(pairs):
        for j, (_, lat) in enumerate(pairs):
            a, b = words(cyr)[0], words(lat)[0]
            assert same_word(a, b) == (i == j), (cyr, lat)
            assert i != j or skeleton(a) == skeleton(b), (cyr, lat)      # the index must find what the check accepts


def test_two_romanisations_without_the_original_are_proposed_not_merged():
    for a, b in (("Dmitry Zaitsev", "Dmitriy Zaytsev"), ("Khurshida Kadyrova", "Хуршида Қодирова"), ("Уткир Гафуров", "Ўткир Ғофуров"),
                 ("Жасур Ёқубов", "Джасур Якубов"), ("R. Aliev", "Rustam Aliev"), ("Ш. Ҳакимов", "Shohruh Hakimov")):
        assert not merged(a, b) and close_people(a, b), (a, b)
    for a, b in (("Aliev", "Rustam Aliev"), ("Anvar Aliev", "Rustam Aliev"), ("A. Aliev", "Rustam Aliev"), ("Karim Aliev", "Akram Aliev")):
        assert not close_people(a, b), (a, b)


def test_initials_in_both_alphabets():
    for a, b in (("Ж. Ёқубов", "Jasur Yoqubov"), ("J. Yoqubov", "Жасур Ёқубов"), ("Sh. Hakimov", "Шоҳруҳ Ҳакимов"), ("Х. Қодирова", "Xurshida Qodirova")):
        assert names_compatible(a, b), (a, b)
    assert not names_compatible("Ч. Ҳакимов", "Shohruh Hakimov") and not names_compatible("Z. Yoqubov", "Жасур Ёқубов")


@pytest.mark.parametrize("a,b,same,close", [
    ("«Шарқ Савдо» МЧЖ", "SHARQ SAVDO MCHJ", True, True), ("ООО «Кестрел Сервис»", "Kestrel Servis OOO", True, True),
    ("Orion Trade LLC", "Orion Trade, L.L.C.", True, True), ("Orion Trade Ltd", "ORION TRADE LIMITED", True, True),
    ("Müller Söhne GmbH", "MUELLER SOEHNE GMBH", True, True), ("ООО «Жаҳон»", "OOO Jahon", True, True),
    ("Orion Trade LLC", "ORION TRADE", False, True), ("Orion Trade LLC", "Orion Trade Ltd", False, True), ("ООО «Шарқ»", "Sharq MChJ", False, True),
    ("Orion Trade LLC", "Orion Trading LLC", False, False), ("Orion Trade LLC", "Orion Trade Holding LLC", False, False),
    ("Orion Trade LLC", "Trade Orion LLC", False, False)])
def test_companies_and_legal_forms(a, b, same, close):
    assert merged(a, b, "org") == merged(b, a, "org") == same
    assert close_companies(a, b) == close
    assert company("J. P. Morgan Ltd.") == (["jp", "morgan"], "ltd")


def test_ascii_names_compare_as_before():
    assert norm_name("O'Neil-Smith, J.") == "oneil smith j" and norm_name("Xo'jayev") == "khojayev"


def test_two_known_people_make_a_new_spelling_ambiguous():
    r = Registry()
    for n in ("one", "two"):
        r.add({"id": f"person:{n}", "type": "Person", "name": "Дмитрий Зайцев"})
    norm = normalise({"entities": [{"id": "person:dz", "type": "Person", "name": "Dmitry Zaitsev"}]}, "d", "Dmitry Zaitsev", r)
    assert [e["id"] for e in norm["entities"]] == ["person:dz"] and any("kept separate" in w for w in norm["warnings"])


def test_a_merge_by_spelling_is_reported_and_keeps_both_spellings():
    r = Registry()
    r.add({"id": "person:jasur", "type": "Person", "name": "Jasur Yoqubov"})
    norm = normalise({"entities": [{"id": "person:zh", "type": "Person", "name": "Жасур Ёқубов"}]}, "d", "Жасур Ёқубов", r)
    assert [e["id"] for e in norm["entities"]] == ["person:jasur"] and r.entities["person:jasur"]["aliases"] == ["Жасур Ёқубов"]
    assert any("another spelling" in w for w in norm["warnings"])


def test_check_lists_pairs_a_person_should_decide(tmp_path):
    db = graph.connect(tmp_path / "n.rl")
    graph.init_schema(db)
    for i, (label, eid, name) in enumerate((
            ("Person", "person:a", "Dmitry Zaitsev"), ("Person", "person:b", "Dmitriy Zaytsev"), ("Person", "person:c", "Omar Hasan"),
            ("Person", "person:d", "Umar Hasan"), ("Organization", "org:a", "Orion Trade LLC"), ("Organization", "org:b", "ORION TRADE"))):
        db.execute(f"CREATE (:{label} {{id: $id, name: $n}})", {"id": eid, "n": name})
    db.execute("MATCH (a:Person {id: 'person:c'}), (b:Person {id: 'person:d'}) CREATE (a)-[:RELATED_TO {admissible: true, kind: 'brother'}]->(b)")
    try:
        assert [(p["a"], p["b"]) for p in possible_same_entities(db)] == [("org:a", "org:b"), ("person:a", "person:b")]    # brothers are two people
        assert any("Dmitriy Zaytsev" in w and "not merged" in w for w in check(db)["warnings"])
    finally:
        db.close()


def test_the_list_of_pairs_is_bounded_and_quick():
    """3,000 people with one surname: compared through an index, not each with each."""
    import time
    given = [a + b + c for a in "bdfghklmnprstvz" for b in ("ab", "id", "ug", "el", "ar", "in", "ok", "es", "am", "il")
             for c in ("bek", "dor", "man", "shod", "mira", "noza", "rid", "tam", "vir", "gul", "far", "zod", "lon", "pir", "kin", "sat", "der", "nis", "mal", "run")]
    people = [{"id": f"person:{i}", "names": [f"{g} Karimov"]} for i, g in enumerate(given)]
    started = time.perf_counter()
    found = possible_same(people)
    assert len(people) == 3000 and time.perf_counter() - started < 5
    assert all(close_people(people[int(a[7:])]["names"][0], people[int(b[7:])]["names"][0]) for a, b in found)
    r = Registry()
    for e in people:
        r.add({"id": e["id"], "type": "Person", "name": e["names"][0]})
    started = time.perf_counter()
    assert r.resolve({"id": "person:new", "type": "Person", "name": "Karimov " + given[1234]}) == "person:1234"
    assert time.perf_counter() - started < 1
    assert len(possible_same([{"id": f"person:{i}", "names": ["Aziz Karimov"]} for i in range(60)], limit=50)) == 50
