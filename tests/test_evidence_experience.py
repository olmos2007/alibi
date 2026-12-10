"""Offline experience: identical evidence, genuine comparison, no model."""
import pytest
from alibi.evidence_experience import LEVELS, explanation, compare_synthetic, LESSONS

@pytest.mark.parametrize("rule", [f"R{i}" for i in range(1, 11)])
def test_levels_preserve_rule_and_do_not_use_ai(rule):
    f = {"title": "Stored finding", "rule": rule, "template_explanation": "Stored rule result",
         "explanation": "AI-only text", "explanation_source": "llm:test",
         "question": "Compare evidence", "facts": {"difference": 47}, "rule_sha256": "hash"}
    pack = [{"sources": [{"doc": "a", "line": 2}, {"doc": "a", "line": 2},
                         {"doc": "b", "line": 3}]}]
    brief, essential, detailed = [explanation(f, pack, level) for level in LEVELS]
    assert all(x["summary"] == "Stored rule result" and x["rule"] == rule for x in (brief, essential, detailed))
    assert "AI-only text" not in str(detailed)
    assert essential["source_count"] == 2
    assert essential["references"] == [("a", "2"), ("b", "3")]
    assert detailed["facts"] == {"difference": 47}
    assert detailed["evidence"] == pack
    assert "facts" not in brief and "references" not in brief
    assert all("not proof" in x["caution"] for x in (brief, essential, detailed))

def test_no_ai_fallback():
    f = {"explanation": "unverified AI text", "explanation_source": "llm:test"}
    assert "unverified AI text" not in str(explanation(f, [], "Detailed"))
    assert "No stored deterministic" in explanation(f, [])["summary"]
    with pytest.raises(ValueError):
        explanation(f, [], "invalid")

def test_tour_is_short():
    assert 3 <= len(LESSONS) <= 7
    assert len({title for title, _ in LESSONS}) == len(LESSONS)

def test_lab_live_comparison():
    result = compare_synthetic(1000)
    assert result["Closed"]["integrity"] and result["Open"]["integrity"]
    assert [f["rule"] for f in result["Closed"]["findings"]] == ["R4"]
    assert result["Open"]["findings"] == []
    assert result["Closed"]["stats"]["events"] == result["Open"]["stats"]["events"] == 3
