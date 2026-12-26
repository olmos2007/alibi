import pytest
from scripts.benchmark_investigations import generate_cases, score_cases, validate_cases


def test_fresh_synthetic_benchmark(tmp_path):
    cases = generate_cases(tmp_path, seed=10321, repetitions=2)
    result = score_cases(cases, tmp_path)
    assert result["cases"] == result["completed"] == result["exact_cases"] == 10
    assert result["confusion_completed"] == {"tp": 2, "fp": 0, "fn": 0}
    assert result["precision"] == result["recall"] == result["f1"] == 1.0


def test_failed_case_not_treated_as_negative(tmp_path):
    cases = generate_cases(tmp_path, seed=19, repetitions=1)
    bad = tmp_path / cases[1]["directory"] / "payment_a.csv"
    bad.write_text(bad.read_text().replace("BOOKED", "PENDING"))
    result = score_cases(cases, tmp_path)
    assert result["failed"] == 1 and result["exact_cases"] == 4
    assert result["precision"] is None and result["recall"] is None


def test_manifest_rejects_outside_folder(tmp_path):
    with pytest.raises(ValueError, match="outside"):
        validate_cases([{"id": "bad", "directory": "..", "expected": []}], tmp_path)
