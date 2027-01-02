# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Roadmap 1.4, B1-B3: the date, the UTC offset and the currency of a fact must be the ones its
document gives for the quoted line, not only somewhere plausible.

Each test takes a genuine reference fact, changes one value a model could get wrong and checks that
the fact is held back (or, for a field no rule needs, cleared); the genuine fact stays admissible.
The reference passing every check is `test_reference_extraction_passes_field_checks`."""
import copy

import pytest

from alibi import graph
from alibi.extract import normalise
from alibi.rules import quarantine_unsupported
from alibi.source_values import currencies_in, dates_in, zones_in
from tests.test_money_checks import STATEMENT, SWIFT, check, fact, registry, text

ACCESS_LOG = "16_access_control_log_HQ_2026-03-12"
INTERVIEW = "21_interview_timur_saidov_2026-04-15"
VPN_LOG = "28_vpn_gateway_session_log"


def reasons(out):
    return " ".join(out["quarantine"])


def moved(ev, date=None, offset=None):
    ev = copy.deepcopy(ev)
    day, rest = ev["at"][:10], ev["at"][10:]
    if date:
        day = date
    if offset:
        rest = rest[:-6] + offset
    ev["at"] = day + rest
    return ev


# --- dates ---

def test_a_statement_row_must_keep_its_own_date():
    ev = fact(STATEMENT, "PAYMENT", "02.03.2026")
    assert check(STATEMENT, ev)["admissible"]
    out = check(STATEMENT, moved(ev, date="2026-03-09"))
    assert not out["admissible"] and "date 2026-03-09 is not the date the document gives" in reasons(out)


def test_a_log_row_without_a_date_takes_the_date_of_its_header():
    """'08:51:07  0003  KARIMOVA D.' has no date; the log header says 12.03.2026."""
    ev = fact(ACCESS_LOG, "BADGE_IN", "08:51:07")
    assert check(ACCESS_LOG, ev)["admissible"]
    out = check(ACCESS_LOG, moved(ev, date="2026-03-13"))
    assert not out["admissible"] and "date 2026-03-13" in reasons(out)


def test_an_answer_takes_the_date_of_the_question_before_it():
    """'I left the office at about 16:00' answers 'Walk me through Thursday, 2 April.'"""
    ev = fact(INTERVIEW, "DEPARTURE", "I left the office")
    assert check(INTERVIEW, ev)["admissible"]
    assert not check(INTERVIEW, moved(ev, date="2026-04-03"))["admissible"]


# --- UTC offsets ---

def test_an_invented_offset_on_a_local_statement_is_held_back():
    ev = fact(STATEMENT, "PAYMENT", "02.03.2026")
    out = check(STATEMENT, moved(ev, offset="+00:00"))
    assert not out["admissible"] and "UTC offset +00:00" in reasons(out)


def test_a_utc_log_read_as_local_time_is_held_back():
    """The VPN appliance logs in UTC. 18:40 read as Tashkent time would move the session by 5 h,
    the trap the demo case is built around (`test_utc_trap_would_fool_a_naive_engine`)."""
    ev = fact(VPN_LOG, "VPN_LOGIN", "2026-04-02 18:40:11")
    assert check(VPN_LOG, ev)["admissible"]
    out = check(VPN_LOG, moved(ev, offset="+05:00"))
    assert not out["admissible"] and "UTC offset +05:00" in reasons(out)


def test_a_time_given_in_another_city_keeps_that_citys_offset():
    """'around 21:40 Istanbul time': +03:00 is supported, the case default +05:00 is not needed."""
    ev = fact(INTERVIEW, "VPN_LOGIN", "From the hotel")
    assert ev["at"].endswith("+03:00") and check(INTERVIEW, ev)["admissible"]
    assert not check(INTERVIEW, moved(ev, offset="+04:00"))["admissible"]


def test_a_date_only_record_is_not_checked_for_an_offset():
    """A record with only a date gets 12:00 in the case time zone and 12 h precision: its offset
    is not a claim of the document, so a UTC-declared document does not reject it."""
    ev = fact(SWIFT, "PAYMENT", ":32A:260331")
    ev["at"], ev["precision_min"] = "2026-03-31", 720
    assert check(SWIFT, ev)["admissible"]


# --- currencies ---

def test_a_currency_the_document_does_not_give_is_held_back():
    ev = fact(STATEMENT, "PAYMENT", "02.03.2026")
    ev["currency"] = "EUR"
    out = check(STATEMENT, ev)
    assert not out["admissible"] and "currency EUR is not supported by the source" in reasons(out)


def test_the_currency_on_the_quoted_line_wins_over_the_rest_of_the_document():
    ev = fact(SWIFT, "PAYMENT", ":32A:260331")
    ev["currency"] = "AED"          # the message names a Dubai payer, but the line says USD
    assert not check(SWIFT, ev)["admissible"]


def test_a_currency_on_an_event_that_is_not_about_money_is_cleared():
    ev = fact(ACCESS_LOG, "BADGE_IN", "08:51:07")
    ev["currency"] = "EUR"
    res = normalise({"events": [ev]}, ACCESS_LOG, text(ACCESS_LOG), registry())
    out = res["events"][0]
    assert out["admissible"] and out["currency"] is None
    assert any("currency=EUR not found in the source, cleared" in w for w in res["warnings"])


# --- the rules' own guard ---

@pytest.mark.parametrize("field", ["date", "tz"])
def test_rules_move_an_event_whose_date_or_offset_failed_even_if_marked_admissible(tmp_path, field):
    db = graph.connect(tmp_path / "x.rl")
    try:
        graph.init_schema(db)
        db.execute("CREATE (:Event {id: 'ev:x', kind: 'BADGE_IN', basis: 'record', grounded: true, admissible: true, "
                   "unverified: [$f], at: datetime('2026-04-02T19:00:00+05:00'), precision_min: 0})", {"f": field})
        quarantine_unsupported(db)
        assert graph.q(db, "MATCH (e:Event {id: 'ev:x'}) RETURN count(e) AS n")[0]["n"] == 0
    finally:
        db.close()


# --- the readers ---

@pytest.mark.parametrize("s,expected", [
    ("02.03.2026  11:40", {(2026, 3, 2)}),
    ("Sent: 30.03.2026 08:14 UTC", {(2026, 3, 30)}),
    (":32A:260330USD136500,00", {(2026, 3, 30)}),
    ("Boarding pass scanned at gate B4: 02APR2026 17:12", {(2026, 4, 2)}),
    ("Walk me through Thursday, 2 April.", {(None, 4, 2)}),
    ("On the 12th of March.", {(None, 3, 12), (None, None, 12)}),
    ("March 16, 2026", {(2026, 3, 16)}),
    ("16 марта 2026", {(2026, 3, 16)}),
    ("DTSTART:20260310T090000", {(2026, 3, 10)}),
    ("2026-04-02 18:40:11 | t.saidov", {(2026, 4, 2)}),
    ("12 decisions, INC-2026-0412, 10.8.0.11, 10 March 11:00", {(None, 3, 10)}),
])
def test_dates_are_read_in_the_forms_the_case_uses(s, expected):
    assert dates_in(s) == expected


@pytest.mark.parametrize("s,expected", [
    ("Time zone: UTC+05:00", {"+05:00"}),
    ("# ALL TIMESTAMPS IN UTC (appliance default)", {"+00:00"}),
    ("16.03.2026 at 11:00 (GST, UTC+04:00)", {"+04:00"}),
    ("around 21:40 Istanbul time", {"+03:00"}),
    ("02APR2026 17:12 (TAS local)", {"+05:00"}),
    ("2026-04-02T18:40:11+03:00", {"+03:00"}),
    ("18:40:11Z", {"+00:00"}),
    ("meeting 10:15-10:45, fields: ts_utc", set()),
])
def test_offsets_are_read_only_where_a_document_states_them(s, expected):
    assert zones_in(s) == expected


@pytest.mark.parametrize("s,expected", [
    ("Currency: USD", {"USD"}),
    (":32A:260330USD136500,00", {"USD"}),
    ("he paid 5,000 dollars", {"USD"}),
    ("Amount KZT", {"KZT"}),
    ("1 000 000 so'm", {"UZS"}),
    ("try again later", set()),
])
def test_currencies_are_read_as_codes_symbols_and_words(s, expected):
    assert currencies_in(s) == expected


@pytest.mark.parametrize("time", ["09:06:41", "12:46:19"])
def test_a_quote_found_on_several_lines_is_grounded_on_the_line_with_the_event_time(time):
    """'0015  USMONOV J.  MAIN-TURNSTILE-2  IN' is on the 09:06:41 and the 12:46:19 rows. A model that
    quotes the row without its time is grounded on the row its time is on, not always on the first one
    (which held back the 12:46:19 entry for a time 'not stated near the quote')."""
    ev = fact(ACCESS_LOG, "BADGE_IN", time)
    ev["quote"] = ev["quote"].split("  ", 1)[1]
    out = check(ACCESS_LOG, ev)
    assert text(ACCESS_LOG).splitlines()[out["line"] - 1].startswith(time)
    assert out["admissible"], out["quarantine"]


def test_a_repeated_quote_with_no_matching_time_is_still_held_back():
    ev = fact(ACCESS_LOG, "BADGE_IN", "12:46:19")
    ev["quote"], ev["at"] = ev["quote"].split("  ", 1)[1], ev["at"].replace("12:46:19", "15:30:00")
    out = check(ACCESS_LOG, ev)
    assert not out["admissible"] and "time not stated near the quote" in reasons(out)


@pytest.mark.parametrize("at,window,stated", [
    ("2026-03-12T16:22:00+05:00", "12.03.2026  16:22  49,800.00", True),
    ("2026-03-12T16:22:05+05:00", "2026-03-12 16:22:05  EventID 4624", True),
    ("2026-03-12T16:22:00+05:00", "Time:16:22", True),
    ("2026-03-12T16:22:00+05:00", "paid at 16.22.", True),
    ("2026-04-02T17:12:00+05:00", "02APR2026T1712", True),
    ("2026-03-12T16:22:00+05:00", "at 4:22 pm", True),
    ("2026-03-12T16:22:00+05:00", "at 4.22 pm", True),
    ("2026-03-12T16:22:00+05:00", "at 4.22 am", False),
    ("2026-03-12T16:22:00+05:00", "at 1622 hours", True),
    ("2026-03-12T16:22:00+05:00", "в 16 часов 22 минуты", True),
    ("2026-03-12T16:22:00+05:00", "в 16-22 ушёл", True),
    ("2026-03-12T16:22:00+05:00", "invoice 16-22 of March", False),
    ("2026-03-12T16:22:00+05:00", "1622 boxes", False),
    ("2026-03-12T13:30:00+05:00", "09:13:30  0012  SAIDOV T.", False),     # minutes:seconds of another time
    ("2026-03-12T15:30:00+05:00", "09:13:30  0012  SAIDOV T.", False),     # 3:30 inside 13:30
    ("2026-03-12T12:03:00+05:00", "12.03.2026  10:05", False),             # a date, not a time
    ("2026-03-12T03:20:00+05:00", "12.03.2026", False),
])
def test_a_time_is_stated_only_as_a_time_of_its_own(at, window, stated):
    from alibi.extract import time_stated
    assert time_stated(at, window) is stated


@pytest.mark.parametrize("kind, day, bad", [
    ("DENIAL", "2026-11-05", []),           # said on the day of the statement, though its line names another day
    ("DENIAL", "2026-11-07", ["date"]),     # a day the document does not give
    ("MEETING", "2026-11-05", ["date"]),    # what happened is dated by its own line
])
def test_a_denial_is_dated_by_the_day_it_is_said(kind, day, bad):
    from alibi.extract import check_fields
    text = "STATEMENT\nDate: 5 November 2026\n\nI do not know her, I saw her once, on 6 October 2026."
    ev = {"kind": kind, "at": day + "T12:00:00+05:00", "precision_min": 720, "quote": "I do not know her, I saw her once, on 6 October 2026."}
    assert check_fields(ev, text.splitlines(), text, 4) == bad
