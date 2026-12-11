import json
from pathlib import Path

import pytest

from alibi.case_diff import compare, exclude_sources, simulate
from alibi.judge import build_challenge, sample_documents
from alibi.legal_review import review


def test_diff_and_what_if(tmp_path):
    closed = sample_documents(True, 1000)
    opened = sample_documents(False, 1000)
    outcome = simulate(tmp_path, closed, opened)
    assert outcome["scope"] == "hypothetical"
    assert any(n["type"] == "Finding" and n["change"] == "removed" for n in outcome["nodes"])
    assert any(e["relation"] == "PAID" and e["change"] == "added" for e in outcome["edges"])
    document = next(n for n in outcome["nodes"] if n["type"] == "Document" and "text" in n["fields"])
    assert any(line.startswith("-2026") for line in document["fields"]["text"]["unified_diff"])
    assert list(tmp_path.iterdir()) == []
    same = simulate(tmp_path, closed, closed)
    assert same["edges"] == [] and same["nodes"] == []


def test_withdrawal_and_isolation(tmp_path):
    path, _ = build_challenge(tmp_path, sample_documents(True, 1000))
    original = path.read_bytes()
    assert compare(path, path) == {"nodes":[], "edges":[]}
    changes = exclude_sources(original, ["challenge_3"])
    assert any(n["type"] == "Document" and n["change"] == "removed" for n in changes["nodes"])
    assert any(n["type"] == "Finding" and n["change"] == "removed" for n in changes["nodes"])
    with pytest.raises(ValueError, match="Unknown document"):
        exclude_sources(original, ["missing"])
    assert original == path.read_bytes()


def test_contract_review():
    common = dict(mandate="P1", issuer="A", signer="S", currency="USD")
    mandate = dict(kind="authority", start="2020-01-01", end="2024-01-01", limit="99.99", **common)
    contract = dict(kind="contract", deal="D", counterparty="B", signed="2024-01-02", amount="100", **common)
    clause = dict(kind="clause", deal="D", clause="fee", scope="2024", value="10")
    control = dict(kind="control", party="A", controller="C", start="2020-01-01", end="2025-01-01")
    rows = [mandate, contract, clause, dict(clause,value="20"), control, dict(control,party="B")]
    def evaluate(records):
        return review({"packet.txt":"\n".join("LEGAL " + json.dumps(r) for r in records)})
    result = evaluate(rows)
    assert len({r["reason"] for r in result["leads"]}) == 4
    assert all(e["line"] and e["quote"] for r in result["leads"] for e in r["evidence"])
    clean = dict(contract, signed=mandate["end"], amount=mandate["limit"])
    assert evaluate([clean, mandate, clause])["leads"] == []
    assert evaluate([contract])["gaps"]
    assert evaluate([dict(clean,currency="EUR"),mandate])["gaps"]
    assert not evaluate([clause, dict(clause,scope="2025",value="20")])["leads"]
    with pytest.raises(ValueError):
        evaluate([dict(contract, signed="2024-02-31")])
    assert review({"source.txt":"ordinary text"})["gaps"]
    assert review({"source.txt":"signed agreement"}, [
        {"document":"source.txt","line":1,"fact":contract}])["reviewed_facts"] == 1


def test_russian_contract_sources_and_partial_coverage():
    docs = {
        "mandate.txt":"Доверенность P1: A уполномочивает S с 2025-01-01 по 2026-01-01, лимит 99,99 USD.",
        "contract.txt":"Договор D: A и B, подписал S по доверенности P1 от имени первой стороны 2026-01-02, сумма 100 USD.\nПриложение требует ручной проверки.",
        "a.txt":"Договор D, пункт 3, период Q1: 15 дней.",
        "b.txt":"Договор D, пункт 3, период Q1: 30 дней.",
        "owners.txt":"Контролирующее лицо A: X, с 2025-01-01 по 2027-01-01.\nКонтролирующее лицо B: X, с 2025-01-01 по 2027-01-01.",
    }
    result = review(docs)
    assert result["reviewed_facts"] == 6
    assert len(result["leads"]) == 4
    assert {"reason":"unreviewed source lines", "document":"contract.txt", "lines":[2]} in result["gaps"]
