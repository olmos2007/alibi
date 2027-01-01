# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Who is who over the whole case (D45). Before, names were joined document by document in the order of the files:
'KARIMOVA D.' in the first file became a person of her own, because the staff list came later."""
import random

from alibi.extract import account_id
from alibi.linking import link, login_fits, match_entities
from alibi.record_reader import read_records
from tests.invented_cases import DAIRY, SCHOOL


def doc(*entities, relations=(), events=()):
    ents = []
    for e in entities:
        label, name, *more = e
        props = more[0] if more else {}
        prefix = {"Person": "person", "Organization": "org", "Device": "device"}[label]
        ents.append({"id": f"{prefix}:{props.get('id') or name.lower().replace(' ', '_')}", "type": label, "name": name, "aliases": list(props.get("aliases", [])),
                     "props": {k: v for k, v in props.items() if k not in ("id", "aliases")}})
    return {"entities": ents, "relations": list(relations), "events": list(events)}


def groups(linked, label="Person"):
    return sorted(sorted({e["name"], *e["aliases"]}) for e in linked.entities if e["type"] == label)


def test_a_short_name_is_the_one_person_it_fits_whatever_comes_first():
    docs = [doc(("Person", "KARIMOV D.")), doc(("Person", "d.karimov", {"login": "d.karimov"})), doc(("Person", "Karimov Davron Olimovich")), doc(("Person", "Каримов Даврон"))]
    for order in ([0, 1, 2, 3], [3, 2, 1, 0], [1, 3, 0, 2]):
        out = link([docs[i] for i in order])
        assert groups(out) == [sorted(["KARIMOV D.", "Karimov Davron Olimovich", "d.karimov", "Каримов Даврон"])]
    assert out.read_as[0] == [("d.karimov", "Karimov Davron Olimovich")] and out.warnings == [[], [], [], []]


def test_a_name_that_fits_two_people_is_neither():
    out = link([doc(("Person", "Karimov Davron Olimovich"), ("Person", "Karimov Doston Olimovich")), doc(("Person", "D. Karimov"))])
    assert groups(out) == [["D. Karimov"], ["Karimov Davron Olimovich"], ["Karimov Doston Olimovich"]]
    assert "fits Karimov Davron Olimovich and Karimov Doston Olimovich" in out.warnings[1][0]


def test_an_initial_is_not_the_surname():
    """'A. Aliev' is not Rustam Aliev: the 'A' stands for a given name, and it was compared with the surname."""
    out = link([doc(("Person", "Aliev Rustam Bakhtiyorovich")), doc(("Person", "A. Aliev"))])
    assert len(groups(out)) == 2 and out.read_as[1] == []


def test_initials_stand_in_the_order_of_the_names():
    """'Aliev S. A.' is Sanjar Alisherovich, and not his father Aliev Alisher, whose 'A' is only the second initial."""
    people = doc(("Person", "Aliev Sanjar Alisherovich"), ("Person", "Алиев Алишер"))
    out = link([doc(("Person", "Алиев С. А.")), people])
    assert ["Aliev Sanjar Alisherovich", "Алиев С. А."] in groups(out) and ["Алиев Алишер"] in groups(out)
    out = link([doc(("Person", "B. Aliev")), doc(("Person", "Aliev Rustam Bakhtiyorovich"))])
    assert groups(out) == [["Aliev Rustam Bakhtiyorovich"], ["B. Aliev"]]


def test_one_login_of_two_names_and_then_twice_alone():
    """Two lists give one login to two spellings of a name; the first log with that login makes it a person of its own,
    and at the second log the warning asked for the full name of that person: the case was not built at all."""
    lists = [doc(("Person", "Zuyeva Alla Borisovna", {"login": "a.zueva"})), doc(("Person", "Zueva Alla", {"login": "a.zueva"}))]
    out = link([*lists, *(doc(("Person", "a.zueva", {"login": "a.zueva"})) for _ in range(2))])
    assert out.warnings[3] == ["'a.zueva' fits Zuyeva Alla Borisovna and Zueva Alla and a.zueva: kept as a separate person"]
    assert ["a.zueva"] in groups(out)


def account(number):
    return {"entities": [{"id": account_id(number), "type": "Account", "name": number, "aliases": [], "props": {"number": number}}], "relations": [], "events": []}


def test_an_iban_and_the_number_inside_it_are_one_account():
    """One payment was counted twice: one bank wrote the payer's account with 'UZ20' before it, the other without."""
    bare, iban = "2020 8000 5555 0000 3003", "UZ20 2020 8000 5555 0000 3003"
    for order in ((bare, iban), (iban, bare)):
        out = link([account(x) for x in order])
        assert {e["id"] for raw in out.documents for e in raw["entities"]} == {"acct:20208000555500003003"}
        assert groups(out, "Account") == [[bare, iban]]
    out = link([account(bare)], [{"id": account_id(iban), "type": "Account", "name": iban, "aliases": []}])
    assert out.documents[0]["entities"][0]["id"] == account_id(iban)             # a case keeps the id it already has


def test_two_ibans_with_one_number_inside_stay_two_accounts():
    numbers = ("DE61 1904 3002 3457 3201 00", "AT61 1904 3002 3457 3201 00", "1904 3002 3457 3201 00")
    assert len(groups(link([account(x) for x in numbers]), "Account")) == 3
    assert len(groups(link([account("UZ20 2020 8000 5555 0000 3003"), account("5555 0000 3003")]), "Account")) == 2       # a part of the number


def test_a_login_belongs_to_whom_the_staff_list_gives_it():
    """'s.ergashev' by its form is Sardor or Said; the list says whose it is."""
    staff = doc(("Person", "Ergashev Sardor", {"login": "ergashev1"}), ("Person", "Ergashev Said", {"login": "s.ergashev"}))
    out = link([doc(("Person", "s.ergashev", {"login": "s.ergashev"})), staff])
    assert ["Ergashev Said", "s.ergashev"] in groups(out)


def test_two_rows_with_one_name_and_different_logins_are_two_people():
    f = read_records("staff", """Staff list
Name              Position     Login
Karimov Davron    Driver       d.karimov
Karimov Davron    Clerk        karimov.d2
""", zone="+05:00", places={}, locations=[])
    out = link([f.raw()])
    assert groups(out) == [["Karimov Davron", "d.karimov"], ["Karimov Davron", "karimov.d2"]]


def test_one_company_in_three_languages_and_two_companies_in_one():
    out = link([doc(("Organization", "ООО «Умид Моторс»")), doc(("Organization", "Umid Motors LLC")), doc(("Organization", '"UMID MOTORS" MChJ'))])
    assert len(groups(out, "Organization")) == 1 and out.read_as[1] == [("Umid Motors LLC", "ООО «Умид Моторс»")]
    # two English forms: two companies, as the owner of one may well want it to look like the other
    out = link([doc(("Organization", "Umid Motors LLC")), doc(("Organization", "Umid Motors Ltd"))])
    assert len(groups(out, "Organization")) == 2
    # and a translation that fits both joins neither
    out = link([doc(("Organization", "Umid Motors LLC"), ("Organization", "Umid Motors Ltd")), doc(("Organization", "ООО «Умид Моторс»"))])
    assert len(groups(out, "Organization")) == 3


def test_documents_added_to_a_case_keep_its_ids():
    known = [{"id": "person:davron", "type": "Person", "name": "Karimov Davron Olimovich", "aliases": ["d.karimov"]},
             {"id": "org:umid", "type": "Organization", "name": "Umid Motors LLC", "aliases": []}]
    event = {"kind": "MEETING", "participants": [{"id": "person:d._karimov", "role": "attendee"}]}
    out = link([doc(("Person", "D. Karimov"), ("Organization", "UMID MOTORS LLC"), ("Person", "Aziz Nazarov"), events=[event])], known)
    assert [e["id"] for e in out.documents[0]["entities"]] == ["person:davron", "org:umid", "person:aziz_nazarov"]
    assert out.documents[0]["events"][0]["participants"] == [{"id": "person:davron", "role": "attendee"}]


def test_the_forms_of_a_login():
    name = "Karimov Davron Olimovich"
    assert all(login_fits(x, name) for x in ("d.karimov", "karimov.d", "davron_karimov", "dkarimov", "karimovd", "karimov", "d.karimov2"))
    assert not any(login_fits(x, name) for x in ("o.karimova", "s.karimov", "karim", "davr", "admin"))


def test_the_order_of_the_papers_does_not_matter():
    for case in (SCHOOL, DAIRY):
        raws = [read_records(k, t, zone="+05:00", places=case["timezones"], locations=case["locations"]).raw() for k, t in case["docs"].items()]
        first = link(raws)
        for seed in range(5):
            mixed = raws[:]
            random.Random(seed).shuffle(mixed)
            again = link(mixed)
            for label in ("Person", "Organization", "Device"):
                assert groups(again, label) == groups(first, label)


def test_two_readings_of_one_case_are_compared_by_name():
    known = [{"id": "person:davron_karimov", "type": "Person", "name": "Davron Karimov", "aliases": []},
             {"id": "org:cards", "type": "Organization", "name": "Silk Cards (agency)", "aliases": []}]
    mine = [{"id": "person:karimov_davron_olimovich", "type": "Person", "name": "Karimov Davron Olimovich"}, {"id": "org:silk_cards", "type": "Organization", "name": "SILK CARDS"}]
    assert match_entities(mine, known) == {"person:karimov_davron_olimovich": "person:davron_karimov", "org:silk_cards": "org:cards"}
