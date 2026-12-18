# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Read case documents as plain text, line by line, so quotes can be grounded to a line.

.txt/.md/.log/.csv/.tsv/.eml are read as UTF-8. .docx is read with the standard library (paragraphs and
table rows, cells separated by tabs). .pdf uses pypdf and needs a text layer: scanned images without
OCR are rejected with a clear error instead of producing an empty document.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

TEXT_SUFFIXES = (".txt", ".md", ".log", ".csv", ".tsv", ".eml")
SUFFIXES = TEXT_SUFFIXES + (".pdf", ".docx")

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class UnreadableDocument(RuntimeError):
    pass


def _docx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            root = ElementTree.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise UnreadableDocument(f"{path.name}: not a readable .docx ({e})") from e

    def para(p) -> str:
        out = []
        for node in p.iter():
            if node.tag == _W + "t":
                out.append(node.text or "")
            elif node.tag == _W + "tab":
                out.append("\t")
            elif node.tag in (_W + "br", _W + "cr"):
                out.append("\n")
        return "".join(out)

    lines = []
    body = root.find(_W + "body")
    for block in (body if body is not None else []):
        if block.tag == _W + "p":
            lines.append(para(block))
        elif block.tag == _W + "tbl":
            for row in block.iter(_W + "tr"):
                cells = [" ".join(para(p) for p in tc.iter(_W + "p")).strip() for tc in row.iter(_W + "tc")]
                lines.append("\t".join(cells))
    return "\n".join(lines)


def _pdf_text(path: Path) -> str:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as e:  # pragma: no cover
        raise UnreadableDocument("PDF support needs pypdf: pip install -r requirements.txt") from e
    try:
        reader = PdfReader(path)
        pages = [page.extract_text() or "" for page in reader.pages]
    except PdfReadError as e:
        raise UnreadableDocument(f"{path.name}: not a readable PDF ({e})") from e
    text = "\n".join(pages)
    if not text.strip():
        raise UnreadableDocument(f"{path.name}: PDF has no text layer (scanned?). Run OCR first; "
                                 "ALIBI does not guess text from images.")
    return text


def parser_for(path: Path) -> str:
    """Which reader turned the file into text, with its version where there is one."""
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        try:
            from importlib.metadata import version
            return f"pypdf {version('pypdf')}"
        except Exception:  # pragma: no cover
            return "pypdf"
    return "docx (standard library)" if suffix == ".docx" else "plain text (UTF-8)"


def read_document(path: Path) -> str:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".docx", ".pdf"):
        return path.read_text(encoding="utf-8", errors="replace")   # unchanged: document hashes stay stable
    text = _docx_text(path) if suffix == ".docx" else _pdf_text(path)
    # one line per line: normalise Windows/Mac line ends, drop trailing spaces
    return "\n".join(ln.rstrip() for ln in re.split(r"\r\n|\r|\n", text))
