# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""The evaluator's counting (D36): order must not change a score, and nothing measured is not zero."""
import itertools

import pytest

from alibi.evaluate import _abstention, _admission, _field_accuracy, _match, _score_events, write_readme
from alibi.expected import score
from alibi.scoring import maximum_matching, prf, ratio, shown, wilson


def pay(minute, people=("person:a",), amount=100.0):
    return {"kind": "PAYMENT", "at": f"2026-03-12T10:{minute:02d}:00+05:00", "basis": "record", "claimant": None,
            "participants": [{"id": p, "role": "payer"} for p in people], "amount": amount, "currency": "USD",
            "from_account": None, "to_account": None, "location": None, "devices": [], "file": None, "contract": None,
            "admissible": True, "grounded": True}


def test_the_order_of_events_does_not_change_the_score():
    """Two transfers three minutes apart, two predictions: the middle one fits both references. Taking the
    first fit gave 1 of 2 in one order and 2 of 2 in the other."""
    ref, pred = [pay(1), pay(4)], [pay(2), pay(0)]
    assert _match(ref[0], pred[0]) and _match(ref[1], pred[0]) and _match(ref[0], pred[1]) and not _match(ref[1], pred[1])
    for r, p in itertools.product(itertools.permutations(ref), itertools.permutations(pred)):
        s = _score_events(["d"], {"d": {"events": list(r)}}, {"d": {"events": list(p)}}, strict=True)
        assert (s["tp"], s["fp"], s["fn"], s["ambiguous"]) == (2, 0, 0, 1)


def test_field_scores_do_not_swap_two_events_of_one_minute():
    ref = [pay(1, amount=5.0), pay(1, amount=7.0)]
    for pred in (ref, ref[::-1]):
        f = _field_accuracy(["d"], {"d": {"events": ref}}, {"d": {"events": list(pred)}})["fields"]["amount"]
        assert (f["correct"], f["wrong"], f["accuracy"]) == (2, 0, 1.0)


def test_matching_is_as_large_as_brute_force_finds():
    import random
    rnd = random.Random(7)
    for _ in range(300):
        n, m = rnd.randint(0, 5), rnd.randint(0, 5)
        opts = {i: [j for j in range(m) if rnd.random() < 0.4] for i in range(n)}
        got = maximum_matching(opts, opts.get)
        assert all(j in opts[i] for i, j in got.items()) and len(set(got.values())) == len(got)
        def best(i, free):
            return 0 if i == n else max([best(i + 1, free)] + [1 + best(i + 1, free - {j}) for j in opts[i] if j in free])
        assert len(got) == best(0, frozenset(range(m)))


def test_nothing_measured_is_null_not_zero():
    empty = {"d": {"events": []}}
    s = _score_events(["d"], empty, empty, strict=False)
    assert s["precision"] is None and s["recall"] is None and s["f1"] is None and s["recall_ci95"] is None
    only_ref = _score_events(["d"], {"d": {"events": [pay(1)]}}, empty, strict=False)
    assert only_ref["precision"] is None and only_ref["recall"] == 0.0 and only_ref["f1"] == 0.0
    assert _admission(["d"], empty, {"d": {}})["wrong_held"] is None
    assert _abstention([], {}, {}, [])["rate"] is None
    assert score([], [])["recall"] is None and score([], [("R3", None, (), ())])["precision"] is None
    assert ratio(0, 5) == 0.0 and shown(None) == "n/a"


@pytest.mark.parametrize("hits,of,interval", [(0, 16, [0.0, 0.194]), (1, 16, [0.011, 0.283]), (16, 16, [0.806, 1.0]),
                                              (19, 99, [0.127, 0.280])])
def test_wilson_interval(hits, of, interval):
    assert wilson(hits, of) == pytest.approx(interval, abs=0.0015)


def test_findings_are_counted_per_rule():
    def f(i, rule, doc):
        return {"id": i, "rule": rule, "title": i, "subjects": [], "facts": {}, "evidence_docs": [doc]}
    exp = [("R3", None, (), ("07",)), ("R3", None, (), ("09",)), ("R10", None, (), ("01",))]
    s = score([f("a", "R3", "07_x"), f("b", "R3", "07_y"), f("c", "R4", "01_z")], exp)
    assert list(s["per_rule"]) == ["R3", "R4", "R10"]
    assert s["per_rule"]["R3"] == {"planted": 2, "found": 1, "missed": 1, "false_positives": 1, "precision": 0.5, "recall": 0.5}
    assert s["per_rule"]["R4"]["recall"] is None and s["per_rule"]["R10"]["precision"] is None
    assert (s["found"], s["false_positives"], s["false_negatives"]) == (1, 2, 2) and prf(1, 2, 2)["f1"] == s["f1"]


def test_a_score_that_was_not_measured_prints_as_not_available(tmp_path):
    readme = tmp_path / "README.md"
    readme.write_text("<!-- EVAL:START -->\n<!-- EVAL:END -->\n<!-- EVAL-CHECKS:START -->\n<!-- EVAL-CHECKS:END -->\n")
    none = {**prf(0, 0, 0), "tp": 0, "fp": 0, "fn": 0, "ungrounded": 0, "quote_support_rate": None}
    write_readme({"events": none, "events_strict": none, "schema": {"valid_documents": 0, "documents": 0},
                  "admission": dict.fromkeys(("admitted_correct", "admitted_wrong", "held_correct", "held_wrong"), 0),
                  "abstention": {"documents_with_no_events": 0, "documents_with_reference_events": 0},
                  "findings": {**prf(0, 0, 0), "found": None, "planted": 16, "false_positives_per_100_documents": None}},
                 "m", readme)
    assert readme.read_text().count("n/a / n/a / n/a") == 3 and "not run/16" in readme.read_text()
