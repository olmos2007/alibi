# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Read case documents as plain text, line by line, so quotes can be grounded to a line.

.txt/.md/.log/.csv/.tsv are read as UTF-8 (UTF-16 with a byte order mark and Windows-1251 Cyrillic are
recognised). .eml is decoded: encoded headers, base64 and quoted-printable bodies become readable text;
an email that needs no decoding is kept as it is. .docx is read with the standard library (paragraphs
and table rows, cells separated by tabs). .pdf uses pypdf and needs a text layer: scanned images without
OCR are rejected with a clear error instead of producing an empty document. .xml is read only as an ISO
20022 bank statement (bank_formats.camt_text).

Every input is untrusted. Size, page count and unpacked size are limited before the content is read
into memory, and a file whose content is not what its name says is refused (decision D35).
"""
from __future__ import annotations

import re
import zipfile
from email import message_from_bytes, policy
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

TEXT_SUFFIXES = (".txt", ".md", ".log", ".csv", ".tsv", ".eml")
SUFFIXES = TEXT_SUFFIXES + (".pdf", ".docx", ".xml")

MAX_FILE_BYTES = 50_000_000         # one source document on disk
MAX_UNPACKED_BYTES = 50_000_000     # the text part of a .docx after unpacking
MAX_TEXT_CHARS = 20_000_000         # text of one document
MAX_PDF_PAGES = 3_000

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MAGIC = ((b"%PDF-", ".pdf", "a PDF"), (b"PK\x03\x04", ".docx", "a ZIP or Office file"),
          (b"\xd0\xcf\x11\xe0", None, "an old Office file (.doc/.xls)"), (b"\x89PNG", None, "an image"),
          (b"\xff\xd8\xff", None, "an image"), (b"MZ", None, "a program"))


class UnreadableDocument(RuntimeError):
    pass


def _read_limited(path: Path) -> bytes:
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise UnreadableDocument(f"{path.name}: {size / 1e6:.0f} MB is over the {MAX_FILE_BYTES // 10**6} MB limit "
                                 "for one document; split it")
    data = path.read_bytes()
    suffix = path.suffix.lower()
    for magic, own, what in _MAGIC:
        # 'MZ' alone could start a text; a program has zero bytes right after it
        if data.startswith(magic) and suffix != own and (magic != b"MZ" or b"\x00" in data[:64]):
            raise UnreadableDocument(f"{path.name}: the content is {what}, not {suffix}; nothing was read from it")
    return data


def _decode(data: bytes, name: str) -> tuple[str, str]:
    """(text, encoding). UTF-8 is read as before, so document hashes stay stable."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return data.decode("utf-16"), "UTF-16"
        except UnicodeDecodeError as e:
            raise UnreadableDocument(f"{name}: broken UTF-16 text ({e})") from e
    if b"\x00" in data:
        raise UnreadableDocument(f"{name}: the content is binary, not text; nothing was read from it")
    try:
        return data.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        pass
    # Russian and Uzbek Cyrillic exports of older Windows programs. Accepted only when the bytes outside
    # ASCII read as Cyrillic words; anything else keeps the visible replacement marks it always had.
    try:
        text = data.decode("cp1251")
        other = [c for c in text if ord(c) > 127]
        if sum("\u0400" <= c <= "\u04ff" for c in other) >= 0.8 * len(other) and re.search(r"[\u0430-\u044f]{3}", text):
            return text, "Windows-1251"
    except UnicodeDecodeError:
        pass
    return data.decode("utf-8", errors="replace"), "UTF-8, damaged"


class _Html(HTMLParser):
    BREAKS = {"p", "br", "div", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote", "hr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ("script", "style", "head")
        self.out.append("\n" if tag in self.BREAKS else "\t" if tag in ("td", "th") else "")

    def handle_endtag(self, tag):
        self.skip -= tag in ("script", "style", "head") and self.skip > 0
        if tag in self.BREAKS:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(re.sub(r"\s+", " ", data))


def _html_text(html: str) -> str:
    parser = _Html()
    parser.feed(html)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(ln.strip() for ln in "".join(parser.out).split("\n"))).strip()


def _email_text(data: bytes, name: str) -> str:
    """Decoded headers, the text of the message and the names of its attachments. An attachment is a
    document of its own: it is named here, not read, so its facts are never credited to the email."""
    plain = _decode(data, name)[0].replace("\r\n", "\n")
    try:
        msg = message_from_bytes(data, policy=policy.default)
        encoded = (msg.is_multipart() or "=?" in plain.partition("\n\n")[0] or msg.get_content_type() == "text/html"
                   or str(msg.get("Content-Transfer-Encoding", "")).strip().lower() in ("base64", "quoted-printable"))
        if not msg.keys() or not encoded:
            return plain
        lines: list[str] = []

        def write(part, depth=0):
            if depth > 10:
                raise UnreadableDocument(f"{name}: messages nested more than 10 deep")
            lines.extend(f"{k}: {re.sub(r'[\r\n]+[ \t]*', ' ', str(v))}" for k, v in part.items())
            lines.append("")
            bodies = [p for p in part.walk() if not p.is_multipart()] if part.is_multipart() else [part]
            inner = [p for p in part.walk() if p.get_content_type() == "message/rfc822"] if part.is_multipart() else []
            inside = {id(x) for m in inner for x in m.walk()}
            has_plain = any(p.get_content_type() == "text/plain" and not p.get_filename() for p in bodies if id(p) not in inside)
            for p in bodies:
                if id(p) in inside:
                    continue
                kind, filename = p.get_content_type(), p.get_filename()
                if filename or not kind.startswith("text/"):
                    size = len(p.get_payload(decode=True) or b"")
                    lines.append(f"[Attachment, not read: {filename or 'unnamed'} ({kind}, {size} bytes)]")
                elif kind == "text/plain" or not has_plain:
                    try:
                        body = p.get_content()
                    except (LookupError, UnicodeError):          # unknown or false charset
                        body = _decode(p.get_payload(decode=True) or b"", name)[0]
                    lines.extend([_html_text(body) if kind == "text/html" else body.rstrip(), ""])
            for m in inner:
                for sub in m.get_payload():
                    lines.append("--- attached message ---")
                    write(sub, depth + 1)
        write(msg)
        return "\n".join(lines).rstrip() + "\n"
    except UnreadableDocument:
        raise
    except Exception as e:      # the standard library's parser raises many kinds of errors on hostile input
        raise UnreadableDocument(f"{name}: not a readable email ({type(e).__name__}: {e})") from e


def _docx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as z, z.open("word/document.xml") as part:
            data = part.read(MAX_UNPACKED_BYTES + 1)        # the size a ZIP declares is not trusted
        if len(data) > MAX_UNPACKED_BYTES:
            raise UnreadableDocument(f"{path.name}: its text unpacks to more than {MAX_UNPACKED_BYTES // 10**6} MB; "
                                     "refused as a possible archive bomb")
        if b"<!DOCTYPE" in data[:4096].upper():
            raise UnreadableDocument(f"{path.name}: XML with a document type definition is not accepted")
        root = ElementTree.fromstring(data)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, NotImplementedError, RuntimeError) as e:
        if isinstance(e, UnreadableDocument):
            raise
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


def _pdf_pages(path: Path) -> list[str]:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError as e:  # pragma: no cover
        raise UnreadableDocument("PDF support needs pypdf: pip install -r requirements.txt") from e
    try:
        reader = PdfReader(path)
        if len(reader.pages) > MAX_PDF_PAGES:
            raise UnreadableDocument(f"{path.name}: {len(reader.pages)} pages are over the limit of {MAX_PDF_PAGES}; split it")
        pages, size = [], 0
        for page in reader.pages:
            pages.append(_clean_lines(page.extract_text() or ""))
            size += len(pages[-1])
            _check_length(size, path.name)
    except PyPdfError as e:
        raise UnreadableDocument(f"{path.name}: not a readable PDF ({e})") from e
    if not "".join(pages).strip():
        raise UnreadableDocument(f"{path.name}: PDF has no text layer (scanned?). Run OCR first; "
                                 "ALIBI does not guess text from images.")
    return pages


def _clean_lines(text: str) -> str:
    """One line per line: normalise Windows/Mac line ends, drop trailing spaces."""
    return "\n".join(ln.rstrip() for ln in re.split(r"\r\n|\r|\n", text))


def _check_length(chars: int, name: str) -> None:
    if chars > MAX_TEXT_CHARS:
        raise UnreadableDocument(f"{name}: more than {MAX_TEXT_CHARS // 10**6} million characters of text; split it")


def page_starts(path: Path) -> list[int] | None:
    """The line each page of a PDF starts on (1-based), for the text read_document() gives; None for a
    format without pages. A quote on line n is on the last page that starts at or before n."""
    path = Path(path)
    if path.suffix.lower() != ".pdf":
        return None
    starts, before = [], ""
    for page in _pdf_pages(path):
        starts.append(len(before.splitlines()) + 1)
        before += page + "\n"
    return starts


def page_of(line: int | None, starts: list[int] | None) -> int | None:
    from bisect import bisect_right
    return bisect_right(starts, line) or None if line and starts else None


def parser_for(path: Path) -> str:
    """Which reader turned the file into text, with its version where there is one."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            from importlib.metadata import version
            return f"pypdf {version('pypdf')}"
        except Exception:  # pragma: no cover
            return "pypdf"
    if suffix == ".docx":
        return "docx (standard library)"
    if suffix == ".xml":
        return "ISO 20022 camt (standard library)"
    try:
        encoding = _decode(path.read_bytes(), path.name)[1]
    except (OSError, UnreadableDocument):
        encoding = "UTF-8"
    return f"{'email' if suffix == '.eml' else 'plain text'} ({encoding})"


def read_document(path: Path) -> str:
    path = Path(path)
    suffix = path.suffix.lower()
    data = _read_limited(path)
    if suffix == ".pdf":
        return "\n".join(_pdf_pages(path))
    if suffix == ".docx":
        text = _clean_lines(_docx_text(path))
    elif suffix == ".xml":
        from .bank_formats import camt_text
        text = camt_text(data, path.name)
    elif suffix == ".eml":
        text = _email_text(data, path.name)
    else:
        text = _decode(data, path.name)[0]
    # line ends as Python's text mode gives them: the hashes of documents read before stay the same
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    _check_length(len(text), path.name)
    return text
