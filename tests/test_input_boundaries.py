# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Untrusted input (D35): encoded email, oversized and disguised files, the cache key, pages of a PDF."""
import hashlib
import zipfile
from email.message import EmailMessage
from pathlib import Path

import pytest

from alibi import documents, graph
from alibi.agent import evidence_pack, pack_as_text
from alibi.documents import UnreadableDocument, page_of, page_starts, parser_for, read_document
from alibi.extract import PROMPT_SHA256, cached_extraction, save_raw_cache
from tests.test_documents import make_pdf

ROOT = Path(__file__).resolve().parent.parent
BODY = "Перевод 9 000,00 USD отправлен 12.03.2026 в 10:05.\nMalika Yusupova\n"


def email(**kw):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "Малика Юсупова <m@example.test>", "t@example.test", "Перевод по договору"
    m["Date"] = "Thu, 12 Mar 2026 10:06:00 +0500"
    m.set_content(BODY, **kw)
    return m


# --- email ---
@pytest.mark.parametrize("cte", ["base64", "quoted-printable"])
def test_an_encoded_email_is_read_as_the_text_a_person_sees(tmp_path, cte):
    f = tmp_path / "m.eml"
    f.write_bytes(email(cte=cte).as_bytes())
    text = read_document(f)
    assert "Перевод 9 000,00 USD отправлен 12.03.2026 в 10:05." in text.splitlines()
    assert "Subject: Перевод по договору" in text and "Малика Юсупова" in text and "=?utf-8" not in text


def test_a_plain_email_is_kept_as_it_is(tmp_path):
    """The text's hash identifies a document already in a case, so an email that needs no decoding must not change."""
    f, raw = tmp_path / "m.eml", "From: a@example.test\nSubject: transfer\n\nPaid 9,000.00 USD.\n"
    f.write_bytes(raw.replace("\n", "\r\n").encode())
    assert read_document(f) == raw


def test_an_attachment_is_named_but_its_content_is_not_credited_to_the_email(tmp_path):
    m = email()
    m.add_attachment(b"12.03.2026 77,777.00 USD", maintype="text", subtype="csv", filename="ledger.csv")
    inner = EmailMessage()
    inner["Subject"] = "forwarded"
    inner.set_content("Inner text 5,000.00 USD\n")
    m.add_attachment(inner)
    f = tmp_path / "m.eml"
    f.write_bytes(m.as_bytes())
    text = read_document(f)
    assert "[Attachment, not read: ledger.csv (text/csv, 24 bytes)]" in text and "77,777.00" not in text
    assert text.count("Inner text 5,000.00 USD") == 1 and "--- attached message ---" in text


def test_an_html_email_gives_its_visible_text(tmp_path):
    m = EmailMessage()
    m["Subject"] = "x"
    m.set_content("<html><head><style>p{}</style></head><body><p>Paid&nbsp;9,000.00 USD</p><script>steal()</script>"
                  "<table><tr><td>A</td><td>B</td></tr></table></body></html>", subtype="html")
    f = tmp_path / "m.eml"
    f.write_bytes(m.as_bytes())
    text = read_document(f)
    assert "9,000.00 USD" in text and "A\tB" in text and "steal" not in text and "p{}" not in text


# --- limits ---
def docx(path, xml):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", xml)


def test_an_archive_bomb_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(documents, "MAX_UNPACKED_BYTES", 1_000_000, raising=False)
    f = tmp_path / "bomb.docx"
    ns = documents._W[1:-1]
    docx(f, f'<w:document xmlns:w="{ns}"><w:body><w:p><w:r><w:t>{"A" * 3_000_000}</w:t></w:r></w:p></w:body></w:document>')
    assert f.stat().st_size < 20_000
    with pytest.raises(UnreadableDocument, match="archive bomb"):
        read_document(f)


def test_xml_with_a_dtd_is_refused(tmp_path):
    f = tmp_path / "x.docx"
    docx(f, '<!DOCTYPE d [<!ENTITY a "lol">]><d>&a;</d>')
    with pytest.raises(UnreadableDocument, match="document type definition"):
        read_document(f)


@pytest.mark.parametrize("name,data,why", [
    ("a.txt", b"%PDF-1.7\n...", "a PDF"), ("a.csv", b"PK\x03\x04" + b"x" * 40, "a ZIP"), ("a.txt", b"\xd0\xcf\x11\xe0data", "old Office"),
    ("a.txt", b"MZ\x90\x00\x03\x00", "a program"), ("a.log", b"text\x00\x01\x02", "binary"), ("a.pdf", b"PK\x03\x04zip", "a ZIP")])
def test_a_file_that_is_not_what_its_name_says_is_refused(tmp_path, name, data, why):
    f = tmp_path / name
    f.write_bytes(data)
    with pytest.raises(UnreadableDocument, match=why):
        read_document(f)


def test_size_limits_name_the_file_and_the_limit(tmp_path, monkeypatch):
    f = tmp_path / "big.txt"
    f.write_text("x" * 2_000_000)
    monkeypatch.setattr(documents, "MAX_FILE_BYTES", 1_000_000, raising=False)
    with pytest.raises(UnreadableDocument, match=r"big.txt: 2 MB is over the 1 MB limit"):
        read_document(f)
    pdf = tmp_path / "p.pdf"
    make_pdf(pdf, ["one"])
    monkeypatch.setattr(documents, "MAX_PDF_PAGES", 0, raising=False)
    with pytest.raises(UnreadableDocument, match="over the limit of 0"):
        read_document(pdf)


@pytest.mark.parametrize("encoding,label", [("cp1251", "Windows-1251"), ("utf-16", "UTF-16"), ("utf-8", "UTF-8")])
def test_cyrillic_exports_are_read_in_their_encoding(tmp_path, encoding, label):
    f = tmp_path / "s.txt"
    f.write_bytes(BODY.encode(encoding))
    assert read_document(f) == BODY and label in parser_for(f)


def test_the_bundled_documents_read_exactly_as_before():
    """Their hashes tie stored extractions and existing cases to them."""
    for f in sorted((ROOT / "case_files").iterdir()):
        if f.suffix in (".txt", ".md", ".log", ".csv", ".eml"):
            assert read_document(f) == f.read_text(encoding="utf-8", errors="replace"), f.name


# --- the cache key ---
def test_an_extraction_made_with_other_instructions_or_by_another_model_is_outdated(tmp_path):
    def status(meta, model=None):
        save_raw_cache(tmp_path, "d", {"events": []}, "text", meta)
        return cached_extraction(tmp_path, "d", "text", *([model] if model else []))[1]
    now = {"model": "m1", "prompt_sha256": PROMPT_SHA256}
    assert status(now) == status(now, "m1") == "verified"
    assert status({**now, "prompt_sha256": "0" * 64}) == "outdated"
    assert status(now, "m2") == "outdated"


# --- pages ---
def test_evidence_from_a_pdf_names_its_page(tmp_path):
    from pypdf import PdfReader, PdfWriter
    parts = []
    for i, lines in enumerate((["FIRST PAGE", "nothing here"], ["SECOND PAGE", "12.03.2026 10:05 9,000.00 KESTREL SUPPLY LLC"])):
        make_pdf(tmp_path / f"{i}.pdf", lines)
        parts.append(PdfReader(tmp_path / f"{i}.pdf"))
    w = PdfWriter()
    for r in parts:
        w.add_page(r.pages[0])
    f = tmp_path / "two.pdf"
    with open(f, "wb") as fh:
        w.write(fh)
    text, starts = read_document(f), page_starts(f)
    line = next(i for i, ln in enumerate(text.splitlines(), 1) if "KESTREL" in ln)
    assert len(starts) == 2 and page_of(line, starts) == 2 and page_of(1, starts) == 1
    assert page_starts(ROOT / "README.md") is None and page_of(3, None) is None


def test_the_page_reaches_the_evidence_pack(tmp_path):
    from alibi.investigate import investigate
    out = tmp_path / "c.rl"
    r = investigate(ROOT / "demo_bank_formats", out, require_structured=True, log=lambda *a: None)
    db = graph.connect(out)
    try:
        doc = r["documents"][1]["id"]
        db.execute("MATCH (d:Document {id: $id}) SET d.page_starts = $s", {"id": doc, "s": [1, 8, 30]})
        pack = evidence_pack(db, r["findings"][0])
    finally:
        db.close()
    pages = {(s["doc"], s["line"]): s.get("page") for e in pack for s in e["sources"]}
    assert {p for (d, _), p in pages.items() if d == doc} == {1, 2} or {p for (d, _), p in pages.items() if d == doc} == {1, 2, 3}
    assert all(p is None for (d, _), p in pages.items() if d != doc)
    assert "(page 1)" in pack_as_text(r["findings"][0], pack)
