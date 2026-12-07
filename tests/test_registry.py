"""Entity resolution must not merge two different people because they share a surname or an alias."""
from alibi.extract import Registry, names_compatible, normalise


def reg_with(*people):
    r = Registry()
    for pid, name, aliases in people:
        r.add({"id": pid, "type": "Person", "name": name, "aliases": aliases})
    return r


def test_name_compatibility():
    assert names_compatible("R. Aliev", "Rustam Aliev")
    assert names_compatible("Aliev Rustam", "Rustam Aliev")
    assert names_compatible("Aliev", "Rustam Aliev")
    assert not names_compatible("Anvar Aliev", "Rustam Aliev")


def test_same_person_under_another_spelling_is_merged():
    r = reg_with(("person:rustam_aliev", "Rustam Aliev", ["R. Aliev"]))
    assert r.resolve({"id": "person:r_aliev", "name": "R. Aliev"}) == "person:rustam_aliev"


def test_relative_with_same_surname_is_not_merged():
    r = reg_with(("person:rustam_aliev", "Rustam Aliev", ["Aliev"]))
    assert r.resolve({"id": "person:anvar_aliev", "name": "Anvar Aliev", "aliases": ["Aliev"]}) is None


def test_alias_shared_by_two_people_is_ambiguous():
    r = reg_with(("person:rustam_aliev", "Rustam Aliev", ["A. Aliev office"]),
                 ("person:anvar_aliev", "Anvar Aliev", ["A. Aliev office"]))
    ent = {"id": "person:someone", "name": "A. Aliev office"}
    assert r.resolve(ent) is None
    assert r.candidates(ent) == ["person:anvar_aliev", "person:rustam_aliev"]


def test_ambiguity_is_reported_and_entity_kept_separate():
    r = reg_with(("person:rustam_aliev", "Rustam Aliev", ["Aliev"]),
                 ("person:anvar_aliev", "Anvar Aliev", ["Aliev"]))
    raw = {"entities": [{"id": "person:aliev", "type": "Person", "name": "Aliev"}], "relations": [], "events": []}
    norm = normalise(raw, "doc", "", r)
    assert [e["id"] for e in norm["entities"]] == ["person:aliev"]
    assert any("ambiguous name" in w for w in norm["warnings"])


def test_registry_never_merges_across_types():
    r = Registry()
    r.add({"id": "org:kestrel_supply", "type": "Organization", "name": "Kestrel Supply"})
    assert r.resolve({"id": "person:kestrel_supply", "name": "Kestrel Supply"}) is None


def test_distinct_accounts_with_shared_holder_name_stay_distinct():
    r = Registry()
    r.add({"id": "acct:uz001234567890", "type": "Account", "name": "Example Corp account"})
    second = {"id": "acct:uz009999567890", "type": "Account", "name": "Example Corp account"}
    assert r.resolve(second) is None
    r.add(second)
    assert len(r.entities) == 2
    assert r.resolve(second) == second["id"]


def test_reused_person_id_cannot_poison_previous_document_identity():
    reg = reg_with(("person:shared", "Alice Rivera", []))
    raw = {"entities": [{"id": "person:shared", "type": "Person", "name": "Bob Rivera"}],
           "events": [{"kind": "MEETING", "basis": "record", "at": "2026-04-20T09:00:00+05:00",
                       "participants": [{"id": "person:shared", "role": "attendee"}],
                       "quote": "2026-04-20 09:00 Bob Rivera attended."}]}
    result = normalise(raw, "second", raw["events"][0]["quote"], reg)
    isolated = result["entities"][0]["id"]
    assert isolated.startswith("person:unresolved_") and isolated != "person:shared"
    assert result["events"][0]["participants"][0]["id"] == isolated
    assert reg.entities["person:shared"]["aliases"] == []
    assert reg.entities["person:shared"]["name"] == "Alice Rivera"
    assert any("conflicting person identity" in w for w in result["warnings"])
