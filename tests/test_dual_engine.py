from pathlib import Path
from copy import deepcopy
import pytest
from alibi.dual_engine import DualEngine, VERSION, _select, reconcile
from alibi.extract import Registry
from alibi.llm import LLMConfig, LLMError

TEXT = "2025-01-01 10:00:00 UTC+05:00 meeting recorded"
def candidate(**kw):
    return dict(kind="MEETING", at="2025-01-01T10:00:00+05:00", quote=TEXT, line=1,
                grounded=True, admissible=True, quarantine=[], **kw)

def test_agreement_not_two_facts():
    selected, held, stats = _select([candidate()], [candidate()], TEXT)
    assert len(selected) == 1 and not held and stats["agreed"] == 1

def test_conflicting_candidates_are_held():
    selected, held, stats = _select([candidate(basis="record")], [candidate(basis="testimony")], TEXT)
    assert not selected and len(held) == 2 and stats["conflicting"] == 2
    assert all(not item["admissible"] for item in held)

def test_valid_single_engine_candidate_survives():
    selected, held, stats = _select([candidate()], [], TEXT)
    assert len(selected) == 1 and not held and stats["single_engine"] == 1

def test_fuzzy_quote_does_not_gain_admission():
    fake = candidate()
    fake["quote"] += " invented"
    selected, held, stats = _select([fake], [deepcopy(fake)], TEXT)
    assert not selected and len(held) == 2 and stats["rejected"] == 2

class Fake:
    def __init__(self, name, raw, url="http://localhost:11434/v1"):
        self.cfg = LLMConfig(model=name, base_url=url)
        self.raw = raw
        self.calls = []
    def is_local(self):
        return self.cfg.host == "localhost"
    def chat_json(self, system, user):
        self.calls.append((system, user))
        return self.raw

def test_two_independent_prompts():
    a, b = Fake("a", {"events": [], "secret_marker": "first-output-only"}), Fake("b", {"events": []})
    bundle, meta = DualEngine(a, b).extract(Path("test.txt"), Registry(), {"locations": []}, TEXT)
    assert bundle["version"] == VERSION and len(meta["engines"]) == 2
    assert a.calls[0][0] != b.calls[0][0] and a.calls[0][1] == b.calls[0][1]
    assert "first-output-only" not in b.calls[0][1]

def test_same_model_and_remote_endpoint_refused():
    with pytest.raises(LLMError):
        DualEngine(Fake("a", {}), Fake("a", {}))
    with pytest.raises(LLMError):
        DualEngine(Fake("a", {}), Fake("b", {}, "https://example.org"))

def test_bundle_requires_both_outputs_and_correct_source():
    for raw in ({"version": VERSION, "primary": {}},
                {"version": VERSION, "primary": {}, "secondary": {}, "_alibi": {"source_sha256": "wrong"}}):
        with pytest.raises(LLMError):
            reconcile(raw, "test", TEXT, Registry())

def test_empty_bundle_normalizes_without_reference_fallback():
    n = reconcile({"version": VERSION, "primary": {}, "secondary": {}}, "test", TEXT, Registry())
    assert n["events"] == [] and n["relations"] == [] and n["dual"]["events"]["agreed"] == 0


def test_reconciliation_keeps_source_validated_candidate():
    event = {"kind": "OTHER", "at": "2025-01-01T10:00:00+05:00", "quote": TEXT, "basis": "record"}
    raw = {"entities": [], "relations": [], "events": [event]}
    n = reconcile({"version": VERSION, "primary": raw, "secondary": deepcopy(raw)}, "test", TEXT, Registry())
    assert len(n["events"]) == 1 and n["events"][0]["admissible"]
    assert n["dual"]["events"]["agreed"] == 1


def test_conflicting_entity_ids_do_not_enter_registry():
    a = {"entities": [{"id": "person:example", "type": "Person", "name": "Person Alpha"}]}
    b = {"entities": [{"id": "person:example", "type": "Person", "name": "Person Beta"}]}
    registry = Registry()
    n = reconcile({"version": VERSION, "primary": a, "secondary": b}, "test", TEXT, registry)
    assert "person:example" not in registry.entities and not n["entities"]


def test_dual_build_replays_verified_cache(tmp_path):
    from alibi.pipeline import build
    from alibi import graph
    source = tmp_path / "sources"
    source.mkdir()
    (source / "example.txt").write_text(TEXT, encoding="utf-8")
    cache = tmp_path / "cache"
    event = {"kind": "OTHER", "at": "2025-01-01T10:00:00+05:00", "quote": TEXT, "basis": "record"}
    engine = DualEngine(Fake("a", {"events": [event]}), Fake("b", {"events": [event]}))
    out = tmp_path / "first.rl"
    report = build(source, out, source="dual", cache_dir=cache, dual_engine=engine)
    assert report["dual"]["example"]["events"]["agreed"] == 1
    replay = tmp_path / "replay.rl"
    build(source, replay, source="dual-cache", cache_dir=cache)
    db = graph.connect(replay, read_only=True)
    try:
        rows = graph.q(db, "MATCH (e:Event) RETURN count(e) AS n")
        assert rows[0]["n"] == 1
    finally:
        db.close()


def test_different_kinds_on_one_line_do_not_veto_each_other():
    left = candidate()
    right = candidate()
    right["kind"] = "MESSAGE"
    selected, held, stats = _select([left], [right], TEXT)
    assert len(selected) == 2 and not held and stats["single_engine"] == 2


def test_held_duplicate_cannot_steal_admitted_match():
    from alibi.evaluate import _pairs
    base = candidate(basis="record", participants=[])
    held = dict(base, admissible=False)
    ref = {"d": {"events": [base]}}
    pred = {"d": {"events": [held, base]}}
    pairs, _ = _pairs(["d"], ref, pred, strict=True)
    assert pairs == {"d": {1: 0}}


def test_deterministic_route_uses_same_validation():
    event = {"kind": "OTHER", "at": "2025-01-01T10:00:00+05:00",
             "quote": TEXT, "basis": "record"}
    raw = {"version": VERSION, "route": "deterministic",
           "primary": {"events": [event]}, "secondary": {}}
    n = reconcile(raw, "test", TEXT, Registry())
    assert n["events"][0]["admissible"] and n["dual"]["route"] == "deterministic"
    raw["primary"]["events"][0]["quote"] += " invented"
    n = reconcile(raw, "test", TEXT, Registry())
    assert all(not e["admissible"] for e in n["events"])
    raw["secondary"] = {"events": [event]}
    with pytest.raises(LLMError):
        reconcile(raw, "test", TEXT, Registry())


def test_quote_case_variant_restores_exact_source():
    event = candidate()
    event["quote"] = TEXT.upper().replace(" ", "  ")
    selected, held, _ = _select([event], [], TEXT)
    assert not held and selected[0]["quote"] == TEXT
    assert event["quote"] != TEXT


def test_changed_numeric_value_cannot_be_repaired_as_literal_quote():
    event = candidate()
    event["quote"] = TEXT.replace("10:00:00", "10:01:00")
    selected, held, _ = _select([event], [], TEXT)
    assert not selected and not held[0]["admissible"]


def test_repeated_quote_without_matching_line_abstains():
    event = candidate()
    event["line"] = 2
    selected, held, _ = _select([event], [], TEXT + "\nother\n" + TEXT)
    assert not selected and not held[0]["admissible"]
