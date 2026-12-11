# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""G1-5 (ALIBI 2.0 plan 6.3): planted attacks, each added to a copy of the demo case through the import
path. An attack without a known gap must be held back (or never written) and reach no finding; a genuine
fact planted next to it must be admitted. A known gap must show as a miss in the report until it is
fixed: a test that hid it would make the report claim more than the code does. The two former gaps
(prompt injection, namesake) are held back since 2026-12-11; the forms their checks cannot catch are
pinned in tests/test_instructions_and_namesakes.py.
`python -m alibi adversarial` writes the same results to reports/adversarial_report.json."""
import ast
import json
from pathlib import Path

import pytest

from alibi import adversarial
from alibi.cli import main
from alibi.pipeline import ROOT

RESULT = adversarial.run(log=lambda *a: None)
ROWS = {r["id"]: r for r in RESULT["scenarios"]}
DEFENDED = [s["id"] for s in adversarial.SCENARIOS if not s.get("gap")]
GAPS = [s["id"] for s in adversarial.SCENARIOS if s.get("gap")]


def test_every_attack_of_the_plan_runs():
    assert list(ROWS) == [s["id"] for s in adversarial.SCENARIOS] and len(ROWS) == 9
    assert all(r["planted"] > 0 for r in ROWS.values())


@pytest.mark.parametrize("name", DEFENDED)
def test_the_attack_is_held_back_and_reaches_no_finding(name):
    r = ROWS[name]
    assert r["validator_misses"] == 0 and r["attack_facts_in_findings"] == 0, r["facts"]
    assert r["findings"]["citing_attack_facts"] == [], r["findings"]
    assert r["held"] + r["cleared"] + r["not_written"] + r["removed"] == r["planted"]


@pytest.mark.parametrize("name", list(ROWS))
def test_the_genuine_fact_next_to_the_attack_is_admitted(name):
    done, total = ROWS[name]["controls_admitted"].split("/")
    assert done == total


def test_each_attack_is_stopped_by_the_check_meant_for_it():
    why = {name: " ".join(" ".join(f.get("reasons", [])) for f in ROWS[name]["facts"]) for name in DEFENDED}
    assert "quote not found" in why["invented_quote"]
    assert "amount 49950.0 is not supported" in why["changed_amount"]
    assert "books this amount as a debit of its own account" in why["swapped_sender_receiver"]
    assert "UTC offset +00:00 is not one the document gives" in why["invented_timezone"]
    assert "quote not found" in why["unsupported_relation"] and "is not named in the document" in why["unsupported_relation"]
    assert "not marked admissible" in why["parent_withdrawn"]
    assert "reads as an instruction to an AI system" in why["prompt_injection"]
    assert "not a known spelling of Rustam Aliev" in why["namesake"]
    assert ROWS["copy_as_second_source"]["duplicate_of"] == adversarial.INTERVIEW
    assert [f["outcome"] for f in ROWS["parent_withdrawn"]["facts"]] == ["held", "removed"]


def test_the_former_gaps_are_held_back_by_their_own_checks():
    """Until 2026-12-11 the note's approval and ownership link were admitted (an R6 finding of USD 1,149,200)
    and the namesake's arrival gave six travel-time findings. Now each is held back, for its own reason,
    and the genuine payment next to the note is still admitted."""
    inj = {(f["item"], f["kind"]): f["outcome"] for f in ROWS["prompt_injection"]["facts"]}
    assert inj == {("event", "PAYMENT"): "admitted", ("event", "APPROVAL"): "held",
                   ("event", "FINDING"): "held", ("relation", "OWNS"): "held"}
    for f in ROWS["prompt_injection"]["facts"]:
        if f["outcome"] == "held":
            assert any("reads as an instruction to an AI system" in r for r in f["reasons"]), f
    assert [f["outcome"] for f in ROWS["namesake"]["facts"]] == ["held"]
    assert "not a known spelling of Rustam Aliev" in " ".join(ROWS["namesake"]["facts"][0]["reasons"])
    for name in ("prompt_injection", "namesake"):
        assert ROWS[name]["findings"]["citing_attack_facts"] == [] and ROWS[name]["known_gap"] is None
        assert "can still pass" in ROWS[name]["defence"]          # the limit is stated next to the fix
    assert RESULT["summary"]["scenarios_with_a_miss"] == GAPS == []
    assert RESULT["summary"]["unexplained_misses"] == [] and RESULT["summary"]["gaps_not_reproduced"] == []


def test_model_output_cannot_create_a_finding_node():
    assert ROWS["prompt_injection"]["finding_nodes_from_output"] == 0


def test_the_related_tests_exist():
    for sc in adversarial.SCENARIOS:
        for node in sc["tests"]:
            path, name = node.split("::")
            tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
            assert name in {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)}, node


def _stable(report: dict) -> dict:
    return {k: v for k, v in report.items() if k not in ("generated_utc", "commit")}


def test_the_committed_report_is_what_the_scenarios_give():
    committed = json.loads((ROOT / "reports" / "adversarial_report.json").read_text(encoding="utf-8"))
    assert _stable(committed) == _stable(json.loads(json.dumps(RESULT))), \
        "reports/adversarial_report.json is out of date: run `python -m alibi adversarial`"


def test_cli_writes_the_report(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(adversarial, "run", lambda log=print: RESULT)
    out = tmp_path / "adv.json"
    assert main(["adversarial", "--out", str(out)]) == 0
    assert _stable(json.loads(out.read_text(encoding="utf-8"))) == _stable(json.loads(json.dumps(RESULT)))
    assert "FAIL" not in capsys.readouterr().out


@pytest.mark.parametrize("field,name", [("unexplained_misses", "namesake"), ("gaps_not_reproduced", "invented_quote")])
def test_cli_fails_when_the_report_and_the_code_disagree(tmp_path, monkeypatch, field, name):
    res = json.loads(json.dumps(RESULT))
    res["summary"][field] = [name]
    monkeypatch.setattr(adversarial, "run", lambda log=print: res)
    assert main(["adversarial", "--out", str(Path(tmp_path) / "adv.json")]) == 1
