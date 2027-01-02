# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Scanned pages (D52): what the recogniser is not sure of is held or listed, and no page is lost in silence.

The recogniser is replaced by written-out words, so these tests run without Tesseract; the last ones use it if it is installed."""
import io
import json
import shutil

import pytest

Image = pytest.importorskip("PIL.Image")
from PIL import ImageDraw, ImageFont  # noqa: E402

from alibi import documents, graph, scans  # noqa: E402
from alibi.documents import UnreadableDocument, check_sheet, checked_file, page_starts, parser_for, read_document, scan_of  # noqa: E402
from alibi.extract import Registry, normalise  # noqa: E402
from alibi.pipeline import build, ingest_new  # noqa: E402
from alibi.scans import Page, Word, doubt_about, one_alphabet, page_text  # noqa: E402

quiet = lambda *a: None  # noqa: E731
GATE = "Harbour Depot - gate journal of 14.07.2026\n\nTime      Card   Holder           Gate\n08:47:05  104    Rajabov Oybek    IN\n12:10:48  112    Ergashov Botir   OUT"


def png(size=(900, 1200)) -> bytes:
    out = io.BytesIO()
    Image.new("L", size, 255).save(out, "PNG")
    return out.getvalue()


def pdf_of(*pages) -> bytes:
    """Each page: a picture ('scan') or a text layer (a string), or both as (text, 'hidden' or 'shown')."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    out = PdfWriter()
    for page in pages:
        text, mode = (page, None) if isinstance(page, str) else page
        if text == "scan" or mode:
            one = io.BytesIO()
            Image.new("L", (900, 1200), 255).save(one, "PDF")
            added = out.add_page(PdfReader(one).pages[0])
        else:
            added = out.add_blank_page(612, 792)
        if text != "scan":
            stream = DecodedStreamObject()
            lines = b" ".join(b"(%s) Tj 0 -14 Td" % ln.encode() for ln in text.splitlines())
            stream.set_data((added.get_contents().get_data() if added.get_contents() else b"") + b"\nBT /F9 11 Tf %d Tr 72 700 Td %s ET" % (3 if mode == "hidden" else 0, lines))
            added[NameObject("/Contents")] = out._add_object(stream)
            fonts = added.setdefault(NameObject("/Resources"), DictionaryObject()).get_object().setdefault(NameObject("/Font"), DictionaryObject()).get_object()
            fonts[NameObject("/F9")] = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    data = io.BytesIO()
    out.write(data)
    return data.getvalue()


@pytest.fixture
def reads(monkeypatch):
    """A recogniser that gives these pages: reads(Page(text, doubts), ...)."""
    def set_pages(*pages):
        monkeypatch.setattr(scans, "engine", lambda: ("tesseract", "5.0", "eng+rus"))
        monkeypatch.setattr(scans, "read_pages", lambda images: list(pages[:len(images)]))
        documents._READ.clear()
    yield set_pages
    documents._READ.clear()


@pytest.fixture
def no_recogniser(monkeypatch):
    monkeypatch.setattr(scans, "engine", lambda: None)
    documents._READ.clear()
    yield
    documents._READ.clear()


def case(tmp_path, name="gate.png", data=None):
    folder = tmp_path / "papers"
    folder.mkdir()
    (folder / name).write_bytes(data or png())
    (folder / "case_settings.json").write_text('{"name": "Harbour", "timezone": "+05:00"}', encoding="utf-8")
    return folder


def built(folder, tmp_path, log=quiet):
    out = tmp_path / "case.rl"
    build(folder, out, source="code", log=log)
    db = graph.connect(out)
    try:
        return ({(r["kind"], str(r["at"])[:16].replace(" ", "T")) for r in graph.q(db, "MATCH (e:Event) RETURN e.kind AS kind, e.at AS at")},
                [(r["line"], r["why"][0]) for r in graph.q(db, "MATCH (x:Quarantine) RETURN x.line AS line, x.reasons AS why ORDER BY x.line")],
                graph.q(db, "MATCH (d:Document) RETURN d.unread_lines AS unread, d.scan_doubts AS doubts, d.parser AS parser")[0])
    finally:
        db.close()


# ------------------------------------------------------------------ doubtful words and facts
def test_a_fact_that_stands_on_a_doubtful_word_is_held_and_its_neighbour_is_not(tmp_path, reads):
    reads(Page(GATE, {5: ["12:10:48"]}))
    events, held, doc = built(case(tmp_path), tmp_path)
    assert events == {("BADGE_IN", "2026-07-14T08:47")}
    assert len(held) == 1 and held[0][0] == 5 and "not sure of '12:10:48' (line 5)" in held[0][1]
    assert doc["parser"] == "scan, read by tesseract 5.0 (eng+rus)" and list(doc["doubts"]) == ["5: 12:10:48"]


def test_a_doubtful_day_in_the_head_holds_every_entry_of_that_day(tmp_path, reads):
    reads(Page(GATE, {1: ["14.07.2026"]}))
    events, held, _ = built(case(tmp_path), tmp_path)
    assert events == set() and [n for n, _ in held] == [4, 5]


def test_a_doubtful_word_that_gave_the_fact_nothing_does_not_hold_it(tmp_path, reads):
    reads(Page(GATE, {4: ["IN"], 3: ["Gate"]}))
    events, held, _ = built(case(tmp_path), tmp_path)
    assert len(events) == 2 and held == []


def test_a_doubtful_number_on_a_line_without_a_fact_is_listed(tmp_path, reads):
    reads(Page(GATE + "\n\nl9:O5 card 1O4", {7: ["l9:O5", "1O4"]}))
    assert list(built(case(tmp_path), tmp_path)[2]["unread"]) == [7]


@pytest.mark.parametrize("words, held", [(["49,800.00"], True), (["12.03.2026"], True), (["KESTREL"], True), (["10.8.0.14"], False), (["paid"], False), (["2026"], False), (["account"], False)])
def test_which_doubtful_words_hold_a_payment(words, held):
    """On another line of the same record; the year alone is on every line."""
    item = {"line": 4, "at": "2026-03-12T10:05:00+05:00", "amount": 49800.0}
    assert (doubt_about(item, {3: words}, 1, range(2, 6), "Kestrel Supply LLC") is not None) == held


def test_a_name_in_doubt_on_another_row_does_not_hold_a_row_that_names_the_person_clearly():
    item = {"line": 4, "at": "2026-03-12T10:05:00+05:00"}
    assert doubt_about(item, {6: ["KARIMOVA"]}, 1, range(3, 9), "Karimova Dilnoza", "10:05 KARIMOVA D. IN") is None
    assert doubt_about(item, {3: ["KARIMOVA"]}, 1, range(3, 9), "Karimova Dilnoza", "Approved: 10:05") is not None


def test_a_doubtful_approval_limit_is_not_taken():
    text = "Staff card\n\nName: Laziz Yusupov\nApproval limit: 15 000 USD\n"
    raw = {"entities": [{"id": "person:laziz_yusupov", "type": "Person", "name": "Laziz Yusupov", "props": {"approval_limit_usd": 15000}}], "events": [], "relations": []}
    limits = [normalise(raw, "card", text, Registry(), doubts=d)["entities"][0]["props"].get("approval_limit_usd") for d in ({}, {3: ["Laziz"]}, {4: ["15 000"]})]
    assert limits == [15000, 15000, None]


def test_a_doubt_about_a_part_of_a_number_is_a_doubt_about_the_number():
    """The recogniser sees two words in '15 000': a limit of 15000 with a doubtful '000' was taken."""
    row = words((100, [(100, "Limit:"), (170, "15"), (200, "000"), (240, "USD"), (400, "112")]))
    assert page_text(row, {row[2]}).doubts == {1: ["15 000"]}
    assert page_text(row, {row[4]}).doubts == {1: ["112"]}


# ------------------------------------------------------------------ pages
def test_a_pdf_with_a_scanned_page_among_others_says_so_without_a_recogniser(tmp_path, no_recogniser):
    """Before, the page was left out and nobody was told."""
    folder = case(tmp_path, "mixed.pdf", pdf_of("Gate journal of 14.07.2026", "scan"))
    assert read_document(folder / "mixed.pdf").splitlines() == ["Gate journal of 14.07.2026", "[page 2 is a picture that was not read]"]
    log = []
    _, _, doc = built(folder, tmp_path, lambda *a: log.append(" ".join(map(str, a))))
    assert 2 in doc["unread"] and any("page 2: a picture that was not read" in ln and "Tesseract" in ln for ln in log)


def test_scanned_pages_are_read_in_their_place(tmp_path, reads):
    reads(Page("first line of the scan\nsecond l1ne", {2: ["l1ne"]}))
    f = tmp_path / "mixed.pdf"
    f.write_bytes(pdf_of("Typed page", "scan", "Last page"))
    assert read_document(f).splitlines() == ["Typed page", "first line of the scan", "second l1ne", "Last page"]
    assert page_starts(f) == [1, 2, 4] and scan_of(f).doubts == {3: ["l1ne"]} and scan_of(f).pages == [2]
    assert "page 2: scan, read by tesseract" in parser_for(f)


def test_the_stamp_of_a_scanning_app_does_not_make_a_page_a_text(tmp_path, reads):
    reads(Page("the paper itself", {}))
    f = tmp_path / "app.pdf"
    f.write_bytes(pdf_of(("Scanned with an app", "shown")))
    assert read_document(f).splitlines() == ["the paper itself", "Scanned with an app"]


def test_text_laid_over_a_scan_by_another_program_is_read_again_or_named(tmp_path, reads, monkeypatch):
    long = "\n".join("12.03.2026 paid 9,000.00 to Kestrel Supply LLC by order" for _ in range(6))
    f = tmp_path / "searchable.pdf"
    f.write_bytes(pdf_of((long, "hidden")))
    reads(Page("read here", {}))
    assert read_document(f) == "read here"
    monkeypatch.setattr(scans, "engine", lambda: None)
    documents._READ.clear()
    assert read_document(f).splitlines()[0].startswith("12.03.2026 paid") and "nothing says how sure it was" in scan_of(f).warnings()[0]


def test_an_ordinary_pdf_is_not_recognised(tmp_path, reads):
    reads()
    f = tmp_path / "typed.pdf"
    f.write_bytes(pdf_of("Typed page"))
    assert read_document(f) == "Typed page" and scan_of(f).pages == [] and "scan" not in parser_for(f)


@pytest.mark.parametrize("name, data, why", [("a.png", png(), "no text layer; install Tesseract"), ("a.pdf", pdf_of("scan"), "no text layer")])
def test_a_scan_without_a_recogniser_is_refused_with_the_way_out(tmp_path, no_recogniser, name, data, why):
    (tmp_path / name).write_bytes(data)
    with pytest.raises(UnreadableDocument, match=why):
        read_document(tmp_path / name)


@pytest.mark.parametrize("name, data", [("a.png", b"\x89PNG\r\n\x1a\nnonsense"), ("a.jpg", b"plain text"), ("a.tif", b"II*\x00\x00")])
def test_a_broken_picture_is_refused(tmp_path, reads, name, data):
    reads(Page("x", {}))
    (tmp_path / name).write_bytes(data)
    with pytest.raises(UnreadableDocument):
        read_document(tmp_path / name)


def test_a_page_without_any_text_and_one_of_too_many_points_are_refused(tmp_path, reads, monkeypatch):
    f = tmp_path / "a.png"
    f.write_bytes(png())
    reads(Page("", {}))
    with pytest.raises(UnreadableDocument, match="found no text"):
        read_document(f)
    monkeypatch.setattr(scans, "MAX_PIXELS", 1000)
    documents._READ.clear()
    with pytest.raises(UnreadableDocument, match="million points"):
        read_document(f)


def test_files_of_an_unknown_format_are_named(tmp_path):
    """Before, a folder with an .xlsx in it was built without it and without a word."""
    folder = case(tmp_path, "gate.txt", GATE.encode())
    (folder / "table.xlsx").write_bytes(b"PK")
    log = []
    built(folder, tmp_path, lambda *a: log.append(" ".join(map(str, a))))
    assert [ln for ln in log if "not supported" in ln] == ["  ! not read, the format is not supported: table.xlsx"]


# ------------------------------------------------------------------ the sheet a person fills in
def sheet_of(path, by="A. Reviewer", **given):
    sheet = check_sheet(path)
    sheet["checked_by"] = by
    for row in sheet["lines"]:
        row["on_the_page"] = given.get(f"line{row['line']}", "")
    checked_file(path).write_text(json.dumps(sheet, ensure_ascii=False), encoding="utf-8")
    return sheet


def test_one_checked_line_frees_what_it_held_and_says_who_checked_it(tmp_path, reads):
    reads(Page(GATE.replace("12:10:48", "12:1O:48"), {1: ["14.07.2026"], 5: ["12:1O:48"]}))
    folder = case(tmp_path)
    sheet = sheet_of(folder / "gate.png", line1="ok", line5="12:10:48  112    Ergashov Botir   OUT")
    assert [(r["line"], r["page"], r["doubtful"]) for r in sheet["lines"]] == [(1, 1, ["14.07.2026"]), (5, 1, ["12:1O:48"])]
    events, held, doc = built(folder, tmp_path)
    assert len(events) == 2 and held == [] and doc["doubts"] is None
    assert doc["parser"].endswith("line 1, 5 compared with the page by A. Reviewer")


def test_a_line_left_empty_stays_in_doubt(tmp_path, reads):
    reads(Page(GATE, {1: ["14.07.2026"], 5: ["12:10:48"]}))
    folder = case(tmp_path)
    sheet_of(folder / "gate.png", line1="ok")
    events, held, _ = built(folder, tmp_path)
    assert len(events) == 1 and [n for n, _ in held] == [5]


@pytest.mark.parametrize("change, why", [({"checked_by": " "}, "does not say who"), ({"file_sha256": "0"}, "another file"), ({"lines": [{"line": 1, "read": "other", "on_the_page": "ok"}]}, "read otherwise"),
                                         ({"lines": [{"line": 99, "read": "", "on_the_page": "x"}]}, "read otherwise"), ({"lines": "x"}, "not a sheet"),
                                         ({"lines": [{"line": 1, "read": GATE.splitlines()[0], "on_the_page": "a\nb"}]}, "one line"), ({"lines": [{"line": True, "read": "", "on_the_page": "x"}]}, "no number")])
def test_a_sheet_that_does_not_fit_is_refused(tmp_path, reads, change, why):
    reads(Page(GATE, {1: ["14.07.2026"]}))
    f = tmp_path / "gate.png"
    f.write_bytes(png())
    sheet = {**sheet_of(f, line1="ok"), **change}
    checked_file(f).write_text(json.dumps(sheet), encoding="utf-8")
    with pytest.raises(UnreadableDocument, match=why):
        read_document(f)


def test_a_scan_added_to_a_case_is_held_to_the_same_rule(tmp_path, reads):
    reads(Page(GATE, {5: ["12:10:48"]}))
    (tmp_path / "first").mkdir()
    folder = case(tmp_path / "first", "note.txt", b"Harbour Depot, a note\n\nThe gate is open.\n")
    out = tmp_path / "case.rl"
    build(folder, out, source="code", log=quiet)
    (tmp_path / "gate.png").write_bytes(png())
    ingest_new(out, [tmp_path / "gate.png"], source="code", log=quiet)
    db = graph.connect(out)
    try:
        assert graph.q(db, "MATCH (e:Event) RETURN count(e) AS n")[0]["n"] == 1 and graph.q(db, "MATCH (x:Quarantine) RETURN count(x) AS n")[0]["n"] == 1
    finally:
        db.close()


# ------------------------------------------------------------------ words into lines
def words(*rows, sure=95.0):
    """Each row: (top, [(left, text), ...]); a letter is 10 points wide."""
    return [Word(t, x, top, x + 10 * len(t), top + 20, sure, (1, 1, n)) for n, (top, cells) in enumerate(rows) for x, t in cells]


def test_columns_keep_their_distance_and_an_empty_line_stays():
    got = page_text(words((100, [(100, "Time"), (300, "Holder")]), (130, [(100, "08:47"), (300, "Rajabov"), (380, "O.")]), (220, [(100, "End")])), set())
    assert got.text.splitlines() == ["Time                Holder", "08:47               Rajabov O.", "", "End"]


def test_a_table_cut_into_columns_by_the_recogniser_is_one_line_again():
    left = [Word("08:47", 100, 100, 150, 120, 95, (1, 1, 1)), Word("12:10", 100, 130, 150, 150, 95, (1, 1, 2))]
    right = [Word("Rajabov", 300, 103, 370, 123, 95, (2, 1, 1)), Word("Ergashov", 300, 133, 380, 153, 95, (2, 1, 2))]
    assert [ln.split() for ln in page_text(left + right, set()).text.splitlines()] == [["08:47", "Rajabov"], ["12:10", "Ergashov"]]


@pytest.mark.parametrize("read, word", [("Кarimova", "Karimova"), ("Kаримова", "Каримова"), ("Karimova", "Karimova"), ("ТМ-7", "ТМ-7"), ("Яndex", "Яndex")])
def test_letters_of_two_alphabets_in_one_word(read, word):
    assert one_alphabet(read) == word


@pytest.mark.parametrize("line, out", [(["Ответ", "Т.", "Саидов"], "Ответ Т. Саидов"), (["SAIDOV", "Т."], "SAIDOV T."), (["0:", "Да,", "был."], "О: Да, был."), (["Name", "0.", "Karimov"], "Name O. Karimov"),
                                       (["0с00", "«Тулпар»"], "ОсОО «Тулпар»"), (["000", "«Река»", "платит"], "ООО «Река» платит"), (["Сумма", "000"], "Сумма 000"), (["Договор", "TM-7"], "Договор TM-7")])
def test_a_letter_is_told_by_the_rest_of_the_line(line, out):
    assert " ".join(scans._told_by_others(line)) == out


def test_short_paragraphs_keep_their_empty_lines():
    """More empty lines than others on the page: measured by the median, all of them were lost, and with them the hour of a signing."""
    rows = [(100, "Head"), (130, "of it"), (190, "One."), (250, "Two."), (310, "Three."), (370, "Four.")]
    got = page_text(words(*((top, [(100, t)]) for top, t in rows)), set())
    assert got.text.splitlines() == ["Head", "of it", "", "One.", "", "Two.", "", "Three.", "", "Four."]


# ------------------------------------------------------------------ what no reading saw
def drawn(*things, size=(1200, 900)):
    """A white page with these: (left, top, text) or ('rule', x0, y0, x1, y1) or ('dashes', y)."""
    page = Image.new("L", size, 255)
    draw = ImageDraw.Draw(page)
    for t in things:
        if t[0] == "rule":
            draw.line(t[1:], fill=0, width=3)
        elif t[0] == "dashes":
            for x in range(100, 1000, 14):
                draw.line((x, t[1], x + 8, t[1]), fill=0, width=3)
        elif t[0] == "stamp":
            draw.ellipse(t[1:], outline=0, width=6)
            draw.text((t[1] + 40, (t[2] + t[4]) // 2 - 15), "PAID", font=ImageFont.load_default(40), fill=0)
        else:
            draw.text(t[:2], t[2], font=ImageFont.load_default(36), fill=0)
    return page


def seen(page, *things):
    """The words of the page a recogniser found, with their true places."""
    draw = ImageDraw.Draw(page)
    return [Word(t, *draw.textbbox((x, y), t, font=ImageFont.load_default(36)), 95.0, (1, 1, y)) for x, y, t in things]


def test_a_printed_word_no_reading_found_leaves_a_mark():
    """A recogniser dropped 'Manager ......' in front of a name, twice, and said nothing."""
    page = drawn((100, 100, "Company"), (400, 100, "OSTRAVA"), (100, 160, "Manager"), (400, 160, "Yusupov"))
    found = seen(page, (100, 100, "Company"), (400, 100, "OSTRAVA"), (400, 160, "Yusupov"))
    gaps, marks = scans.unread_ink(page, found)
    assert len(gaps) == 1 and gaps[0].left < 110 and marks == []
    got = page_text(found + gaps, set(gaps))
    assert got.text.splitlines()[1].split() == ["[?]", "Yusupov"] and got.doubts == {2: ["[?]"]}


@pytest.mark.parametrize("extra", [("rule", 90, 145, 1000, 145), ("rule", 380, 80, 380, 400), ("dashes", 150)])
def test_the_rules_of_a_table_are_not_words(extra):
    page = drawn((100, 100, "Company"), (400, 100, "OSTRAVA"), extra)
    assert scans.unread_ink(page, seen(page, (100, 100, "Company"), (400, 100, "OSTRAVA"))) == ([], [])


def test_a_lost_word_inside_a_ruled_table_is_found():
    box = [("rule", 90, 80, 1000, 80), ("rule", 90, 150, 1000, 150), ("rule", 90, 220, 1000, 220), ("rule", 90, 80, 90, 220), ("rule", 380, 80, 380, 220), ("rule", 1000, 80, 1000, 220)]
    page = drawn((110, 92, "Company"), (400, 92, "OSTRAVA"), (110, 162, "Manager"), (400, 162, "Yusupov"), *box)
    gaps, _ = scans.unread_ink(page, seen(page, (110, 92, "Company"), (400, 92, "OSTRAVA"), (400, 162, "Yusupov")))
    assert len(gaps) == 1 and 150 < gaps[0].top < 220 and gaps[0].left < 200


def test_a_stamp_is_named_and_is_not_a_word(tmp_path, reads):
    page = drawn((100, 100, "Company"), (100, 160, "Approved"), ("stamp", 500, 300, 760, 560))
    gaps, marks = scans.unread_ink(page, seen(page, (100, 100, "Company"), (100, 160, "Approved")))
    assert gaps == [] and len(marks) == 1 and page_text(seen(page, (100, 100, "Company"), (100, 160, "Approved")), set(), marks).marks == [2]
    reads(Page("Company\nApproved", {}, [2]))
    (tmp_path / "a.png").write_bytes(png())
    assert scan_of(tmp_path / "a.png").warnings() == ["page 1: a stamp, a signature or a picture next to line 2; what is written on it was not read"]


def test_a_word_only_the_enlarged_page_shows_is_put_in():
    first = [Word("Reg.", 100, 100, 160, 130, 95, (1, 1, 1))]
    again = [Word("Rcg.", 102, 100, 161, 130, 80, (1, 1, 1)), Word("448812", 300, 100, 400, 130, 90, (1, 1, 1)), Word("ее", 600, 100, 630, 130, 12, (1, 1, 1))]
    assert [w.text for w in scans._only_there(first, again)] == ["448812"]


@pytest.mark.parametrize("words, held", [(["[?]"], True), (["nol"], True), (["hot"], True), (["нe"], False), (["не"], True), (["emas"], True), (["warehouse"], False), (["and"], False)])
def test_a_lost_word_or_a_doubtful_not_on_the_line_holds_the_fact(words, held):
    item = {"line": 3, "at": "2026-03-12T10:05:00+05:00"}
    assert (doubt_about(item, {3: words}, 1, range(3, 4), "Aliev Rustam") is not None) == held
    assert doubt_about(item, {5: words}, 1, range(3, 6), "Aliev Rustam") is None


def test_a_card_whose_name_was_misread_is_listed_whole(tmp_path, reads):
    reads(Page("Xarbour Depot, staff cards\n\nPod Shu:    R4jabov Oybek\nPost:       guard\nWife:       Rajabova Dilbar\n\nPrinted on request.", {3: ["Pod", "R4jabov"]}))
    assert {3, 4, 5} <= set(built(case(tmp_path), tmp_path)[2]["unread"])


def test_a_calendar_read_from_paper_has_spaces_around_its_colons(tmp_path):
    lines = ["BEGIN:VCALENDAR", "X-WR-CALNAME:Karimova Dilnoza", "BEGIN:VEVENT", "SUMMARY:Flight TAS-ALA SL 207", "DTSTART;TZID=Asia/Tashkent:20260309T173000", "DTEND;TZID=Asia/Tashkent:20260309T185000", "END:VEVENT", "END:VCALENDAR"]
    for i, text in enumerate(("\n".join(lines), "\n".join(lines).replace(":", ": ").replace(";", " ; "))):
        (tmp_path / str(i)).mkdir()
        assert built(case(tmp_path / str(i), "calendar.txt", text.encode()), tmp_path / str(i))[0] == {("FLIGHT", "2026-03-09T17:30")}


# ------------------------------------------------------------------ numbers that come out wrong, and surely so
@pytest.mark.parametrize("word, strange", [("62/11/2025", True), ("30.93.2026", True), ("68:14", True), ("09;46", True), ("llth", True), ("lst", True), ("O2APR2026", True), ("1l", True), ("31.02.2626", True),
                                           ("02/11/2025", False), ("04/17/2026", False), ("30.03.26", False), ("23:59:59", False), ("24:00", False), ("11th", False), ("UTC+05:00", False), ("with", False), ("49,800.00", False), ("10.8.0.14", False)])
def test_a_day_or_an_hour_that_cannot_be_is_doubtful(word, strange):
    """'on the llth' was no date for the reader, and the arrival got the day of another sentence."""
    assert bool(scans._impossible(word) or scans._ZERO_OR_O.search(word)) == strange


def test_a_year_that_cannot_be_is_doubtful_after_a_month():
    row = words((100, [(100, "16"), (140, "March"), (200, "2626"), (260, "contract"), (360, "2626")]))
    assert scans._years_off(row) == {row[2]}


def page_read(monkeypatch, readings, size=(2480, 3500)):
    """read_page() with the recogniser replaced: readings(scale, blurred) gives the words; returns the page and how often it was asked."""
    asked = []

    def _words(image, program, langs, scale):
        asked.append(scale)
        return readings(scale, asked.count(1.0) > 1 and scale == 1.0)
    monkeypatch.setattr(scans, "_words", _words)
    monkeypatch.setattr(scans, "_engine", lambda named: ("tesseract", "5.0", ("eng",)))
    monkeypatch.setattr(scans, "unread_ink", lambda page, words: ([], []))
    return scans.read_page(Image.new("L", size, 255), "tesseract", "eng"), asked


def amount(text, height):
    return [Word(t, 100 + 300 * i, 100, 100 + 300 * i + 12 * len(t), 100 + height, 92.0, (1, 1, 1)) for i, t in enumerate(["Foundation", "paid", text, "to", "account", "of", "supplier"])]


def test_small_print_is_read_four_times(monkeypatch):
    """60,000.00 came out as 60,600.00 twice, with a confidence of 86; the blurred page said otherwise."""
    page, asked = page_read(monkeypatch, lambda scale, blurred: amount("60,000.00" if blurred else "60,600.00", 15))
    assert page.doubts == {1: ["60,600.00"]} and not page.coarse and sorted(asked) == [0.5, 0.75, 1.0, 1.0, 1.3]
    page, asked = page_read(monkeypatch, lambda scale, blurred: amount("60,600.00", 30))
    assert page.doubts == {} and sorted(asked) == [0.5, 1.0, 1.3]


def test_no_number_is_trusted_on_a_page_of_tiny_print(monkeypatch, tmp_path, reads):
    page, _ = page_read(monkeypatch, lambda scale, blurred: amount("60,600.00", 9))
    assert page.coarse and page.doubts == {1: ["60,600.00"]}
    reads(Page(GATE, {}, [], True))
    (tmp_path / "a.png").write_bytes(png())
    assert "scan it at 300 dpi or more" in scan_of(tmp_path / "a.png").warnings()[0]


def test_no_number_is_trusted_where_the_readings_disagree_about_many(monkeypatch):
    def readings(scale, blurred):
        return [Word(f"{k}{k}{'1' if scale != 1.3 or k > 5 else '7'}", 100, 100 * k, 160, 100 * k + 30, 92.0, (1, 1, k)) for k in range(1, 10)]
    page, _ = page_read(monkeypatch, readings)
    assert page.coarse and len(page.doubts) == 9


def test_a_page_upside_down_is_turned(monkeypatch):
    turns = []

    def _words(image, program, langs, scale):
        upright = image.getpixel((5, 5)) == 0                           # the black corner is at the top left
        turns.append(upright)
        return amount("49,800.00", 30) if upright else [Word("ело1пЬ", 100, 100, 200, 130, 12.0, (1, 1, 1))]
    monkeypatch.setattr(scans, "_words", _words)
    monkeypatch.setattr(scans, "_engine", lambda named: ("tesseract", "5.0", ("eng",)))
    monkeypatch.setattr(scans, "unread_ink", lambda page, words: ([], []))
    monkeypatch.setattr(scans, "straight", lambda image: image)
    page = Image.new("L", (2480, 3500), 255)
    ImageDraw.Draw(page).rectangle((2400, 3400, 2480, 3500), fill=0)
    assert "49,800.00" in scans.read_page(page, "tesseract", "eng").text and turns[0] is False


def test_a_shadow_is_taken_off_and_an_even_page_is_left_as_it_is():
    page = drawn((100, 100, "Company"), size=(1200, 900))
    assert scans.evenly_lit(page) is page
    shade = Image.linear_gradient("L").resize(page.size).point(lambda v: 110 + v * 140 // 255)
    from PIL import ImageChops
    lit = scans.evenly_lit(ImageChops.multiply(page, shade))
    assert min(lit.getpixel((x, y)) for x in (20, 600, 1180) for y in (20, 450, 880)) > 225 and lit.getextrema()[0] < 40


# ------------------------------------------------------------------ more about the sheet, and a folder of scans
def test_a_line_that_is_not_on_the_page_is_struck_out(tmp_path, reads):
    """An empty line in its place would cut the table in two."""
    spoilt = GATE.splitlines()
    spoilt.insert(4, "       }.usmency 06,03.2026")
    reads(Page("\n".join(spoilt), {5: ["06,03.2026"], 6: ["12:10:48"]}, [6]))
    folder = case(tmp_path)
    sheet_of(folder / "gate.png", line5="-")
    assert read_document(folder / "gate.png") == GATE
    scan = scan_of(folder / "gate.png")
    assert scan.doubts == {5: ["12:10:48"]} and scan.marks == {1: [5]} and scan.checked == []
    events, held, _ = built(folder, tmp_path)
    assert len(events) == 1 and [n for n, _ in held] == [5]


def test_the_sheet_may_hold_every_line(tmp_path, reads):
    reads(Page(GATE, {5: ["12:10:48"]}))
    (tmp_path / "gate.png").write_bytes(png())
    assert [r["line"] for r in check_sheet(tmp_path / "gate.png")["lines"]] == [5]
    assert [r["line"] for r in check_sheet(tmp_path / "gate.png", every=True)["lines"]] == [1, 3, 4, 5]


def test_the_command_writes_the_sheet_once_and_never_over_an_old_one(tmp_path, reads, capsys):
    from alibi.cli import main
    reads(Page(GATE, {5: ["12:10:48"]}))
    (tmp_path / "gate.png").write_bytes(png())
    main(["scan", str(tmp_path / "gate.png"), "--sheet"])
    assert "not sure of: 12:10:48" in capsys.readouterr().out
    sheet = json.loads(checked_file(tmp_path / "gate.png").read_text(encoding="utf-8"))
    assert sheet["checked_by"] == "" and [r["on_the_page"] for r in sheet["lines"]] == [""]
    checked_file(tmp_path / "gate.png").write_text(json.dumps({**sheet, "checked_by": "A. Reviewer"}), encoding="utf-8")
    main(["scan", str(tmp_path / "gate.png"), "--sheet"])
    assert "was not touched" in capsys.readouterr().out and "A. Reviewer" in checked_file(tmp_path / "gate.png").read_text(encoding="utf-8")


def test_each_scan_of_a_folder_is_recognised_once(tmp_path, monkeypatch):
    """The memory held 64 papers: in a larger case each was recognised again for its doubts and for its origin."""
    asked = []
    monkeypatch.setattr(scans, "engine", lambda: ("tesseract", "5.0", "eng+rus"))
    monkeypatch.setattr(scans, "read_pages", lambda images: asked.append(1) or [Page(GATE + f"\n\nsheet {images[0].width}", {})])
    documents._READ.clear()
    folder = tmp_path / "papers"
    folder.mkdir()
    for k in range(70):
        (folder / f"gate{k}.png").write_bytes(png((40 + k, 40)))
    (folder / "broken.png").write_bytes(b"no picture")
    documents.read_ahead(sorted(folder.iterdir()))
    for p in sorted(folder.glob("gate*.png")):
        assert read_document(p).startswith("Harbour") and scan_of(p).pages == [1] and parser_for(p)
    assert len(asked) == 70
    documents._READ.clear()


def test_a_chat_with_other_brackets_is_read(tmp_path):
    """'[' of a printed chat is often recognised as '{' or '('."""
    text = "Chat export\nParticipants: o.rajabov (Oybek Rajabov) <-> b.ergashov (Botir Ergashov)\n\n{14.07.2026 10:12] o.rajabov: the gate is open\n(14.07.2026 10:14) b.ergashov: thank you\n"
    assert built(case(tmp_path, "chat.txt", text.encode()), tmp_path)[0] == {("MESSAGE", "2026-07-14T10:12"), ("MESSAGE", "2026-07-14T10:14")}


def test_the_app_shows_which_words_of_a_scan_are_not_clear(tmp_path, reads, monkeypatch):
    st = pytest.importorskip("streamlit")
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    from alibi.llm import LLM
    reads(Page(GATE, {5: ["12:10:48"]}))
    built(case(tmp_path), tmp_path)
    st.cache_data.clear()
    monkeypatch.setenv("ALIBI_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(LLM, "available", lambda self: False)
    app = AppTest.from_file(str(Path(documents.__file__).parents[1] / "app.py"), default_timeout=90).run()
    app.text_input(key="case_file_input").set_value(str(tmp_path / "case.rl")).run()
    app.radio(key="workspace_mode").set_value("Professional").run()
    assert not app.exception, [e.message for e in app.exception]
    assert any("Read from a scan. 1 lines have words" in c.value for c in app.caption)
    assert any("the scan is not clear: 12:10:48" in str(h.proto) for h in app.get("html"))


# ------------------------------------------------------------------ with the real program
needs_tesseract = pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract is not installed")


@needs_tesseract
def test_a_drawn_page_is_read_and_a_spoilt_number_is_doubted(tmp_path):
    documents._READ.clear()
    font = ImageFont.load_default(40)
    page = Image.new("L", (1700, 900), 255)
    draw = ImageDraw.Draw(page)
    for i, ln in enumerate(["Harbour Depot gate journal of 14.07.2026", "", "Oybek Rajabov came in at 08:47", "Botir Ergashov went out at 12:10"]):
        draw.text((120, 120 + 90 * i), ln, font=font, fill=0)
    x = 120 + draw.textlength("Botir Ergashov went out at ", font=font)
    for k in range(7):                                                  # a pen stroke over the hour
        draw.line((x + 14 * k, 385, x + 14 * k + 22, 440), fill=0, width=5)
    page.rotate(1.2, expand=True, fillcolor=255).save(tmp_path / "gate.png", dpi=(200, 200))
    text, scan = read_document(tmp_path / "gate.png").splitlines(), scan_of(tmp_path / "gate.png")
    assert text[0] == "Harbour Depot gate journal of 14.07.2026" and "Oybek Rajabov came in at 08:47" in text
    assert text[-1].startswith("Botir Ergashov went out at") and len(text) in scan.doubts           # the spoilt hour is never taken on trust
    assert not any(c.isdigit() for n, ws in scan.doubts.items() if n != len(text) for w in ws for c in w)
