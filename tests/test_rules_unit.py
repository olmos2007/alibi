# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Roadmap 1.4, section 12 (audit B10): R2, R3, R5, R7, R8, R9 and R10 on small hand-built graphs.

Each rule: it fires on its pattern (positive), stays silent on a near miss with an innocent reading
(negative), and the thresholds hold at their edge (boundary). R1, R4 and R6 are in
test_rules_negative.py; all rules together on the demo case in test_engine.py. Facts are written
admissible, as write_document does."""
import pytest

from alibi import graph
from alibi.rules import R2_BADGE, R2_INTERVAL, R3, R5, R7, R8, R9, corroborate, run_rules

DAY = "2026-03-12"


@pytest.fixture
def db(tmp_path):
    d = graph.connect(tmp_path / "u.rl")
    graph.init_schema(d)
    yield d
    d.close()


def node(db, label, nid, **props):
    db.execute(f"CREATE (n:{label} {{id: $id}}) SET n += $props", {"id": nid, "props": props})


def event(db, eid, kind, at, basis="record", physical=False, precision=0, end_at=None, **props):
    db.execute("CREATE (e:Event {id: $id, kind: $kind, at: datetime($at), basis: $basis, physical: $physical, "
               "precision_min: $prec, admissible: true, grounded: true, derived: false}) SET e += $props "
               "WITH e WHERE $end IS NOT NULL SET e.end_at = datetime($end)",
               {"id": eid, "kind": kind, "at": at, "basis": basis, "physical": physical, "prec": precision,
                "props": props, "end": end_at})


def link(db, a, rel, b, **props):
    db.execute(f"MATCH (x {{id: $a}}), (y {{id: $b}}) CREATE (x)-[r:{rel}]->(y) SET r += $props",
               {"a": a, "b": b, "props": props})


def t(hhmm, day=DAY):
    return f"{day}T{hhmm}:00+05:00"


# --- R2 (a): a statement against the building's badge log ---
@pytest.fixture
def office(db):
    node(db, "Person", "person:x", name="X")
    node(db, "Person", "person:w", name="W")
    node(db, "Location", "loc:hq", name="HQ", access_controlled=True)
    node(db, "Document", "doc:int", doc_type="interview")
    for eid, kind, at in (("b:in", "BADGE_IN", "09:00"), ("b:out", "BADGE_OUT", "18:00")):
        event(db, eid, kind, t(at))
        link(db, eid, "INVOLVES", "person:x", role="holder", physical=True)
        link(db, eid, "AT", "loc:hq")
    event(db, "onsite", "ON_SITE", t("09:00"), physical=True, end_at=t("18:00"), interval_scope="site", derived=True)
    link(db, "onsite", "INVOLVES", "person:x", role="holder", physical=True)
    link(db, "onsite", "AT", "loc:hq")
    return db


def claim(db, at, kind="MEETING", precision=0, claimant="person:w", day=DAY):
    event(db, "claim", kind, t(at, day), basis="testimony", physical=kind not in ("DEPARTURE", "ARRIVAL"),
          precision=precision)
    link(db, "claim", "INVOLVES", "person:x", role="attendee", physical=True)
    link(db, "claim", "AT", "loc:hq")
    link(db, "claim", "CLAIMED_BY", claimant)
    link(db, "claim", "SOURCED_FROM", "doc:int", quote="X was in the office", line=3)


def test_r2_fires_when_a_statement_places_someone_inside_after_the_last_exit(office):
    claim(office, "19:30")
    [f] = run_rules(office, [R2_BADGE])
    assert f["facts"]["variant"] == "presence" and set(f["subjects"]) == {"person:x", "person:w"}


def test_r2_silent_when_the_statement_falls_inside_the_badge_interval(office):
    claim(office, "12:00")
    assert run_rules(office, [R2_BADGE]) == []


@pytest.mark.parametrize("precision,hits", [(0, 1), (30, 0)])
def test_r2_gives_the_statement_its_own_uncertainty(office, precision, hits):
    """'around 18:20' (+/-30 min) can still be 17:55, inside the building: no conflict."""
    claim(office, "18:20", precision=precision)
    assert len(run_rules(office, [R2_BADGE])) == hits


def test_r2_silent_on_a_day_without_badge_records(office):
    claim(office, "19:30", day="2026-03-13")
    assert run_rules(office, [R2_BADGE]) == []


@pytest.mark.parametrize("said,precision,hits", [
    ("17:00", 0, 1),      # 60 min before the last exit
    ("17:44", 0, 1),      # 16 min: just over the 15 min tolerance
    ("17:45", 0, 0),      # 15 min: within it
    ("17:00", 60, 0),     # 'around five' (+/-60 min) covers 18:00
])
def test_r2_departure_time_against_the_last_exit(office, said, precision, hits):
    claim(office, said, kind="DEPARTURE", precision=precision, claimant="person:x")
    found = run_rules(office, [R2_BADGE])
    assert len(found) == hits and all(f["facts"]["variant"] == "timing" for f in found)


# --- R2 (b): placed elsewhere during a recorded interval (flight, stay) ---
@pytest.fixture
def trip(db):
    node(db, "Person", "person:x", name="X")
    node(db, "Person", "person:w", name="W")
    node(db, "Location", "flight:hy1", name="flight HY1")
    node(db, "Location", "loc:hq", name="HQ", city="Tashkent")
    node(db, "Location", "loc:hotel", name="Hotel", city="Istanbul")
    node(db, "Location", "loc:cafe_ist", name="Cafe", city="Istanbul")
    event(db, "flight", "FLIGHT", t("08:30"), physical=True, end_at=t("10:20"), interval_scope="site")
    link(db, "flight", "INVOLVES", "person:x", role="passenger", physical=True)
    link(db, "flight", "AT", "flight:hy1")
    return db


def login(db, at, precision=0):
    event(db, "login", "LOGIN", t(at), physical=True, precision=precision)
    link(db, "login", "INVOLVES", "person:x", role="credential", physical=True)
    link(db, "login", "AT", "loc:hq")


def test_r2_fires_when_a_login_is_used_during_its_owners_flight(trip):
    login(trip, "09:30")
    [f] = run_rules(trip, [R2_INTERVAL])
    assert f["facts"]["credential_use"] and f["evidence"] == ["flight", "login"]


def test_r2_silent_after_landing(trip):
    login(trip, "10:30")
    assert run_rules(trip, [R2_INTERVAL]) == []


@pytest.mark.parametrize("precision,hits", [(0, 1), (10, 0)])
def test_r2_interval_needs_the_whole_time_window_inside(trip, precision, hits):
    """10:15 +/-10 min reaches 10:25, after landing at 10:20: it may have happened after the flight."""
    login(trip, "10:15", precision=precision)
    assert len(run_rules(trip, [R2_INTERVAL])) == hits


@pytest.mark.parametrize("place,hits", [("loc:hq", 1), ("loc:cafe_ist", 0)])
def test_r2_a_hotel_stay_conflicts_only_with_another_city(trip, place, hits):
    event(trip, "stay", "STAY", "2026-04-01T14:00:00+03:00", physical=True, end_at="2026-04-03T10:00:00+03:00",
          interval_scope="city")
    link(trip, "stay", "INVOLVES", "person:x", role="guest", physical=True)
    link(trip, "stay", "AT", "loc:hotel")
    event(trip, "seen", "MEETING", "2026-04-02T12:00:00+05:00", basis="testimony", physical=True)
    link(trip, "seen", "INVOLVES", "person:x", role="attendee", physical=True)
    link(trip, "seen", "AT", place)
    link(trip, "seen", "CLAIMED_BY", "person:w")
    found = run_rules(trip, [R2_INTERVAL])
    assert len(found) == hits
    if hits:      # only another person's statement conflicts with the record: that person is the subject
        assert found[0]["subjects"] == ["person:w"]


# --- R3: dealings with an organisation before it was registered ---
@pytest.fixture
def vendor(db):
    db.execute("CREATE (:Organization {id: 'org:v', name: 'Vendor', registered_on: date('2026-03-15')})")
    return db


def paid_to_vendor(db, at, basis="record", kind="PAYMENT"):
    event(db, "pay", kind, at, basis=basis, amount=1000.0, currency="USD")
    link(db, "pay", "INVOLVES", "org:v", role="payee")


@pytest.mark.parametrize("at,hits", [
    ("2026-03-10T10:00:00+05:00", 1),
    ("2026-03-14T23:30:00+05:00", 1),     # the day before registration
    ("2026-03-15T09:00:00+05:00", 0),     # the registration day itself
    ("2026-03-20T10:00:00+05:00", 0),
])
def test_r3_dealings_before_the_registration_date(vendor, at, hits):
    paid_to_vendor(vendor, at)
    assert len(run_rules(vendor, [R3])) == hits


def test_r3_silent_on_testimony_and_on_the_registration_itself(vendor):
    paid_to_vendor(vendor, "2026-03-10T10:00:00+05:00", basis="testimony")
    assert run_rules(vendor, [R3]) == []
    vendor.execute("MATCH (e:Event) DETACH DELETE e")
    paid_to_vendor(vendor, "2026-03-10T10:00:00+05:00", kind="REGISTRATION")
    assert run_rules(vendor, [R3]) == []


def test_r3_fires_through_an_account_the_organisation_holds(vendor):
    node(vendor, "Account", "acct:v")
    link(vendor, "org:v", "HOLDS", "acct:v", admissible=True)
    event(vendor, "pay", "PAYMENT", "2026-03-10T10:00:00+05:00", amount=1000.0, currency="USD")
    link(vendor, "pay", "TO_ACCOUNT", "acct:v")
    [f] = run_rules(vendor, [R3])
    assert f["evidence"] == ["pay"] and f["facts"]["paid_before_registration"] == ["USD 1,000"]


def test_r3_names_each_currency_it_adds_up(vendor):
    """It said 'USD 120,001,500 was paid' of 120 million soums and 1,500 dollars."""
    for eid, amount, currency in (("a", 120_000_000.0, "UZS"), ("b", 1000.0, "USD"), ("c", 500.0, "USD"), ("d", 70.0, None)):
        event(vendor, eid, "PAYMENT", "2026-03-10T10:00:00+05:00", amount=amount, currency=currency)
        link(vendor, eid, "INVOLVES", "org:v", role="payee")
    [f] = run_rules(vendor, [R3])
    assert sorted(f["facts"]["paid_before_registration"]) == ["? 70", "USD 1,500", "UZS 120,000,000"]
    assert all(x in f["explanation"] for x in ("USD 1,500", "UZS 120,000,000"))


# --- R5: statements about the same event that disagree ---
@pytest.fixture
def meeting(db):
    for p in ("person:x", "person:w1", "person:w2"):
        node(db, "Person", p, name=p[7:].upper())
    for d in ("doc:1", "doc:2"):
        node(db, "Document", d)
    node(db, "Location", "loc:a", name="A")
    node(db, "Location", "loc:b", name="B")
    return db


def account(db, eid, at, who, doc, topic="meeting:m1", precision=0, place=None, person="person:x"):
    event(db, eid, "MEETING", t(at), basis="testimony", precision=precision, topic=topic)
    link(db, eid, "INVOLVES", person, role="attendee")
    link(db, eid, "CLAIMED_BY", who)
    link(db, eid, "SOURCED_FROM", doc, quote="the meeting", line=1)
    if place:
        link(db, eid, "AT", place)


@pytest.mark.parametrize("second,precision,hits", [
    ("16:00", 0, 1),
    ("14:11", 0, 1),      # 11 min apart: over the 10 min tolerance
    ("14:10", 0, 0),      # 10 min: within it
    ("15:00", 30, 0),     # 60 min apart, but each said 'around' (+/-30 min)
])
def test_r5_two_times_for_one_meeting(meeting, second, precision, hits):
    account(meeting, "a", "14:00", "person:w1", "doc:1", precision=precision)
    account(meeting, "b", second, "person:w2", "doc:2", precision=precision)
    found = run_rules(meeting, [R5])
    assert len(found) == hits
    if hits:
        assert sorted(found[0]["evidence"]) == ["a", "b"]


def test_r5_same_time_different_place(meeting):
    account(meeting, "a", "14:00", "person:w1", "doc:1", place="loc:a")
    account(meeting, "b", "14:00", "person:w2", "doc:2", place="loc:b")
    assert len(run_rules(meeting, [R5])) == 1


def came(db, eid, at, who, doc, kind="ARRIVAL", precision=0):
    event(db, eid, kind, t(at), basis="testimony", precision=precision, topic=f"{kind.lower()}:a:2026-03-10")
    link(db, eid, "INVOLVES", "person:x", role="actor")
    link(db, eid, "CLAIMED_BY", who)
    link(db, eid, "SOURCED_FROM", doc, quote="came in", line=1)
    link(db, eid, "AT", "loc:a")


@pytest.mark.parametrize("kind", ["ARRIVAL", "DEPARTURE"])
def test_r5_a_person_can_come_and_go_twice_in_a_day(meeting, kind):
    """X says: I came at 9:45, went to the bank and came back at 15:30. W2 saw X come at 15:20."""
    came(meeting, "a", "09:45", "person:x", "doc:1", kind)
    came(meeting, "b", "15:30", "person:x", "doc:1", kind)
    assert run_rules(meeting, [R5]) == []                       # two arrivals, not two versions of one
    came(meeting, "c", "15:20", "person:w2", "doc:2", kind)
    assert run_rules(meeting, [R5]) == []                       # W2 agrees with the second


def test_r5_an_arrival_that_fits_none_of_those_told_is_still_a_conflict(meeting):
    came(meeting, "a", "09:45", "person:x", "doc:1")
    came(meeting, "b", "15:30", "person:x", "doc:1")
    came(meeting, "c", "12:00", "person:w2", "doc:2")
    found = run_rules(meeting, [R5])
    assert len(found) == 1 and sorted(found[0]["evidence"]) == ["a", "b", "c"]


def test_r5_silent_for_other_meetings_or_other_people(meeting):
    account(meeting, "a", "14:00", "person:w1", "doc:1")
    account(meeting, "b", "17:00", "person:w2", "doc:2", topic="meeting:m2")
    assert run_rules(meeting, [R5]) == []
    meeting.execute("MATCH (e:Event) DETACH DELETE e")
    account(meeting, "a", "14:00", "person:w1", "doc:1")
    account(meeting, "b", "17:00", "person:w2", "doc:2", person="person:w1")
    assert run_rules(meeting, [R5]) == []


# --- R7: split payments just under the approver's limit ---
@pytest.fixture
def approvals(db):
    node(db, "Person", "person:a", name="A", approval_limit_usd=50000.0)
    node(db, "Organization", "org:v", name="V")
    return db


def approve(db, eid, day, amount):
    event(db, eid, "APPROVAL", f"2026-03-{day:02d}T09:00:00+05:00", amount=float(amount), currency="USD")
    link(db, eid, "INVOLVES", "person:a", role="approver")
    link(db, eid, "INVOLVES", "org:v", role="payee")


@pytest.mark.parametrize("first,second,day2,hits", [
    (49000, 48500, 5, 1),
    (45000, 45000, 5, 1),     # exactly 90% of the limit: in the band
    (44999, 49000, 5, 0),     # one amount below the band: no split
    (50000, 49000, 5, 1),     # exactly the limit: allowed without co-approval
    (50001, 49000, 5, 0),     # over the limit: it needed co-approval anyway
    (49000, 48500, 15, 1),    # 14 days apart: inside the window
    (49000, 48500, 16, 0),    # 15 days: outside
])
def test_r7_band_limit_and_window(approvals, first, second, day2, hits):
    approve(approvals, "ap1", 1, first)
    approve(approvals, "ap2", day2, second)
    assert len(run_rules(approvals, [R7])) == hits


def test_r7_silent_for_a_single_approval_or_without_a_limit(approvals):
    approve(approvals, "ap1", 1, 49000)
    assert run_rules(approvals, [R7]) == []
    approve(approvals, "ap2", 3, 49000)
    approvals.execute("MATCH (p:Person {id: 'person:a'}) REMOVE p.approval_limit_usd")
    assert run_rules(approvals, [R7]) == []


@pytest.mark.parametrize("currency, hits", [("UZS", 1), ("USD", 0), ("KZT", 0), (None, 0)])
def test_r7_compares_an_amount_with_a_limit_in_its_own_currency(db, currency, hits):
    """A limit of 120 million UZS says nothing about dollars: the case has no exchange rates."""
    node(db, "Person", "person:a", name="A", approval_limit=120e6, approval_limit_currency="UZS")
    node(db, "Organization", "org:v", name="V")
    for eid, day, amount in (("ap1", 19, 118.5e6), ("ap2", 20, 117.9e6)):
        event(db, eid, "APPROVAL", f"2026-05-{day}T09:00:00+05:00", amount=amount, currency=currency)
        link(db, eid, "INVOLVES", "person:a", role="approver")
        link(db, eid, "INVOLVES", "org:v", role="payee")
    found = run_rules(db, [R7])
    assert len(found) == hits
    if hits:
        assert found[0]["title"] == "2 payments to V each just under A's UZS 120,000,000 limit"
        assert "USD" not in found[0]["explanation"]


# --- R8: confidential file opened, then removable media on the same machine ---
@pytest.fixture
def workstation(db):
    node(db, "File", "file:t", name="t.xlsx", classification="CONFIDENTIAL")
    node(db, "Device", "device:ws1", name="WS1", kind="workstation")
    node(db, "Device", "device:ws2", name="WS2", kind="workstation")
    node(db, "Device", "device:usb1", name="USB1", kind="usb", serial="U1")
    node(db, "Person", "person:c", name="C")
    node(db, "Person", "person:o", name="O")
    link(db, "device:usb1", "ISSUED_TO", "person:o", admissible=True)
    return db


def opened(db, at="19:00", precision=0):
    event(db, "fa", "FILE_ACCESS", t(at), precision=precision)
    link(db, "fa", "TOUCHES", "file:t")
    link(db, "fa", "ON_DEVICE", "device:ws1")
    link(db, "fa", "INVOLVES", "person:c", role="credential")


def mounted(db, at, ws="device:ws1"):
    event(db, "um", "USB_MOUNT", t(at))
    link(db, "um", "ON_DEVICE", ws)
    link(db, "um", "ON_DEVICE", "device:usb1")


@pytest.mark.parametrize("mount,hits", [("19:05", 1), ("19:15", 1), ("19:16", 0), ("18:59", 0)])
def test_r8_usb_mounted_within_15_minutes_after_the_file_was_opened(workstation, mount, hits):
    opened(workstation)
    mounted(workstation, mount)
    assert len(run_rules(workstation, [R8])) == hits


def test_r8_reports_the_copy_and_who_holds_the_stick(workstation):
    opened(workstation)
    mounted(workstation, "19:05")
    event(workstation, "fc", "FILE_COPY", t("19:07"))
    link(workstation, "fc", "TOUCHES", "file:t")
    link(workstation, "fc", "ON_DEVICE", "device:usb1")
    [f] = run_rules(workstation, [R8])
    assert f["evidence"] == ["fa", "um", "fc"] and f["facts"]["mismatch"] and f["facts"]["usb_owner"] == "O"


def test_r8_silent_for_a_public_file_another_machine_or_an_approximate_time(workstation):
    opened(workstation)
    mounted(workstation, "19:05", ws="device:ws2")
    assert run_rules(workstation, [R8]) == []
    workstation.execute("MATCH (e:Event) DETACH DELETE e")
    opened(workstation, precision=10)
    mounted(workstation, "19:05")
    assert run_rules(workstation, [R8]) == []
    workstation.execute("MATCH (e:Event) DETACH DELETE e")
    workstation.execute("MATCH (f:File) SET f.classification = 'PUBLIC'")
    opened(workstation)
    mounted(workstation, "19:05")
    assert run_rules(workstation, [R8]) == []


# --- R9: a denial that a record contradicts ---
@pytest.fixture
def denial(db):
    node(db, "Person", "person:c", name="C")
    node(db, "Organization", "org:t", name="T")
    node(db, "Document", "doc:int", doc_type="interview")
    node(db, "Document", "doc:reg", doc_type="register")
    node(db, "Document", "doc:int2", doc_type="interview")
    event(db, "deny", "DENIAL", t("11:00"), basis="testimony")
    link(db, "deny", "CLAIMED_BY", "person:c")
    link(db, "deny", "SOURCED_FROM", "doc:int", quote="I own nothing in T", line=4)
    return db


def test_r9_fires_when_a_register_records_what_was_denied(denial):
    link(denial, "deny", "DENIES", "org:t", relation="OWNS")
    link(denial, "person:c", "OWNS", "org:t", doc="doc:reg", quote="C: 40% of T", admissible=True)
    [f] = run_rules(denial, [R9])
    assert f["facts"]["record_doc"] == "doc:reg" and f["subjects"] == ["person:c", "org:t"]


def test_r9_silent_without_a_record_or_when_only_another_statement_says_it(denial):
    link(denial, "deny", "DENIES", "org:t", relation="OWNS")
    assert run_rules(denial, [R9]) == []
    link(denial, "person:c", "OWNS", "org:t", doc="doc:int2", quote="he owns part of T", admissible=True)
    assert run_rules(denial, [R9]) == []          # one statement against another is R5's ground, not a record


def test_r9_denying_any_device_of_a_kind(denial):
    node(denial, "Device", "device:any_usb", name="any usb stick")
    node(denial, "Device", "device:u9", name="USB U9", kind="usb")
    link(denial, "deny", "DENIES", "device:any_usb", relation="ISSUED_TO")
    link(denial, "device:u9", "ISSUED_TO", "person:c", doc="doc:reg", quote="U9 issued to C", admissible=True)
    [f] = run_rules(denial, [R9])
    assert f["subjects"] == ["person:c", "device:u9"]


# --- R10: related findings, and which of them rest on independent documents ---
@pytest.fixture
def findings(db):
    node(db, "Person", "person:x", name="X")
    for d, sha in (("doc:a", "a" * 64), ("doc:b", "b" * 64), ("doc:a_copy", "a" * 64)):
        node(db, "Document", d, sha256=sha)
    for eid, doc, at in (("e1", "doc:a", "2026-03-12T10:00:00+05:00"), ("e2", "doc:b", "2026-03-12T15:00:00+05:00"),
                         ("e3", "doc:a", "2026-03-12T11:00:00+05:00"), ("e4", "doc:a_copy", "2026-03-12T12:00:00+05:00"),
                         ("e5", "doc:b", "2026-03-20T10:00:00+05:00")):
        event(db, eid, "OTHER", at)
        link(db, eid, "SOURCED_FROM", doc, quote="q", line=1)
    return db


def finding(db, fid, evidence, subjects=("person:x",)):
    db.execute("CREATE (:Finding {id: $id, rule: 'Rx', title: $id})", {"id": fid})
    for e in evidence:
        link(db, fid, "EVIDENCE", e)
    for s in subjects:
        link(db, fid, "IMPLICATES", s)


def links(db):
    corroborate(db)
    return {(r["a"], r["b"]): r for r in graph.q(
        db, "MATCH (a:Finding)-[c:CORROBORATES]->(b:Finding) RETURN a.id AS a, b.id AS b, c.independent AS independent, "
            "c.score AS score, c.documents AS documents")}


def test_r10_same_person_same_day_other_documents_is_independent(findings):
    finding(findings, "f1", ["e1"])
    finding(findings, "f2", ["e2"])
    assert links(findings)[("f1", "f2")]["independent"] is True
    assert graph.q(findings, "MATCH (f:Finding) RETURN collect(f.corroborations) AS n")[0]["n"] == [1, 1]


def test_r10_a_shared_document_relates_findings_but_does_not_confirm_them(findings):
    """B13: two findings read from the same document fall together if it is wrong. The shared document
    links them, gives them no extra score, and does not count as a corroboration."""
    finding(findings, "f1", ["e1"])
    finding(findings, "f2", ["e2"])
    finding(findings, "f3", ["e3"])
    got = links(findings)
    assert got[("f1", "f3")]["independent"] is False and got[("f1", "f3")]["documents"] == ["doc:a"]
    assert got[("f1", "f3")]["score"] == got[("f1", "f2")]["score"] == 3     # shared entity 2 + same day 1
    n = {r["id"]: (r["c"], r["rel"]) for r in graph.q(
        findings, "MATCH (f:Finding) RETURN f.id AS id, f.corroborations AS c, f.related_findings AS rel")}
    assert n == {"f1": (1, 2), "f2": (2, 2), "f3": (1, 2)}


def test_r10_a_copy_under_another_name_is_not_an_independent_source(findings):
    finding(findings, "f1", ["e1"])
    finding(findings, "f4", ["e4"])
    assert links(findings)[("f1", "f4")]["independent"] is False


def test_r10_shared_evidence_is_related_not_independent(findings):
    finding(findings, "f1", ["e1", "e2"])
    finding(findings, "f2", ["e2"], subjects=())
    assert links(findings)[("f1", "f2")]["independent"] is False


def test_r10_a_shared_person_alone_does_not_link(findings):
    """The main suspect is in almost every finding: weeks apart, other documents, nothing else shared."""
    finding(findings, "f1", ["e1"])
    finding(findings, "f5", ["e5"])
    assert links(findings) == {}
