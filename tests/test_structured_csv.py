"""New bytes -> deterministic parsing -> normalizer -> Relate -> R4 + source integrity."""
from copy import deepcopy
from pathlib import Path

import pytest

from alibi import graph, pipeline
from alibi.extract import normalise, Registry
from alibi.integrity import check
from alibi.rules import run_rules, write_findings
from alibi.structured_csv import ORIGIN, extract_payment_csv, looks_like_payment_csv

HEADER = "timestamp,from_account,to_account,amount,currency,status"
A, B, C, D = "AA01ABCD00012345", "BB02EFGH00054321", "CC03JKL000001234", "DD04MNO000043210"
ROW = f"2026-11-20T09:00:00+05:00,{A},{B},1234.56,USD,BOOKED"


@pytest.mark.parametrize("header,row", [
    (HEADER, ROW),
    ("статус;счёт получателя;дата и время;сумма;валюта;счёт отправителя",
     f"ПРОВЕДЕНО;{B};2026-11-20T09:00:00+05:00;1234,56;USD;{A}"),
    ("sana va vaqt\tjo'natuvchi hisobi\toluvchi hisobi\tsumma\tvalyuta\tholat",
     f"2026-11-20T09:00:00+05:00\t{A}\t{B}\t1234.56\tUSD\tO'TKAZILGAN"),
])
def test_exact_source_and_languages(header, row):
    text = header + "\n" + row
    raw = extract_payment_csv(text)
    [event] = raw["events"]
    assert event["quote"] == row
    assert event["from_account"] == "acct:" + A.lower()
    assert event["to_account"] == "acct:" + B.lower()
    assert event["amount"] == 1234.56
    [norm] = normalise(raw, "arbitrary", text, Registry())["events"]
    assert norm["line"] == 2 and norm["admissible"], norm
    assert norm["quote"] == row


@pytest.mark.parametrize("header,row", [
    (HEADER, ROW.replace("BOOKED", "PENDING")),
    (HEADER, ROW.replace("+05:00", "")),
    (HEADER, ROW.replace("1234.56", "1234")),
    (HEADER, ROW.replace("1234.56", "-1.00")),
    (HEADER, ROW.replace("USD", "XXX")),
    (HEADER, ROW.replace(B, A)),
    (HEADER, ROW + ",extra"),
    (HEADER, ROW + "\n" + ROW),
    (HEADER.replace("currency", "unknown"), ROW),
    (HEADER.replace("currency", "status"), ROW),
    (HEADER, ROW.replace(A, "??")),
    (HEADER, ROW.replace("1234.56", "99999999999999.99")),
    (HEADER, ROW.replace("BOOKED", '"BOOKED')),
])
def test_malformed_rejected(header, row):
    text = header + "\n" + row
    assert looks_like_payment_csv(Path("input.csv"), text)
    with pytest.raises(ValueError):
        extract_payment_csv(text)


@pytest.mark.parametrize("key,value", [
    ("amount", 999.99),
    ("from_account", "acct:" + C.lower()),
    ("to_account", "acct:" + A.lower()),
    ("currency", "EUR"),
    ("at", "2026-11-21T09:00:00+05:00"),
    ("basis", "testimony"),
    ("precision_min", 30),
    ("quote", "BOOKED"),
])
def test_neighbor_row_cannot_validate_changed_fields(key, value):
    second = f"2026-11-21T09:00:00+05:00,{C},{A},999.99,EUR,BOOKED"
    text = HEADER + "\n" + ROW + "\n" + second
    raw = extract_payment_csv(text)
    candidate = deepcopy(raw)
    candidate["events"][0][key] = value
    # Even if the injected value exists elsewhere in the same document, it is not on this row.
    result = normalise(candidate, "source", text, Registry())
    assert not result["events"][0]["admissible"]


@pytest.mark.parametrize("case,expect", [
    ("closed", 1), ("open", 0), ("currency", 0), ("chronology", 0), ("funding", 0),
])
def test_auto_fresh_end_to_end(tmp_path, monkeypatch, case, expect):
    data = tmp_path / "inputs"
    data.mkdir()
    rows = [
        ROW,
        f"2026-11-21T09:00:00+05:00,{B},{C},1200.00,USD,BOOKED",
        f"2026-11-22T09:00:00+05:00,{C},{A},1000.00,USD,BOOKED",
    ]
    if case == "open":
        rows[2] = rows[2].replace(A, D)
    if case == "currency":
        rows[2] = rows[2].replace("USD", "EUR")
    if case == "chronology":
        rows[2] = rows[2].replace("11-22", "11-19")
    if case == "funding":
        rows[2] = rows[2].replace("1000.00", "1400.00")
    for i, row in enumerate(rows):
        (data / f"export{i}.csv").write_text(HEADER + "\n" + row, encoding="utf-8")

    def forbidden(*args, **kwargs):
        pytest.fail("structured input used cache/reference/LLM")
    for name in ("LLM", "cached_extraction", "reference_for", "extract_document"):
        monkeypatch.setattr(pipeline, name, forbidden)
    dest = tmp_path / "new.rl"
    summary = pipeline.build(data, dest, source="auto", cache_dir=tmp_path / "cache")
    assert summary["documents"] == 3 and summary["quarantined"] == 0
    db = graph.connect(dest)
    try:
        with graph.transaction(db):
            found = run_rules(db)
            write_findings(db, found)
        assert len(found) == expect, found
        if found:
            assert found[0]["rule"] == "R4" and len(found[0]["evidence_docs"]) == 3
        assert check(db)["ok"], check(db)
        docs = graph.q(db, "MATCH (d:Document) RETURN d.extraction AS source")
        assert len(docs) == 3 and all(d["source"] == ORIGIN for d in docs)
        assert graph.q(db, "MATCH ()-[p:PAID]->() RETURN count(p) AS n")[0]["n"] == 3
    finally:
        db.close()


def test_invalid_declared_input_cannot_overwrite_case(tmp_path, monkeypatch):
    data = tmp_path / "inputs"
    data.mkdir()
    (data/"bad.csv").write_text(HEADER + "\n" + ROW.replace("BOOKED", "PENDING"), encoding="utf-8")
    dest = tmp_path / "existing.rl"
    dest.write_bytes(b"original")
    monkeypatch.setattr(pipeline, "extract_document", lambda *a: pytest.fail("fallback model"))
    with pytest.raises(ValueError):
        pipeline.build(data, dest, source="auto")
    assert dest.read_bytes() == b"original"


def test_unstated_participant_cannot_join_payment(tmp_path):
    text = HEADER + "\n" + ROW
    raw = extract_payment_csv(text)
    raw["entities"].append({"id": "person:booked", "name": "BOOKED", "type": "Person"})
    raw["events"][0]["participants"] = [{"id": "person:booked", "role": "payer"}]
    [event] = normalise(raw, "source", text, Registry())["events"]
    assert not event["admissible"]
    assert any("does not support participants" in why for why in event["quarantine"])


def test_guided_challenge_reads_mixed_formats(tmp_path):
    from alibi.judge import build_challenge, sample_documents
    files = sample_documents(True, 1200)
    first = files.pop("challenge_1.txt").decode().splitlines()[2]
    files["challenge_1.csv"] = (HEADER + "\n" + first.replace("|", ",") + "\n").encode()
    out, result = build_challenge(tmp_path, files)
    assert result == {"documents": 3, "events": 3, "findings": 1, "integrity": True}
    db = graph.connect(out, read_only=True)
    try:
        assert check(db)["ok"]
        rows = graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.extraction AS source")
        assert next(r for r in rows if r["id"] == "challenge_1")["source"] == ORIGIN
    finally:
        db.close()
