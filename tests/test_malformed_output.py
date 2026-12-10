# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Model output of any shape costs the malformed field, never the build.

Found in GitHub Actions run 47740913079: llama3.1:8b wrote an event participant as a plain string,
normalise() raised AttributeError, and `alibi build` stopped after the first of 30 documents (the job
still reported success). A fuzzer then found 15 more crash sites of the same kind in normalise(), and
four more in the graph writer and the rules: a relation without ends, year 9999, the offset +23:59 and a
precision of 10**13 minutes (date arithmetic overflows), and an approval limit written '50_000' (Python
reads it, the graph's toFloat() does not)."""
import copy
import json
import random

import pytest

from alibi import graph
from alibi.documents import read_document
from alibi.evaluate import _schema
from alibi.extract import Registry, normalise, parse_dt, validate_normalised
from alibi.pipeline import ROOT, build, load_gazetteer, seed_registry
from alibi.rules import run_rules, write_findings

GT = {k: v for k, v in json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8")).items()
      if not k.startswith("_") and isinstance(v, dict)}
FILES = {d: next((ROOT / "case_files").glob(d + ".*")) for d in GT}
TEXTS = {d: read_document(f) for d, f in FILES.items()}
GAZ = load_gazetteer()


def registry() -> Registry:
    r = Registry()
    seed_registry(r, GAZ)
    for raw in GT.values():
        for e in raw.get("entities", []):
            r.add(e)
    return r


def test_a_participant_written_as_a_string_is_dropped_and_counted_as_a_schema_problem():
    doc = "14_erp_payment_run_approvals"
    raw = copy.deepcopy(GT[doc])
    ev = next(e for e in raw["events"] if e.get("participants"))
    ev["participants"] = ["person:rustam_aliev"] + ev["participants"]          # what llama3.1:8b wrote
    norm = normalise(raw, doc, TEXTS[doc], registry())
    validate_normalised(norm)
    assert norm["events"] == normalise(copy.deepcopy(GT[doc]), doc, TEXTS[doc], registry())["events"]
    assert [w for w in norm["warnings"] if "wrong type" in w] == [
        "events[0].participants[0] has the wrong type (str, expected object with a text id), ignored"]
    assert _schema([doc], {doc: norm})["problems"] == {"wrong_field_type": 1}


SHAPES = [None, "", "x", "person:rustam_aliev", 0, -3, 1.5, True, [], ["x"], [1, 2], [None], [{"id": 5}],
          [{"id": "person:x", "role": 7}], {}, {"id": 1}, {"a": [1]}, [[]], float("nan"), float("inf"), 10 ** 30,
          "12,000.00", "YYYY-MM-DD", {"relation": 5, "target": ["x"]}, {"relation": "OWNS", "target": {"id": "x"}}]
FIELDS = {"entities": ["id", "type", "name", "aliases", "props"],
          "relations": ["type", "from", "to", "props", "quote"],
          "events": ["kind", "at", "end_at", "precision_min", "location", "basis", "claimant", "topic", "summary",
                     "participants", "devices", "file", "contract", "amount", "currency", "from_account",
                     "to_account", "denies", "quote"]}


def mutate(rng: random.Random, raw: dict) -> dict:
    """Give one to three fields, list items or properties a value of another shape."""
    for _ in range(rng.randint(1, 3)):
        if rng.random() < 0.05:
            raw[rng.choice(["entities", "relations", "events", "doc_type", "title"])] = copy.deepcopy(rng.choice(SHAPES))
            continue
        key = rng.choice(list(FIELDS))
        items = [x for x in raw.get(key) or [] if isinstance(x, dict)] if isinstance(raw.get(key), list) else []
        if not items:
            continue
        item = rng.choice(items)
        nested = [f for f in ("participants", "devices", "aliases") if isinstance(item.get(f), list) and item[f]]
        if nested and rng.random() < 0.3:
            f = rng.choice(nested)
            item[f][rng.randrange(len(item[f]))] = copy.deepcopy(rng.choice(SHAPES))
        elif isinstance(item.get("props"), dict) and rng.random() < 0.2:
            item["props"][rng.choice(["registered_on", "approval_limit_usd", "login"])] = copy.deepcopy(rng.choice(SHAPES))
        else:
            item[rng.choice(FIELDS[key])] = copy.deepcopy(rng.choice(SHAPES))
    return raw


def test_no_shape_of_model_output_crashes_the_normaliser():
    rng = random.Random(20261207)
    for _ in range(300):
        doc = rng.choice(sorted(GT))
        norm = normalise(mutate(rng, copy.deepcopy(GT[doc])), doc, TEXTS[doc], registry())
        validate_normalised(norm)
        json.dumps(norm, allow_nan=False)                      # what reaches the graph is plain, finite JSON


@pytest.mark.parametrize("value", ["2026-02-30", "2026-02-30T10:00:00+05:00", "9999-12-31", "0001-01-01T00:00:00+00:00",
                                   "2026-03-12T10:00:00+23:59", "2026-03-12T10:00:00-13:00"])
def test_a_time_the_graph_cannot_hold_is_not_a_time(value):
    assert parse_dt(value) == (None, None)


def test_real_times_still_parse():
    assert parse_dt("2026-03-12") == ("2026-03-12T12:00:00+05:00", 720)
    assert parse_dt("2026-03-12T10:00:00+14:00") == ("2026-03-12T10:00:00+14:00", None)
    assert parse_dt("2026-03-12T10:00:00-12:00") == ("2026-03-12T10:00:00-12:00", None)
    assert parse_dt("2026-03-12 10:00Z") == ("2026-03-12T10:00:00+00:00", None)


def test_values_the_graph_cannot_store_stop_neither_the_build_nor_the_rules(tmp_path):
    org, log = "03_org_chart_delegation_of_authority", "16_access_control_log_HQ_2026-03-12"
    case, cache = tmp_path / "case_files", tmp_path / "cache"
    case.mkdir()
    cache.mkdir()
    a, b = copy.deepcopy(GT[org]), copy.deepcopy(GT[log])
    a["relations"][0]["from"] = None                                        # a relation without ends
    aliev = next(e for e in a["entities"] if e["id"] == "person:rustam_aliev")
    aliev["props"]["approval_limit_usd"] = "50_000"                         # float() reads it, toFloat() does not
    b["events"][0]["at"] = "9999-12-31T23:59:59+14:00"
    b["events"][1]["end_at"] = "2026-03-12T10:00:00+23:59"
    b["events"][2]["precision_min"] = 10 ** 13
    for doc, raw in ((org, a), (log, b)):
        (case / FILES[doc].name).write_bytes(FILES[doc].read_bytes())
        (cache / f"{doc}.json").write_text(json.dumps(raw), encoding="utf-8")
    out = tmp_path / "case.rl"
    build(case, out, source="cache", cache_dir=cache, log=lambda *a: None)
    db = graph.connect(out)
    try:
        write_findings(db, run_rules(db))
        assert graph.q(db, "MATCH (p:Person {id: 'person:rustam_aliev'}) RETURN p.approval_limit_usd AS v")[0]["v"] == 50000.0
        assert graph.q(db, "MATCH (e:Event) WHERE e.at.year > 2100 OR e.precision_min > 525600 RETURN count(e) AS n")[0]["n"] == 0
        read = graph.q(db, "MATCH (e:Event) WHERE NOT e.derived RETURN count(e) AS n")[0]["n"]
        assert read == len(GT[log]["events"]) - 1                          # all but the year-9999 one
    finally:
        db.close()


@pytest.mark.parametrize("props", [{}, {"kind": ""}, {"kind": 5}, {"kind": ["sister-in-law"]}],
                         ids=["no kind", "empty kind", "number", "list"])
def test_a_family_tie_whose_kind_is_not_stated_still_gives_the_conflict_of_interest_finding(tmp_path, props):
    """Every model run so far wrote RELATED_TO without a kind: the output schema does not ask for one.
    R6 then raised IndexError (found by the fuzzer after N5), and a kind written as a number or a list
    raised AttributeError. One rule's crash stops every rule, in `alibi eval` and in the app's upload."""
    docs = ["05_hr_emergency_contacts_export", "08_state_register_extract_kestrel", "14_erp_payment_run_approvals"]
    case, cache = tmp_path / "case_files", tmp_path / "cache"
    case.mkdir()
    cache.mkdir()
    for doc in docs:
        raw = copy.deepcopy(GT[doc])
        for r in raw["relations"]:
            if r["type"] == "RELATED_TO":
                r["props"] = copy.deepcopy(props)
        (case / FILES[doc].name).write_bytes(FILES[doc].read_bytes())
        (cache / f"{doc}.json").write_text(json.dumps(raw), encoding="utf-8")
    build(case, tmp_path / "case.rl", source="cache", cache_dir=cache, log=lambda *a: None)
    db = graph.connect(tmp_path / "case.rl")
    try:
        r6 = [f for f in run_rules(db) if f["rule"] == "R6"]
    finally:
        db.close()
    assert [f["title"] for f in r6] == [
        "Rustam Aliev approved USD 149,200 to Kestrel Supply LLC, run by a relative of the approver"]
    assert ("Malika Yusupova is recorded as director and owner of Kestrel Supply LLC (08_state_register_extract_kestrel) "
            "and as related to Rustam Aliev, kind of tie not stated (05_hr_emergency_contacts_export).") in r6[0]["explanation"]
    assert r6[0]["facts"]["relationship"] == []
