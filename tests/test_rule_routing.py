from pathlib import Path

from alibi import graph, rules
from alibi.judge import sample_documents
from alibi.pipeline import build


def test_ledger_runs_only_round_trip(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    for name, content in sample_documents(True, 1200).items():
        (src / name).write_bytes(content)
    case = tmp_path / "case.rl"
    build(src, case, source="auto")
    db = graph.connect(case)
    try:
        assert rules.active_rules(db) == [rules.R4_LOOP]
        full = rules.run_rules(db, rules.RULES)
        assert full and rules.run_rules(db) == full
        db.execute("CREATE (:Person), (:Organization)")
        assert rules.R4_KICKBACK not in rules.active_rules(db)
        db.execute("CREATE (:Event {kind: 'APPROVAL', admissible: true})")
        assert rules.R4_KICKBACK in rules.active_rules(db)
        assert rules.run_rules(db) == rules.run_rules(db, rules.RULES)
    finally:
        db.close()


def test_bundled_case_matches_full_suite():
    path = Path(__file__).resolve().parents[1] / "case.rl"
    db = graph.connect(path, read_only=True)
    try:
        assert rules.active_rules(db) == rules.RULES
        assert rules.run_rules(db) == rules.run_rules(db, rules.RULES)
    finally:
        db.close()


def test_inconclusive_probe_runs_experts(monkeypatch):
    def unavailable(*args):
        raise RuntimeError("probe unavailable")

    monkeypatch.setattr(graph, "q", unavailable)
    assert rules.active_rules(None) == rules.RULES
    monkeypatch.setattr(graph, "q", lambda *args: [{}])
    assert rules.active_rules(None) == rules.RULES


def test_typed_guard_matches_historical_guard_on_every_relation_type():
    db = graph.connect(":memory:")
    try:
        types = sorted(rules.RELATION_TYPES)
        for label in [*types, "SOURCED_FROM"]:
            for i, props in enumerate(("", "{admissible:false}", "{admissible:true, grounded:false}",
                                       "{admissible:true, grounded:true}")):
                db.execute(f"CREATE (a:Person {{id:$id}})-[:{label} {props}]->(:Person {{id:'target'}})",
                           {"id": f"{label}-{i}"})
        def matched(query):
            return sorted(graph.q(db, query, {"types": types}), key=lambda row: row["a"])

        expected = matched(rules.INADMISSIBLE_RELATIONS)
        assert len(expected) == 3 * len(types)
        assert matched(rules.TYPED_RELATION_GUARD) == expected
    finally:
        db.close()
