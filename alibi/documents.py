# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Read case documents as plain text, line by line, so quotes can be grounded to a line.

.txt/.md/.log/.csv/.tsv are read as UTF-8 (UTF-16 with a byte order mark and Windows-1251 Cyrillic are
recognised). .eml is decoded: encoded headers, base64 and quoted-printable bodies become readable text;
an email that needs no decoding is kept as it is. .docx is read with the standard library (paragraphs
and table rows, cells separated by tabs). .pdf uses pypdf for its text layer. Scanned pages, in a PDF or as
.png/.jpg/.tif pictures, are read by Tesseract if it is installed (scans.py); without it they are refused with a clear
error instead of producing an empty document. .xml is read only as an ISO 20022 bank statement (bank_formats.camt_text).

Every input is untrusted. Size, page count and unpacked size are limited before the content is read
into memory, and a file whose content is not what its name says is refused (decision D35).
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass, field, replace
from email import message_from_bytes, policy
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

TEXT_SUFFIXES = (".txt", ".md", ".log", ".csv", ".tsv", ".eml")
PICTURES = (".png", ".jpg", ".jpeg", ".tif", ".tiff")
SUFFIXES = TEXT_SUFFIXES + (".pdf", ".docx", ".xml") + PICTURES

MAX_FILE_BYTES = 50_000_000         # one source document on disk
MAX_UNPACKED_BYTES = 50_000_000     # the text part of a .docx after unpacking
MAX_TEXT_CHARS = 20_000_000         # text of one document
MAX_PDF_PAGES = 3_000

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MAGIC = ((b"%PDF-", ".pdf", "a PDF"), (b"PK\x03\x04", ".docx", "a ZIP or Office file"),
          (b"\xd0\xcf\x11\xe0", None, "an old Office file (.doc/.xls)"), (b"\x89PNG", PICTURES, "an image"),
          (b"\xff\xd8\xff", PICTURES, "an image"), (b"MZ", None, "a program"))


class UnreadableDocument(RuntimeError):
    pass


@dataclass
class Scan:
    """What a person should know of a document whose pages are pictures. Lines are those of read_document()."""
    pages: list[int] = field(default_factory=list)                      # read by the recogniser
    unread: dict[int, int] = field(default_factory=dict)                # not read: page -> the line that says so
    layered: list[int] = field(default_factory=list)                    # read by another program before the document came here
    doubts: dict[int, list[str]] = field(default_factory=dict)          # line -> words the recogniser is not sure of
    checked: list[int] = field(default_factory=list)                    # lines a person compared with the page
    checked_by: str = ""
    marks: dict[int, list[int]] = field(default_factory=dict)           # page -> lines next to a stamp, a signature or a picture
    coarse: list[int] = field(default_factory=list)                     # pages on which no number is trusted

    def warnings(self) -> list[str]:
        out = []
        if self.unread:
            out.append(f"page {', '.join(map(str, self.unread))}: a picture that was not read; {NO_RECOGNISER}")
        if self.layered:
            out.append(f"page {', '.join(map(str, self.layered))}: a scan with the text another program recognised; nothing says how sure it was")
        if self.coarse:
            out.append(f"page {', '.join(map(str, self.coarse))}: the print on the scan is too small or too faint to read numbers surely, so none is "
                       "taken without a person; scan it at 300 dpi or more")
        for page, lines in sorted(self.marks.items()):
            out.append(f"page {page}: a stamp, a signature or a picture next to line {', '.join(map(str, lines))}; what is written on it was not read")
        return out

    def noted(self, norm: dict, text: str) -> dict:
        """The normalised facts of the document with what a person should compare with the page: pages that were not read, and
        doubtful names and numbers on lines that gave no fact."""
        from .extract import _block
        given = {x.get("line") for x in [*norm["events"], *norm["relations"], *norm["held"]]}
        lines = {*self.unread.values(), *(n for n, words in self.doubts.items() if n not in given and any(re.search(r"\d|[^\W\d_a-zа-яёўқғҳ]|\[\?\]", w) for w in words))}
        printed = text.splitlines()
        for block in {_block(printed, n) for n in lines if n in self.doubts}:          # a card whose name was misread gives nothing: every line of it is for a person
            if len(block) <= FORM and not given & set(block):
                lines |= {n for n in block if re.search(r"\S(?:\s*:|\s{2,}|\s-\s)", printed[n - 1])}
        norm["warnings"] += self.warnings()
        if lines:
            norm["unread"] = sorted({*(norm.get("unread") or ()), *lines})
        if self.doubts:
            norm["doubts"] = [f"{n}: {' '.join(words)}" for n, words in sorted(self.doubts.items())]
        return norm


NO_RECOGNISER = ("install Tesseract with the languages eng and rus (https://tesseract-ocr.github.io), or run another "
                 "recogniser and add its text")
FORM = 15                            # lines: the longest record that is listed whole if it gave no fact
SHORT = 200                          # characters: a page with a picture and less text than this is a scan with a stamp on it


def _read_limited(path: Path) -> bytes:
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise UnreadableDocument(f"{path.name}: {size / 1e6:.0f} MB is over the {MAX_FILE_BYTES // 10**6} MB limit "
                                 "for one document; split it")
    data = path.read_bytes()
    suffix = path.suffix.lower()
    for magic, own, what in _MAGIC:
        # 'MZ' alone could start a text; a program has zero bytes right after it
        if data.startswith(magic) and suffix not in (own if isinstance(own, tuple) else (own,)) and (magic != b"MZ" or b"\x00" in data[:64]):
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


def _picture(page):
    """The picture a scanned PDF page consists of, or None. A scanner may cut one page into strips of the same width."""
    from PIL import Image
    images = [i.image.convert("L") for i in page.images if i.image is not None and i.image.width * i.image.height >= 300_000]
    if not images:
        return None
    images.sort(key=lambda im: -im.width * im.height)
    strips = [im for im in images if im.width == images[0].width]
    if len(strips) == len(images) > 1:
        strips = [i.image.convert("L") for i in page.images if i.image is not None and i.image.width == images[0].width]
        whole = Image.new("L", (images[0].width, sum(im.height for im in strips)), 255)
        top = 0
        for im in strips:
            whole.paste(im, (0, top))
            top += im.height
    else:
        whole = images[0]
    return whole.rotate(-page.rotation, expand=True) if page.rotation else whole


def _recognised(images: list, name: str) -> list:
    from .scans import NoRecogniser, read_pages
    try:
        return read_pages(images)
    except NoRecogniser as e:
        raise UnreadableDocument(f"{name}: {e}") from e


def _picture_pages(data: bytes, name: str) -> tuple[list[str], Scan]:
    from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError
    from .scans import MAX_PIXELS, engine
    if engine() is None:
        raise UnreadableDocument(f"{name}: a picture has no text layer; {NO_RECOGNISER}")
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "TIFF")) as im:
            images = []
            for frame in ImageSequence.Iterator(im):
                if frame.width * frame.height > MAX_PIXELS or len(images) >= MAX_PDF_PAGES:
                    raise UnreadableDocument(f"{name}: a page is over {MAX_PIXELS // 10**6} million points, or there are more than {MAX_PDF_PAGES} pages")
                images.append(ImageOps.exif_transpose(frame.convert("L") if frame.mode != "RGBA" else Image.alpha_composite(Image.new("RGBA", frame.size, "white"), frame).convert("L")))
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as e:
        raise UnreadableDocument(f"{name}: not a readable picture ({e})") from e
    read = _recognised(images, name)
    return _joined([p.text for p in read], {i: p.doubts for i, p in enumerate(read)}, Scan(pages=list(range(1, len(read) + 1)), marks={i: p.marks for i, p in enumerate(read, 1) if p.marks}, coarse=[i for i, p in enumerate(read, 1) if p.coarse]), name)


def _joined(pages: list[str], doubts: dict[int, dict[int, list[str]]], scan: Scan, name: str) -> tuple[list[str], Scan]:
    """The pages, and the doubtful words by the line of the whole document."""
    for i, start in enumerate(_starts(pages)):
        scan.doubts.update({start + n - 1: words for n, words in doubts.get(i, {}).items()})
        if scan.unread.get(i + 1) == 0:
            scan.unread[i + 1] = start
        if i + 1 in scan.marks:
            scan.marks[i + 1] = [start + n - 1 for n in scan.marks[i + 1]]
    if scan.pages and not "".join(pages).strip():
        raise UnreadableDocument(f"{name}: a scan on which the recogniser found no text")
    return pages, scan


def checked_file(path: Path) -> Path:
    """Where a person's comparison of a scan with its page is kept: next to it, as paper.jpg.checked.json."""
    return path.with_name(path.name + ".checked.json")


def _paged(path: Path) -> tuple[list[str], Scan]:
    """(the text of each page, what is known of its scanned pages) of a PDF or a picture."""
    sheet, data = checked_file(path), _read_limited(path)
    pages, scan = _recognised_once(path, data)
    return _with_checks(pages, scan, data, sheet.read_bytes(), path.name) if scan.pages and sheet.is_file() else (pages, scan)


_READ: dict[tuple, tuple[list[str], Scan]] = {}          # what was read in this process, by the content of the file: recognising a page takes seconds
KEPT = 5000                                                # papers


def _recognised_once(path: Path, data: bytes) -> tuple[list[str], Scan]:
    from .scans import name
    suffix = path.suffix.lower()
    key = (path.name, hashlib.sha256(data).hexdigest(), name())          # another recogniser reads otherwise
    if key not in _READ:
        read = _picture_pages(data, path.name) if suffix in PICTURES else _pdf_pages(data, path.name)
        while len(_READ) >= KEPT:
            _READ.pop(next(iter(_READ)), None)
        _READ[key] = read
    return _READ[key]


def read_ahead(paths, log=None) -> None:
    """Recognise the scans among these papers, several at a time. A paper that cannot be read says so when its turn comes."""
    from concurrent.futures import ThreadPoolExecutor

    from .scans import SLOTS, engine
    papers = [p for p in map(Path, paths) if p.suffix.lower() in (".pdf", *PICTURES)]
    if len(papers) < 2 or not engine():
        return
    if log and (pictures := sum(p.suffix.lower() in PICTURES for p in papers)):
        log(f"  . {pictures} pictures to recognise, a few seconds for each page")

    def read(path: Path) -> None:
        try:
            _paged(path)
        except (UnreadableDocument, OSError):
            pass
    with ThreadPoolExecutor(SLOTS) as pool:
        list(pool.map(read, papers))


def check_sheet(path: Path, every: bool = False) -> dict:
    """The doubtful lines of a scan (or `every` line) for a person to compare with the page: `on_the_page` is left for them: the line as it is printed,
    'ok' if it was read rightly, '-' if there is no such line."""
    path = Path(path)
    pages, scan = _recognised_once(path, _read_limited(path)) if path.suffix.lower() in (".pdf", *PICTURES) else ([], Scan())
    lines, starts = "\n".join(pages).splitlines(), _starts(pages)
    return {"file": path.name, "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "checked_by": "",
            "lines": [{"line": n, "page": page_of(n, starts), "read": lines[n - 1], "doubtful": words, "on_the_page": ""} for n, words in (
                ((n, scan.doubts.get(n, [])) for n in range(1, len(lines) + 1) if lines[n - 1].strip()) if every else sorted(scan.doubts.items()))]}


def _with_checks(pages: list[str], scan: Scan, data: bytes, sheet: bytes, name: str) -> tuple[list[str], Scan]:
    """The lines a person compared with the page, as the person wrote them; they are not doubtful any more."""
    from .scans import GAP

    def refuse(why: str):
        raise UnreadableDocument(f"{checked_file(Path(name)).name}: {why}")
    try:
        given = json.loads(sheet.decode("utf-8-sig"))
        by, rows = given["checked_by"], [(x["line"], x["read"], x["on_the_page"]) for x in given["lines"]]
    except (ValueError, KeyError, TypeError) as e:
        refuse(f"not a sheet of checked lines ({type(e).__name__}); make one with `python -m alibi scan {name}`")
    if given.get("file_sha256") != hashlib.sha256(data).hexdigest():
        refuse("made for another file")
    if not all(isinstance(r, str) and isinstance(p, str) and type(n) is int for n, r, p in rows):
        refuse("a line has no number or no text")
    rows = [(n, read, page.strip("\r\n")) for n, read, page in rows if page.strip()]
    if not rows:
        return pages, scan
    if not (isinstance(by, str) and by.strip()) or len(by) > 100 or "\n" in by:
        refuse("'checked_by' does not say who compared the lines with the page")
    lines = [p.splitlines() for p in pages]
    place = {start + i: (k, i) for k, start in enumerate(_starts(pages)) for i in range(len(lines[k]))}
    for n, read, page in rows:
        k, i = place.get(n, (None, None))
        if k is None or lines[k][i] != read:
            refuse(f"line {n} was read otherwise than it is now; make the sheet again")
        if len(page.splitlines()) > 1 or len(page) > 2_000:
            refuse(f"line {n}: one line is expected")
    struck = {n for n, _, page in rows if page.strip() == "-"}
    for n, read, page in rows:
        k, i = place[n]
        lines[k][i] = None if n in struck else read.replace(GAP, "").rstrip() if page.strip().casefold() == "ok" else page
    now = {n: n - sum(m < n for m in struck) for n in place}                     # a line that is not on the page is taken out, and the others move up
    done = {n for n, _, _ in rows}
    return ["\n".join(ln for ln in page if ln is not None) for page in lines], replace(
        scan, doubts={now[n]: w for n, w in scan.doubts.items() if n not in done}, checked=sorted(now[n] for n in done - struck), checked_by=by.strip(),
        marks={p: [now[n] for n in at] for p, at in scan.marks.items()}, unread={p: now[n] for p, n in scan.unread.items()})


def scan_of(path: Path) -> Scan | None:
    """What is known of the scanned pages of a document; None for a format without pages."""
    path = Path(path)
    return _paged(path)[1] if path.suffix.lower() in (".pdf", *PICTURES) else None


def _pdf_pages(data: bytes, name: str) -> tuple[list[str], Scan]:
    from .scans import engine
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError as e:  # pragma: no cover
        raise UnreadableDocument("PDF support needs pypdf: pip install -r requirements.txt") from e
    scan, pictures = Scan(), {}
    try:
        reader = PdfReader(io.BytesIO(data))
        if len(reader.pages) > MAX_PDF_PAGES:
            raise UnreadableDocument(f"{name}: {len(reader.pages)} pages are over the limit of {MAX_PDF_PAGES}; split it")
        pages, size = [], 0
        for i, page in enumerate(reader.pages):
            pages.append(_clean_lines(page.extract_text() or ""))
            size += len(pages[-1])
            _check_length(size, name)
            hidden = bool(pages[-1].strip()) and _hidden_text(page)
            if len(pages[-1].strip()) >= SHORT and not hidden:
                continue
            try:
                picture = _picture(page)
            except Exception as e:                  # a picture format pypdf or Pillow cannot unpack
                raise UnreadableDocument(f"{name}: the picture on page {i + 1} could not be taken out ({type(e).__name__}); save the pages as .png or .jpg and add those") from e
            if picture is None:
                continue
            if engine():
                pictures[i] = picture
                scan.pages.append(i + 1)
                if hidden:
                    pages[i] = ""                   # the recogniser here says what it is not sure of, that text does not
            elif hidden:
                scan.layered.append(i + 1)
            else:
                scan.unread[i + 1] = 0
    except PyPdfError as e:
        raise UnreadableDocument(f"{name}: not a readable PDF ({e})") from e
    if not "".join(pages).strip() and not pictures:
        raise UnreadableDocument(f"{name}: PDF has no text layer (scanned?); {NO_RECOGNISER}")
    doubts = {}
    for i, read in zip(pictures, _recognised(list(pictures.values()), name) if pictures else ()):
        pages[i], doubts[i] = read.text + ("\n" + pages[i] if pages[i].strip() else ""), read.doubts
        if read.marks:
            scan.marks[i + 1] = read.marks
        if read.coarse:
            scan.coarse.append(i + 1)
    for n in scan.unread:
        pages[n - 1] = f"[page {n} is a picture that was not read]" + ("\n" + pages[n - 1] if pages[n - 1].strip() else "")
    return _joined(pages, doubts, scan, name)


def _hidden_text(page) -> bool:
    """Text drawn in the invisible mode: what a recogniser lays over the picture of a page."""
    contents = page.get_contents()
    return contents is not None and bool(re.search(rb"(?<![\w.])3\s+Tr(?!\w)", contents.get_data()))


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
    return _starts(_paged(path)[0]) if path.suffix.lower() in (".pdf", *PICTURES) else None


def _starts(pages: list[str]) -> list[int]:
    starts, before = [], ""
    for page in pages:
        starts.append(len(before.splitlines()) + 1)
        before += page + "\n"
    return starts


def page_of(line: int | None, starts: list[int] | None) -> int | None:
    from bisect import bisect_right
    return bisect_right(starts, line) or None if line and starts else None


def _checked(path: Path) -> str:
    scan = _paged(path)[1]
    return f"; line {', '.join(map(str, scan.checked))} compared with the page by {scan.checked_by}" if scan.checked else ""


def parser_for(path: Path) -> str:
    """Which reader turned the file into text, with its version where there is one."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in PICTURES:
        from .scans import name
        return name() + _checked(path)
    if suffix == ".pdf":
        try:
            from importlib.metadata import version
            reader = f"pypdf {version('pypdf')}"
        except Exception:  # pragma: no cover
            reader = "pypdf"
        from .scans import name
        pages = _paged(path)[1].pages
        return reader + (f"; page {', '.join(map(str, pages))}: {name()}" + _checked(path) if pages else "")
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
    if suffix in (".pdf", *PICTURES):
        return "\n".join(_paged(path)[0])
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
