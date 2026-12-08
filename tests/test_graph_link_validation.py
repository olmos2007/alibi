"""Graph facts must respect endpoint types and never trust invented derived events."""
import pytest
from alibi.extract import Registry, normalise

TEXT = "Date: 20.04.2026\n20.04.2026 09:00 Alice Test and Example Corp discussed device Alpha.\n"
QUOTE = TEXT.splitlines()[1]


def reg():
    r = Registry()
    for eid, typ, name in [
        ("person:alice_test", "Person", "Alice Test"),
        ("org:example_corp", "Organization", "Example Corp"),
        ("device:alpha", "Device", "device Alpha"),
    ]:
        r.add({"id": eid, "type": typ, "name": name})
    return r


@pytest.mark.parametrize("kind,src,dst", [
    ("RELATED_TO", "org:example_corp", "person:alice_test"),
    ("HOLDS", "person:alice_test", "device:alpha"),
    ("ISSUED_TO", "person:alice_test", "device:alpha"),
])
def test_wrong_relation_endpoints_go_to_review(kind, src, dst):
    r = normalise({"relations": [{"type": kind, "from": src, "to": dst, "quote": QUOTE}]},
                  "sample", TEXT, reg())["relations"][0]
    assert r["grounded"] and not r["admissible"]
    assert any("incompatible endpoint types" in q for q in r["quarantine"])


def event(**changes):
    raw = {"kind": "MEETING", "at": "2026-04-20T09:00:00+05:00", "basis": "record",
           "quote": QUOTE, "participants": [{"id": "person:alice_test", "role": "attendee"}]}
    raw.update(changes)
    return normalise({"events": [raw]}, "sample", TEXT, reg())["events"][0]


def test_derived_presence_cannot_be_supplied_by_extraction():
    assert not event(kind="ON_SITE")["admissible"]


def test_unknown_role_is_not_silently_admitted():
    assert not event(participants=[{"id": "person:alice_test", "role": "invented"}])["admissible"]


def test_device_cannot_be_participant():
    assert not event(participants=[{"id": "device:alpha", "role": "actor"}])["admissible"]


def test_duplicate_participants_are_removed():
    p = {"id": "person:alice_test", "role": "attendee"}
    result = event(participants=[p, p])
    assert result["admissible"] and result["participants"] == [p]


def test_entity_type_mismatch_does_not_pollute_registry():
    r = reg()
    norm = normalise({"entities": [{"id": "org:other", "type": "Person", "name": "Alice Test"}]},
                     "sample", TEXT, r)
    assert "org:other" not in r.entities and not norm["entities"]
