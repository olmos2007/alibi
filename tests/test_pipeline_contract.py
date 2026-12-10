# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Roadmap 1.4, 4: one contract between the model's output, the validator and the graph.

Unknown event kinds are not admitted by default (B6); malformed output is dropped with a warning,
never half-admitted; a schema statement Relate refuses is an error, not silence (B5)."""
import pytest

from alibi import graph
from alibi.extract import Registry, normalise, validate_normalised

TEXT = "Date: 20.04.2026\n20.04.2026 09:00 Malika Yusupova was seen in a hurry.\n"


def registry():
    reg = Registry()
    reg.add({"id": "person:malika_yusupova", "type": "Person", "name": "Malika Yusupova"})
    return reg


def event(**kw):
    ev = {"kind": "SIGHTING", "at": "2026-04-20T09:00:00+05:00", "basis": "record",
          "quote": "Malika Yusupova was seen in a hurry.",
          "participants": [{"id": "person:malika_yusupova", "role": "subject"}]}
    ev.update(kw)
    return ev


def one(ev):
    norm = normalise({"events": [ev]}, "98_x", TEXT, registry())
    validate_normalised(norm)
    return norm, norm["events"][0]


def test_a_known_kind_is_admitted():
    assert one(event())[1]["admissible"]


@pytest.mark.parametrize("kind,shown", [("SOMETHING_NEW", "SOMETHING_NEW"), (None, "(none given)"), ("", "(none given)")])
def test_an_unknown_or_missing_kind_is_held_back_not_admitted_as_other(kind, shown):
    norm, ev = one(event(kind=kind))
    assert ev["kind"] == "OTHER" and not ev["admissible"]
    assert f"unknown event kind {shown}" in ev["quarantine"]
    assert any(w.startswith(f"unknown event kind {shown}") for w in norm["warnings"])


def test_other_given_by_the_model_is_a_known_kind():
    """OTHER is in the prompt's list of kinds: a model that uses it is not penalised (no rule reads it)."""
    assert one(event(kind="other"))[1]["admissible"]


@pytest.mark.parametrize("raw", [
    "not a JSON object",
    ["a", "list"],
    {"events": "not a list"},
    {"events": [1, "two", None]},
    {"events": [{"kind": "PAYMENT"}]},                       # no time: dropped
    {"events": [{"kind": "PAYMENT", "at": "yesterday"}]},    # time that cannot be parsed: dropped
])
def test_malformed_output_is_dropped_with_a_warning_and_admits_nothing(raw):
    norm = normalise(raw, "98_x", TEXT, registry())
    validate_normalised(norm)
    assert not any(e["admissible"] for e in norm["events"]) and norm["warnings"]


def test_schema_creation_twice_is_a_no_op(tmp_path):
    db = graph.connect(tmp_path / "x.rl")
    try:
        graph.init_schema(db)
        graph.init_schema(db)
    finally:
        db.close()


def test_a_schema_statement_relate_refuses_is_an_error_not_silence(tmp_path, monkeypatch):
    monkeypatch.setattr(graph, "DDL", graph.DDL + ["CREATE INDEX broken IF NOT EXISTS FOR (n:Event) ON (n.)"])
    db = graph.connect(tmp_path / "x.rl")
    try:
        with pytest.raises(Exception, match="syntax error"):
            graph.init_schema(db)
    finally:
        db.close()
