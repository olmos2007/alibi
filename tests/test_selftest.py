# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Roadmap 1.4, 8.4 and 17.3: planted errors on genuine reference facts of the demo case.

The evaluator must not score a changed fact as the reference (a metric that rewards the error would
flatter a model); the validator, reading the source document, must hold the changed fact back while
admitting the unchanged one. `alibi selftest` writes the same results to reports/evaluator_self_tests.json."""
import json

import pytest

from alibi import selftest
from alibi.cli import main

RESULT = selftest.run()


@pytest.mark.parametrize("row", RESULT["evaluator"], ids=lambda r: r["case"])
def test_evaluator_scores_each_planted_error_as_expected(row):
    assert row["got"] == row["expected"], row


@pytest.mark.parametrize("row", RESULT["validator"], ids=lambda r: r["case"])
def test_validator_admits_the_genuine_fact_and_holds_back_the_changed_one(row):
    assert row["genuine_admitted"], row
    assert row["held"] and row["reasons"], row


def test_every_case_runs_and_the_summary_counts_them():
    assert len(RESULT["evaluator"]) == len(selftest.EVALUATOR_CASES)
    assert len(RESULT["validator"]) == len(selftest.VALIDATOR_CASES)
    assert RESULT["summary"]["all_ok"]


def test_cli_writes_the_report_and_exits_zero(tmp_path, capsys):
    out = tmp_path / "self_tests.json"
    assert main(["selftest", "--out", str(out)]) == 0
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["summary"]["all_ok"] and rep["evaluator"] and rep["validator"]
    assert "FAIL" not in capsys.readouterr().out


def test_cli_exits_non_zero_when_a_case_fails(tmp_path, monkeypatch):
    """A planted error the validator lets through must fail the command (and CI), not just the report."""
    cases = selftest.VALIDATOR_CASES + [("no change at all", selftest.PAYMENT, lambda e: None)]
    monkeypatch.setattr(selftest, "VALIDATOR_CASES", cases)
    assert main(["selftest", "--out", str(tmp_path / "x.json")]) == 1
