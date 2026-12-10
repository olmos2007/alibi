# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""PDF and DOCX inputs become line-based text that quotes can be grounded against."""
import zipfile

import pytest

from alibi.documents import UnreadableDocument, read_document
from alibi.extract import ground_quote

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def make_docx(path, body_xml):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {W}><w:body>{body_xml}</w:body></w:document>')


def p(text):
    return f"<w:p><w:r><w:t xml:space=\"preserve\">{text}</w:t></w:r></w:p>"


def make_pdf(path, lines):
    """Smallest valid PDF with a text layer: one page, Helvetica, one line per Tj."""
    ops = "BT /F1 11 Tf 14 TL 50 780 Td " + " ".join(f"({ln}) Tj T*" for ln in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(ops)} >>\nstream\n{ops}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)


def test_docx_paragraphs_and_table_rows(tmp_path):
    f = tmp_path / "memo.docx"
    make_docx(f, p("INTERNAL MEMO") + p("I left the office at about 16:00.")
              + "<w:tbl><w:tr><w:tc>" + p("12.03.2026") + "</w:tc><w:tc>" + p("USD 49,800.00")
              + "</w:tc></w:tr></w:tbl>")
    text = read_document(f)
    lines = text.splitlines()
    assert lines[0] == "INTERNAL MEMO"
    assert lines[2] == "12.03.2026\tUSD 49,800.00"
    assert ground_quote("I left the office at about 16:00.", lines) == (2, True)


def test_pdf_text_layer(tmp_path):
    f = tmp_path / "statement.pdf"
    make_pdf(f, ["BANK STATEMENT", "12.03.2026 10:05 9,000.00 KESTREL SUPPLY LLC"])
    lines = read_document(f).splitlines()
    assert "BANK STATEMENT" in lines[0]
    line, ok = ground_quote("9,000.00 KESTREL SUPPLY LLC", lines)
    assert ok and line == 2


def test_pdf_without_text_layer_is_rejected(tmp_path):
    f = tmp_path / "scan.pdf"
    make_pdf(f, [])
    with pytest.raises(UnreadableDocument, match="no text layer"):
        read_document(f)


def test_broken_docx_is_rejected(tmp_path):
    f = tmp_path / "broken.docx"
    f.write_bytes(b"not a zip")
    with pytest.raises(UnreadableDocument):
        read_document(f)


def test_text_files_are_read_unchanged(tmp_path):
    """Hashes of existing .txt case files must not change."""
    f = tmp_path / "a.txt"
    f.write_text("line one   \nline two\n", encoding="utf-8")
    assert read_document(f) == "line one   \nline two\n"


def test_llm_extraction_gets_the_converted_text_not_raw_bytes(tmp_path):
    """A .docx/.pdf must reach the model as text; reading it as UTF-8 would send zip/PDF bytes."""
    from alibi.extract import Registry, extract_document

    class Spy:
        prompt = ""

        def chat_json(self, system, user):
            Spy.prompt = user
            return {"events": []}

    f = tmp_path / "memo.docx"
    make_docx(f, p("I left the office at about 16:00."))
    extract_document(Spy(), f, Registry(), {"locations": []})
    assert "I left the office at about 16:00." in Spy.prompt and "word/document.xml" not in Spy.prompt


def test_one_list_of_formats_in_code_app_and_readme():
    """Audit B7: the reader, the upload widget and the README listed different formats."""
    from alibi.documents import SUFFIXES
    from alibi.pipeline import ROOT
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    arch = next(ln for ln in readme.splitlines() if ln.startswith("raw files ("))
    assert [s for s in SUFFIXES if s not in arch] == [], arch
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "type=[s[1:] for s in SUFFIXES]" in app       # the uploader takes the reader's list
