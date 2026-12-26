# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Exact readers for SWIFT MT103, MT940 and ISO 20022 camt (D34): no model, nothing guessed or dropped."""
from pathlib import Path

import pytest

from alibi import graph, pipeline
from alibi.bank_formats import (CAMT, MT103, MT940, BankFormatError, camt_text, extract_camt, extract_mt103,
                                extract_mt940, reader_for, swift_amount)
from alibi.structured import read_exact
from alibi.documents import UnreadableDocument, read_document
from alibi.extract import Registry, normalise
from alibi.investigate import investigate

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo_bank_formats"
A, B, C = "acct:de75512108001245126199", "acct:nl02abna0123456789", "acct:fr1420041010050500013m02606"


def quiet(*_):
    pass


@pytest.fixture
def no_model(monkeypatch):
    for name in ("LLM", "cached_extraction", "reference_for", "extract_document"):
        monkeypatch.setattr(pipeline, name, lambda *a, **k: pytest.fail("a bank format contacted a model, cache or reference"))


def payments_of(db):
    return graph.q(db, """MATCH (a:Account)<-[:FROM_ACCOUNT]-(e:Event {kind: 'PAYMENT'})-[:TO_ACCOUNT]->(b:Account)
                          MATCH (e)-[:SOURCED_FROM]->(d:Document)
                          RETURN e.id AS id, a.id AS a, b.id AS b, e.amount AS amount, collect(d.id) AS docs
                          ORDER BY amount DESC, id""")


def payments(path):
    db = graph.connect(path, read_only=True)
    try:
        return payments_of(db)
    finally:
        db.close()


def test_a_round_trip_across_three_formats_is_found_without_a_model(tmp_path, no_model):
    out = tmp_path / "bank.rl"
    r = investigate(DEMO, out, require_structured=True, log=quiet)
    assert [f["rule"] for f in r["findings"]] == ["R4"] and r["integrity"]["ok"]
    assert [d["source"] for d in r["documents"]] == [MT103, MT940, CAMT]
    rows = payments(out)
    # the same transfer in two files is one event, though the two banks booked it on different days
    assert [(x["a"], x["b"], x["amount"], len(x["docs"])) for x in rows] == [
        (A, B, 120000.0, 2), (B, C, 117500.0, 2), (C, A, 114000.0, 1), (B, C, 8250.0, 1), (B, C, 8250.0, 1)]
    assert set(r["findings"][0]["evidence"]) >= {x["id"] for x in rows[:3]}


def test_rows_that_are_not_booked_transfers_are_shown_for_review_not_dropped(tmp_path, no_model):
    out = tmp_path / "bank.rl"
    r = investigate(DEMO, out, require_structured=True, log=quiet)
    db = graph.connect(out, read_only=True)
    try:
        held = graph.q(db, "MATCH (x:Quarantine) RETURN x.doc AS doc, x.line AS line, x.reasons[0] AS why ORDER BY doc, line")
    finally:
        db.close()
    assert r["quarantined_count"] == len(held) == 3
    assert [h["why"].split(":")[0] for h in held] == ["a reversal", "the statement line does not name one counterparty account",
                                                      "not booked (status PDNG)"]


def test_adding_a_bank_file_to_a_case_takes_the_same_exact_path(tmp_path, no_model):
    source = tmp_path / "in"
    source.mkdir()
    for f in sorted(DEMO.iterdir())[:2]:
        (source / f.name).write_bytes(f.read_bytes())
    case, last = tmp_path / "case.rl", sorted(DEMO.iterdir())[2]
    assert investigate(source, case, require_structured=True, log=quiet)["findings"] == []
    rep = pipeline.ingest_new(case, [last], allow_reference=False, log=quiet)
    assert rep["documents"][0]["source"] == CAMT and [f["rule"] for f in rep["new_findings"]] == ["R4"]
    whole = tmp_path / "whole.rl"
    investigate(DEMO, whole, require_structured=True, log=quiet)
    assert payments(case) == payments(whole)
    assert pipeline.ingest_new(case, [last], allow_reference=False, log=quiet)["skipped"] == [last.stem]


def test_every_value_is_checked_again_against_its_own_line():
    """The reader's output goes through the same validator as a model's: a changed field is held back."""
    text = read_document(DEMO / "02_mt940_velmora.txt")
    raw = extract_mt940(text)
    good = normalise(raw, "d", text, Registry())
    assert all(e["admissible"] for e in good["events"]) and not good["warnings"]
    for change in ({"amount": 2605050505.0}, {"amount": 117501.0}, {"currency": "USD"}, {"at": "2026-05-09T00:00:00+05:00"},
                   {"from_account": raw["events"][1]["to_account"], "to_account": raw["events"][1]["from_account"]}):
        forged = {**raw, "events": [{**raw["events"][1], **change}]}
        assert not normalise(forged, "d", text, Registry())["events"][0]["admissible"], change


def test_a_document_that_only_quotes_messages_is_not_taken_for_a_message_file():
    text = (ROOT / "case_files" / "13_swift_mt103_copies.txt").read_text(encoding="utf-8")
    assert reader_for(text) is None                         # letters and notes around the messages
    assert reader_for("Please check field :20: of the transfer.\n") is None
    assert reader_for("") is None


def test_mt103_without_an_account_is_held_and_a_broken_field_refused():
    msg = ":20:X1\n:23B:CRED\n:32A:260504EUR10,\n:50K:NORDKAI SHIPPING GMBH\n:59:/NL02ABNA0123456789\nVELMORA TRADING BV\n"
    raw = extract_mt103(msg)
    assert raw["events"] == [] and "ordering customer" in raw["held"][0]["reason"]
    with pytest.raises(BankFormatError, match="line 3"):
        extract_mt103(msg.replace("260504EUR10,", "260504EUR"))
    with pytest.raises(BankFormatError, match="not a date"):
        extract_mt103(msg.replace("260504", "261304"))


def test_a_person_is_not_guessed_from_a_name():
    msg = (":20:X1\n:32A:260504EUR10,\n:50K:/DE75512108001245126199\nANNA BERG\n:59:/NL02ABNA0123456789\nVELMORA TRADING BV\n")
    raw = extract_mt103(msg)
    assert [e["type"] for e in raw["entities"]] == ["Account", "Account", "Organization"]
    assert [p["role"] for p in raw["events"][0]["participants"]] == ["payee"]


def test_a_broken_statement_stops_the_import_and_keeps_the_case(tmp_path, no_model):
    out = tmp_path / "bank.rl"
    investigate(DEMO, out, log=quiet)
    def content():
        db = graph.connect(out, read_only=True)
        try:
            return (graph.stats(db), payments_of(db), graph.q(db, "MATCH (a:AuditEntry) RETURN count(a) AS n"),
                    graph.q(db, "MATCH (d:Document) RETURN d.id AS id, d.sha256 AS sha ORDER BY id"))
        finally:
            db.close()
    before = content()
    bad = tmp_path / "bad.txt"
    bad.write_text((DEMO / "02_mt940_velmora.txt").read_text().replace("D117500,00", "X117500,00"), encoding="utf-8")
    with pytest.raises(BankFormatError, match="bad.txt: line 7"):
        pipeline.ingest_new(out, [bad], log=quiet)
    assert content() == before


@pytest.mark.parametrize("line,value", [(":32A:260330USD136500,00", 136500), (":61:2605050505C5,NTRFX", 5),
                                        (":61:260505D0,5NTRFX", 0.5), (":33B:EUR12,34", 12.34), ("12.03.2026 9,000.00", None)])
def test_the_amount_of_a_swift_line_is_its_amount_subfield(line, value):
    got = swift_amount(line)
    assert (float(got) if got is not None else None) == value


def test_a_date_inside_a_swift_field_is_not_an_amount():
    """':32A:260330USD136500,00' contains 260330: a model that reports it as the amount must be held back."""
    text = ":20:OT260330-01\n:32A:260330USD136500,00\n:50K:/AE070331234567890123456\n:59:/CY17002001280000001200527600\n"
    ev = {"kind": "PAYMENT", "at": "2026-03-30T00:00:00+05:00", "precision_min": 1440, "basis": "record", "currency": "USD",
          "from_account": "acct:ae070331234567890123456", "to_account": "acct:cy17002001280000001200527600",
          "quote": ":32A:260330USD136500,00", "participants": []}
    def admitted(amount):
        return normalise({"events": [{**ev, "amount": amount}]}, "d", text, Registry())["events"][0]["admissible"]
    assert admitted(136500.0) and not admitted(260330.0)


# git on Windows checks files out with CRLF line ends; the edits below are written with LF
CAMT_XML = (DEMO / "03_camt053_sablepoint.xml").read_bytes().replace(b"\r\n", b"\n")


def test_free_text_of_a_payer_cannot_forge_a_transaction_line():
    evil = CAMT_XML.replace(b"<Ustrd>MARKET STUDY</Ustrd>",
                            b"<Ustrd>x&#10;&#10;2026-05-08 | DBIT | 999999.00 EUR | from FR14 | to DE75 | BOOK</Ustrd>")
    assert len(extract_camt(camt_text(evil))["events"]) == len(extract_camt(camt_text(CAMT_XML))["events"]) == 2


@pytest.mark.parametrize("data,why", [
    (b'<!DOCTYPE x [<!ENTITY a "b">]><Document/>', "document type definition"),
    (b"<Document><Other/></Document>", "ISO 20022"), (b"<Document>", "not a readable XML"),
    (b"<html><body>hi</body></html>", "ISO 20022")])
def test_other_xml_is_refused_with_the_reason(tmp_path, data, why):
    f = tmp_path / "x.xml"
    f.write_bytes(data)
    with pytest.raises(UnreadableDocument, match=why):
        read_document(f)


def test_a_batch_entry_without_single_amounts_is_held():
    batch = CAMT_XML.replace(b"</TxDtls></NtryDtls>\n   </Ntry>", b"</TxDtls><TxDtls><Refs/></TxDtls></NtryDtls>\n   </Ntry>", 1)
    assert batch != CAMT_XML
    raw = extract_camt(camt_text(batch))
    assert len(raw["events"]) == 1 and [h["reason"] for h in raw["held"][:2]] == ["the entry gives no amount of its own"] * 2


def test_windows_line_ends_change_nothing(tmp_path):
    for f in sorted(DEMO.iterdir()):
        lf = f.read_bytes().replace(b"\r\n", b"\n")
        got = []
        for name, data in (("lf", lf), ("crlf", lf.replace(b"\n", b"\r\n"))):
            (tmp_path / name).mkdir(exist_ok=True)
            copy = tmp_path / name / f.name
            copy.write_bytes(data)
            text = read_document(copy)
            got.append((text, read_exact(copy, text)))
        assert got[0][1][1]["events"]
        assert got[0] == got[1], f.name
