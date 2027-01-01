# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Rule coverage matrix (plan 2.0, 17.2; D40): six situations for every rule query and for R10.

    positive     the pattern is there: the rule fires
    benign       it looks similar and has an innocent reading: silent
    boundary     both sides of a threshold
    ambiguous    the records allow an innocent reading: silent, the doubt goes to the person
    missing      a fact the rule needs is not in the case: silent
    quarantined  the same pattern rests on a fact that was held back: silent, and the fact is in the review zone

Each case is the positive graph of the rule with one change. `python scripts/rule_coverage.py` writes
the table to reports/rule_coverage.md. More cases per rule: test_rules_unit.py, test_rules_negative.py."""
from pathlib import Path

import pytest

from alibi import graph
from alibi.rules import (R1, R2_BADGE, R2_INTERVAL, R3, R4_KICKBACK, R4_LOOP, R5, R6, R7, R8, R9, RULES, corroborate,
                         run_rules, write_findings)

KINDS = ("positive", "benign", "boundary", "ambiguous", "missing", "quarantined")
REPORT = Path(__file__).resolve().parent.parent / "reports" / "rule_coverage.md"


def at(day, hhmm="10:00", tz="+05:00"):
    return f"2026-03-{day:02d}T{hhmm}:00{tz}"


def node(db, label, nid, **props):
    db.execute(f"CREATE (n:{label} {{id: $id, name: $id}}) SET n += $props", {"id": nid, "props": props})


def event(db, eid, kind, when, links=(), basis="record", physical=False, end_at=None, **props):
    db.execute("CREATE (e:Event {id: $id, kind: $kind, at: datetime($at), basis: $basis, physical: $physical, precision_min: 0, "
               "admissible: true, grounded: true, derived: false}) SET e += $props "
               "WITH e WHERE $end IS NOT NULL SET e.end_at = datetime($end)",
               {"id": eid, "kind": kind, "at": when, "basis": basis, "physical": physical, "props": props, "end": end_at})
    for rel, target, *role in links:
        link(db, eid, rel, target, **({"role": role[0], "physical": True} if role else {}))


def link(db, a, rel, b, **props):
    db.execute(f"MATCH (x {{id: $a}}), (y {{id: $b}}) CREATE (x)-[r:{rel}]->(y) SET r += $props", {"a": a, "b": b, "props": props})


def fact(db, a, rel, b, doc="doc:reg"):
    link(db, a, rel, b, doc=doc, quote="q", line=1, admissible=True, grounded=True)


def do(cypher, **params):
    return lambda db: db.execute(cypher, params)


def change(eid, **props):
    """Set properties of one event; `at` is a time."""
    def run(db):
        when = props.get("at")
        db.execute("MATCH (e:Event {id: $id}) SET e += $p", {"id": eid, "p": {k: v for k, v in props.items() if k != "at"}})
        if when:
            db.execute("MATCH (e:Event {id: $id}) SET e.at = datetime($at)", {"id": eid, "at": when})
            db.execute("MATCH ()-[p:PAID {event_id: $id}]->() SET p.at = datetime($at)", {"id": eid, "at": when})
        if "amount" in props or "currency" in props:
            db.execute("MATCH ()-[p:PAID {event_id: $id}]->() SET p += $p",
                       {"id": eid, "p": {k: props[k] for k in ("amount", "currency") if k in props}})
    return run


def hold(eid):
    return do("MATCH (e:Event {id: $id}) SET e.admissible = false", id=eid)


def hold_relation(rel):
    return do(f"MATCH ()-[r:{rel}]->() SET r.admissible = false")


# --- the positive graph of every rule ---
def travel(db):
    node(db, "Person", "person:x")
    node(db, "Location", "loc:tashkent", lat=41.31, lon=69.28)
    node(db, "Location", "loc:dubai", lat=25.20, lon=55.27)
    for eid, loc, hhmm in (("a", "loc:tashkent", "09:00"), ("b", "loc:dubai", "10:40")):
        event(db, eid, "SIGNATURE", at(12, hhmm), [("INVOLVES", "person:x", "signer"), ("AT", loc)], physical=True)


def badge(db):
    node(db, "Person", "person:x")
    node(db, "Person", "person:w")
    node(db, "Location", "loc:hq", access_controlled=True)
    node(db, "Document", "doc:int", doc_type="interview")
    for eid, kind, hhmm in (("in", "BADGE_IN", "09:00"), ("out", "BADGE_OUT", "18:00")):
        event(db, eid, kind, at(12, hhmm), [("INVOLVES", "person:x", "holder"), ("AT", "loc:hq")])
    event(db, "said", "MEETING", at(12, "19:30"), [("INVOLVES", "person:x", "attendee"), ("AT", "loc:hq"), ("CLAIMED_BY", "person:w")],
          basis="testimony", physical=True)
    link(db, "said", "SOURCED_FROM", "doc:int", quote="q", line=1)


def flight(db):
    node(db, "Person", "person:x")
    node(db, "Location", "flight:hy1")
    node(db, "Location", "loc:hq")
    event(db, "flight", "FLIGHT", at(12, "08:30"), [("INVOLVES", "person:x", "passenger"), ("AT", "flight:hy1")], physical=True,
          end_at=at(12, "10:20"), interval_scope="site")
    event(db, "login", "LOGIN", at(12, "09:30"), [("INVOLVES", "person:x", "credential"), ("AT", "loc:hq")], physical=True)


def early_payment(db):
    db.execute("CREATE (:Organization {id: 'org:v', name: 'V', registered_on: date('2026-03-15')})")
    event(db, "pay", "PAYMENT", at(10), [("INVOLVES", "org:v", "payee")], amount=1000.0, currency="USD")


def transfer(db, eid, src, dst, amount, day):
    event(db, eid, "PAYMENT", at(day), [("FROM_ACCOUNT", src), ("TO_ACCOUNT", dst)], amount=float(amount), currency="USD")


def accounts(db):
    for x in "abc":
        node(db, "Organization", f"org:{x}")
        node(db, "Account", f"acct:{x}")
        fact(db, f"org:{x}", "HOLDS", f"acct:{x}")


def loop(db):
    accounts(db)
    transfer(db, "p1", "acct:a", "acct:b", 100_000, 1)
    transfer(db, "p2", "acct:b", "acct:c", 95_000, 3)
    transfer(db, "p3", "acct:c", "acct:a", 90_000, 5)


def approval(db, eid, day, amount, payee="org:b"):
    event(db, eid, "APPROVAL", at(day, "09:00"), [("INVOLVES", "person:p", "approver"), ("INVOLVES", payee, "payee")],
          amount=float(amount), currency="USD")


def kickback(db):
    accounts(db)
    node(db, "Person", "person:p")
    node(db, "Account", "acct:p")
    fact(db, "person:p", "HOLDS", "acct:p")
    approval(db, "ok", 1, 50_000)
    transfer(db, "p1", "acct:a", "acct:b", 50_000, 2)
    transfer(db, "k1", "acct:b", "acct:p", 5_000, 6)


def two_stories(db):
    for p in ("person:x", "person:w1", "person:w2"):
        node(db, "Person", p)
    for d, eid, who, hhmm in (("doc:1", "a", "person:w1", "14:00"), ("doc:2", "b", "person:w2", "16:00")):
        node(db, "Document", d, doc_type="interview")
        event(db, eid, "MEETING", at(12, hhmm), [("INVOLVES", "person:x", "attendee"), ("CLAIMED_BY", who)], basis="testimony", topic="meeting:m1")
        link(db, eid, "SOURCED_FROM", d, quote="q", line=1)


def conflict(db):
    node(db, "Person", "person:p")
    node(db, "Person", "person:s")
    node(db, "Organization", "org:b")
    fact(db, "person:p", "RELATED_TO", "person:s")
    fact(db, "person:s", "DIRECTOR_OF", "org:b")
    approval(db, "ok", 10, 10_000)


def declared(day, hhmm="09:00", precision=0):
    return lambda db: event(db, "decl", "INTEREST_DECLARATION", at(day, hhmm),
                            [("INVOLVES", "person:p", "party"), ("INVOLVES", "org:b", "subject")], precision_min=precision)


def split(db):
    node(db, "Person", "person:p", approval_limit_usd=50000.0)
    node(db, "Organization", "org:b")
    approval(db, "ap1", 1, 49_000)
    approval(db, "ap2", 5, 48_500)


def usb(db):
    node(db, "File", "file:t", classification="CONFIDENTIAL")
    node(db, "Device", "device:ws1", kind="workstation")
    node(db, "Device", "device:u1", kind="usb", serial="U1")
    for p in ("person:c", "person:o"):
        node(db, "Person", p)
    fact(db, "device:u1", "ISSUED_TO", "person:o")
    event(db, "fa", "FILE_ACCESS", at(12, "19:00"), [("TOUCHES", "file:t"), ("ON_DEVICE", "device:ws1"), ("INVOLVES", "person:c", "credential")])
    event(db, "um", "USB_MOUNT", at(12, "19:05"), [("ON_DEVICE", "device:ws1"), ("ON_DEVICE", "device:u1")])


def denial(db):
    node(db, "Person", "person:c")
    node(db, "Organization", "org:t")
    node(db, "Document", "doc:int", doc_type="interview")
    node(db, "Document", "doc:reg", doc_type="register")
    event(db, "deny", "DENIAL", at(12), [("CLAIMED_BY", "person:c")], basis="testimony")
    link(db, "deny", "SOURCED_FROM", "doc:int", quote="I own nothing in T", line=4)
    link(db, "deny", "DENIES", "org:t", relation="OWNS")
    fact(db, "person:c", "OWNS", "org:t")


def gone(eid):
    return do("MATCH (e:Event {id: $id}) OPTIONAL MATCH ()-[p:PAID {event_id: $id}]->() DELETE p DETACH DELETE e", id=eid)


def unlink(rel):
    return do(f"MATCH ()-[r:{rel}]->() DELETE r")


# rule query -> its positive graph and the cases: (kind, what is different, change, findings expected)
MATRIX = {
    "R1": (R1, travel, [
        ("positive", "Tashkent, then Dubai 100 minutes later", None, 1),
        ("benign", "seven hours between the records: a flight fits", change("b", at=at(12, "16:00")), 0),
        ("boundary", "4 h 20 min: 7 minutes less than the fastest trip", change("b", at=at(12, "13:20")), 1),
        ("boundary", "4 h 30 min: the fastest trip fits", change("b", at=at(12, "13:30")), 0),
        ("ambiguous", "both times are only approximate (+/-2 h)", do("MATCH (e:Event) SET e.precision_min = 120"), 0),
        ("missing", "the second place has no coordinates", do("MATCH (l:Location {id: 'loc:dubai'}) REMOVE l.lat"), 0),
        ("quarantined", "the Dubai record was held back", hold("b"), 0)]),
    "R2 badge log": (R2_BADGE, badge, [
        ("positive", "placed in the building 90 minutes after the last exit", None, 1),
        ("benign", "placed there between entry and exit", change("said", at=at(12, "12:00")), 0),
        ("boundary", "leaving at 17:44 claimed, exit at 18:00: 16 minutes", change("said", at=at(12, "17:44"), kind="DEPARTURE"), 1),
        ("boundary", "leaving at 17:45 claimed: 15 minutes, within tolerance", change("said", at=at(12, "17:45"), kind="DEPARTURE"), 0),
        ("ambiguous", "an entry with no exit recorded after it: the person may still be inside", gone("out"), 0),
        ("ambiguous", "an exit with no entry recorded before it, placed there earlier",
         lambda db: (gone("in")(db), change("said", at=at(12, "12:00"))(db)), 0),
        ("ambiguous", "left at 12:00 as claimed, came back, left again at 18:00", lambda db: (
            event(db, "out0", "BADGE_OUT", at(12, "12:00"), [("INVOLVES", "person:x", "holder"), ("AT", "loc:hq")]),
            event(db, "in2", "BADGE_IN", at(12, "13:00"), [("INVOLVES", "person:x", "holder"), ("AT", "loc:hq")]),
            change("said", at=at(12, "12:03"), kind="DEPARTURE")(db)), 0),
        ("ambiguous", "came back after the last recorded exit, no later exit recorded", lambda db: (
            event(db, "in2", "BADGE_IN", at(12, "18:30"), [("INVOLVES", "person:x", "holder"), ("AT", "loc:hq")]),
            change("said", at=at(12, "20:00"), kind="DEPARTURE")(db)), 0),
        ("missing", "no badge records that day", change("said", at=at(13, "19:30")), 0),
        ("quarantined", "the statement was held back", hold("said"), 0)]),
    "R2 interval": (R2_INTERVAL, flight, [
        ("positive", "login at the office during the owner's flight", None, 1),
        ("benign", "login after landing", change("login", at=at(12, "10:40")), 0),
        ("boundary", "login in the minute of landing", change("login", at=at(12, "10:20")), 1),
        ("boundary", "login one minute after landing", change("login", at=at(12, "10:21")), 0),
        ("ambiguous", "the login time is approximate and reaches past landing", change("login", at=at(12, "10:15"), precision_min=10), 0),
        ("ambiguous", "the flight record gives a day, not a time", change("flight", precision_min=720), 0),
        ("missing", "the flight has no landing time", do("MATCH (e:Event {id: 'flight'}) REMOVE e.end_at"), 0),
        ("quarantined", "the flight record was held back", hold("flight"), 0)]),
    "R3": (R3, early_payment, [
        ("positive", "paid five days before the company was registered", None, 1),
        ("benign", "paid after the registration", change("pay", at=at(20)), 0),
        ("benign", "the founders file at a notary before the day of registration", change("pay", kind="IN_PERSON_FILING"), 0),
        ("boundary", "a record of the day before, no time given", change("pay", at=at(14, "12:00"), precision_min=720), 1),
        ("boundary", "the registration day itself", change("pay", at=at(15, "00:00")), 0),
        ("ambiguous", "'about 14 March', +/-2 days: may be after the registration", change("pay", at=at(14, "12:00"), precision_min=2880), 0),
        ("missing", "the registration date is not known", do("MATCH (o:Organization) REMOVE o.registered_on"), 0),
        ("quarantined", "the payment was held back", hold("pay"), 0)]),
    "R4 round trip": (R4_LOOP, loop, [
        ("positive", "A pays B, B pays C, C pays A within five days", None, 1),
        ("benign", "B sends far more than it received: other money", change("p2", amount=400_000.0), 0),
        ("boundary", "the last hop 45 days after the first", change("p3", at="2026-04-15T10:00:00+05:00"), 1),
        ("boundary", "the last hop 46 days after the first", change("p3", at="2026-04-16T10:00:00+05:00"), 0),
        ("ambiguous", "one hop in another currency, no exchange rate in the case", change("p2", currency="UZS"), 0),
        ("missing", "the payment that closes the loop is absent", gone("p3"), 0),
        ("quarantined", "one of the payments was held back", hold("p2"), 0)]),
    "R4 kickback": (R4_KICKBACK, kickback, [
        ("positive", "a paid vendor sends money to the approver's own account", None, 1),
        ("benign", "the vendor's transfer came before the first approval",
         lambda db: (change("p1", at=at(1, "07:00"))(db), change("k1", at=at(1, "08:00"))(db)), 0),
        ("boundary", "90 days after the first approval", change("k1", at="2026-05-30T09:00:00+05:00"), 1),
        ("boundary", "91 days after it", change("k1", at="2026-05-31T09:00:00+05:00"), 0),
        ("ambiguous", "the vendor had received nothing yet: its own money", change("p1", at=at(8)), 0),
        ("missing", "the holder of the receiving account is not known",
         do("MATCH (:Person)-[h:HOLDS]->(:Account {id: 'acct:p'}) DELETE h"), 0),
        ("quarantined", "the record of who holds the account was held back",
         do("MATCH (:Person)-[h:HOLDS]->(:Account {id: 'acct:p'}) SET h.admissible = false"), 0)]),
    "R5": (R5, two_stories, [
        ("positive", "two people give times two hours apart", None, 1),
        ("benign", "they speak of two different meetings", change("b", topic="meeting:m2"), 0),
        ("boundary", "11 minutes apart", change("b", at=at(12, "14:11")), 1),
        ("boundary", "10 minutes apart, within tolerance", change("b", at=at(12, "14:10")), 0),
        ("ambiguous", "both said 'around' (+/-60 min)", do("MATCH (e:Event) SET e.precision_min = 60"), 0),
        ("missing", "nothing says they mean the same meeting", do("MATCH (e:Event) REMOVE e.topic"), 0),
        ("quarantined", "one statement was held back", hold("b"), 0)]),
    "R6": (R6, conflict, [
        ("positive", "approved a payment to a relative's company, nothing declared", None, 1),
        ("benign", "the interest was declared before", declared(1), 0),
        ("boundary", "declared a minute after the approval", declared(10, "09:01"), 1),
        ("boundary", "declared in the same minute", declared(10, "09:00"), 0),
        ("ambiguous", "declared on the same day, no time given", declared(10, "12:00", 720), 0),
        ("missing", "no record that the two people are related", unlink("RELATED_TO"), 0),
        ("quarantined", "the record of the relationship was held back", hold_relation("RELATED_TO"), 0)]),
    "R7": (R7, split, [
        ("positive", "49,000 and 48,500 in four days, limit 50,000", None, 1),
        ("positive", "a later approval outside the window does not hide the split", lambda db: approval(db, "ap3", 30, 47_000), 1),
        ("benign", "the second payment is far below the limit", change("ap2", amount=12_000.0), 0),
        ("boundary", "14 days apart", change("ap2", at=at(15, "09:00")), 1),
        ("boundary", "15 days apart", change("ap2", at=at(16, "09:00")), 0),
        ("ambiguous", "amounts in UZS against a limit in USD", do("MATCH (e:Event) SET e.currency = 'UZS'"), 0),
        ("ambiguous", "the currency of one approval is not stated", do("MATCH (e:Event {id: 'ap2'}) REMOVE e.currency"), 0),
        ("missing", "the approver's limit is not known", do("MATCH (p:Person) REMOVE p.approval_limit_usd"), 0),
        ("quarantined", "one approval was held back", hold("ap2"), 0)]),
    "R8": (R8, usb, [
        ("positive", "confidential file opened, stick mounted 5 minutes later", None, 1),
        ("benign", "the file is public", do("MATCH (f:File) SET f.classification = 'PUBLIC'"), 0),
        ("boundary", "mounted 15 minutes later", change("um", at=at(12, "19:15")), 1),
        ("boundary", "mounted 16 minutes later", change("um", at=at(12, "19:16")), 0),
        ("ambiguous", "the time of the mount is approximate (+/-2 h)", change("um", precision_min=120), 0),
        ("missing", "the file has no classification", do("MATCH (f:File) REMOVE f.classification"), 0),
        ("quarantined", "the mount record was held back", hold("um"), 0)]),
    "R9": (R9, denial, [
        ("positive", "denies owning shares, a register lists them", None, 1),
        ("benign", "the register lists shares in another company", lambda db: (
            node(db, "Organization", "org:other"), unlink("OWNS")(db), fact(db, "person:c", "OWNS", "org:other")), 0),
        ("boundary", "denies directing the company, is recorded as its owner",
         do("MATCH ()-[d:DENIES]->() SET d.relation = 'DIRECTOR_OF'"), 0),
        ("ambiguous", "only another interview says so: one word against another", do("MATCH (d:Document {id: 'doc:reg'}) SET d.doc_type = 'interview'"), 0),
        ("missing", "the kind of the source document is not known", do("MATCH (d:Document {id: 'doc:reg'}) REMOVE d.doc_type"), 0),
        ("quarantined", "the ownership record was held back", hold_relation("OWNS"), 0)]),
}


def two_findings(db):
    node(db, "Person", "person:x")
    for d, sha in (("doc:a", "a" * 64), ("doc:b", "b" * 64)):
        node(db, "Document", d, sha256=sha)
    for n, d, hhmm in ((1, "doc:a", "10:00"), (2, "doc:b", "15:00")):
        event(db, f"e{n}", "OTHER", at(12, hhmm))
        link(db, f"e{n}", "SOURCED_FROM", d, quote="q", line=1)
        db.execute("CREATE (:Finding {id: $id, rule: 'Rx', title: $id})", {"id": f"f{n}"})
        link(db, f"f{n}", "EVIDENCE", f"e{n}")
        link(db, f"f{n}", "IMPLICATES", "person:x")


# R10 reads findings, not facts. Expected: (links, of them independent)
R10_CASES = [
    ("positive", "same person, same day, two documents", None, (1, 1)),
    ("benign", "same person, weeks apart", change("e2", at=at(28)), (0, 0)),
    ("boundary", "24 hours apart", change("e2", at=at(13, "10:00")), (1, 1)),
    ("boundary", "24 hours and a minute apart", change("e2", at=at(13, "10:01")), (0, 0)),
    ("ambiguous", "the second document is a copy of the first: related, not independent",
     do("MATCH (d:Document) SET d.sha256 = $s", s="a" * 64), (1, 0)),
    ("missing", "the source of one finding is not known: related, not independent",
     do("MATCH (:Event {id: 'e2'})-[s:SOURCED_FROM]->() DELETE s"), (1, 0)),
]
CASES = [pytest.param(rule, build, kind, edit, want, id=f"{name.replace(' ', '_')}-{kind}-{n}")
         for name, (rule, build, rows) in MATRIX.items() for n, (kind, _, edit, want) in enumerate(rows)]


@pytest.fixture
def db(tmp_path):
    d = graph.connect(tmp_path / "m.rl")
    graph.init_schema(d)
    yield d
    d.close()


@pytest.mark.parametrize("rule,build,kind,edit,want", CASES)
def test_rule_case(db, rule, build, kind, edit, want):
    build(db)
    if edit:
        edit(db)
    graph.enrich(db)                                   # PAID edges and on-site intervals, as an import derives them
    if kind == "quarantined":                          # the pattern would be there if the held fact were read
        assert graph.q(db, "MATCH (x:Quarantine) RETURN count(x) AS n")[0]["n"] == 0
    found = run_rules(db, [rule])
    assert len(found) == want, [f["title"] for f in found]
    if kind == "quarantined":
        assert graph.q(db, "MATCH (x:Quarantine) RETURN count(x) AS n")[0]["n"] >= 1


@pytest.mark.parametrize("kind,edit,want", [pytest.param(k, e, w, id=f"R10-{k}-{n}") for n, (k, _, e, w) in enumerate(R10_CASES)])
def test_r10_case(db, kind, edit, want):
    two_findings(db)
    if edit:
        edit(db)
    corroborate(db)
    rows = graph.q(db, "MATCH (:Finding)-[c:CORROBORATES]->(:Finding) RETURN c.independent AS i")
    assert (len(rows), sum(r["i"] is True for r in rows)) == want


def test_r10_quarantined(db):
    """Two findings share an approval; once it is held back, neither the findings nor their link remain."""
    split(db)
    node(db, "Person", "person:s")
    fact(db, "person:p", "RELATED_TO", "person:s")
    fact(db, "person:s", "DIRECTOR_OF", "org:b")
    write_findings(db, run_rules(db))
    count = "MATCH (f:Finding) OPTIONAL MATCH (f)-[c:CORROBORATES]->() RETURN count(DISTINCT f) AS f, count(c) AS c"
    assert graph.q(db, count) == [{"f": 2, "c": 1}]
    hold("ap1")(db)
    hold("ap2")(db)
    write_findings(db, run_rules(db))
    assert graph.q(db, count) == [{"f": 0, "c": 0}]


def table() -> str:
    """The matrix as Markdown: one row per case, in the order above."""
    r10 = [("R10", k, what, f"{n} link(s), {i} independent") for k, what, _, (n, i) in R10_CASES]
    r10.append(("R10", "quarantined", "the shared approval was held back", "no findings, no link"))
    rows = [(name, k, what, "fires" if want else "silent") for name, (_, _, cases) in MATRIX.items() for k, what, _, want in cases] + r10
    head = [f"# Rule coverage matrix\n\nWritten by `python scripts/rule_coverage.py` from `tests/test_rule_matrix.py`, where each row is a "
            f"test.\n{len(rows)} cases, {len(MATRIX)} rule queries and R10. These are small hand-built graphs: they show what the rules "
            "do,\nnot how often they are right on real cases.\n",
            "| Rule | " + " | ".join(KINDS) + " |", "|---|" + "---|" * len(KINDS)]
    names = list(MATRIX) + ["R10"]
    head += [f"| {n} | " + " | ".join(str(sum(r[0] == n and r[1] == k for r in rows)) for k in KINDS) + " |" for n in names]
    head += ["", "| Rule | Case | Situation | Result |", "|---|---|---|---|"]
    return "\n".join(head + [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in rows]) + "\n"


def test_every_rule_has_all_six_cases():
    assert {id(rule) for rule, _, _ in MATRIX.values()} == {id(r) for r in RULES}       # a new rule needs its row
    for name, (_, _, rows) in MATRIX.items():
        assert {k for k, *_ in rows} == set(KINDS), name
        assert all(want >= 1 for k, _, _, want in rows if k == "positive"), name
    assert {k for k, *_ in R10_CASES} | {"quarantined"} == set(KINDS)


def test_the_committed_table_is_current():
    assert REPORT.read_text(encoding="utf-8") == table(), "run `python scripts/rule_coverage.py`"
