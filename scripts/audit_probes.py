# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""ALIBI 1.2 audit probes (AUDIT_FINDINGS.md). Run: python scripts/audit_probes.py. Works on temporary copies only."""
import copy, json, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from alibi import graph
from alibi.extract import Registry, normalise, event_id, save_raw_cache
from alibi.evaluate import _match
from alibi.pipeline import ROOT, build, ingest_new, load_reference, seed_registry, load_gazetteer
from alibi.rules import run_rules, write_findings, load_findings, quarantine_unsupported
from alibi.documents import read_document

out = {}
tmp = Path(tempfile.mkdtemp())
base = tmp / "base.rl"
build(ROOT / "case_files", base, log=lambda *a: None)
db = graph.connect(base); write_findings(db, run_rules(db)); db.close()

def fresh(name):
    p = tmp / name; shutil.copytree(base, p) if base.is_dir() else shutil.copy(base, p); return p

def counts(case):
    db = graph.connect(case, read_only=True)
    try:
        f = load_findings(db)
        return {"events": graph.q(db, "MATCH (e:Event) RETURN count(e) AS n")[0]["n"],
                "findings": len(f), "corroborations": graph.q(db, "MATCH ()-[c:CORROBORATES]->() RETURN count(c) AS n")[0]["n"],
                "rules": sorted(x["rule"] for x in f)}
    finally:
        db.close()

b = counts(base)
# P1: the same document under a second file name
src = next((ROOT / "case_files").glob("18_interview_rustam_aliev_2026-04-14.*"))
dup = tmp / ("18b_copy_of_interview" + src.suffix); shutil.copy(src, dup)
save_raw_cache(tmp / "cache", dup.stem, load_reference(src.stem))
c1 = fresh("p1.rl")
rep = ingest_new(c1, [dup], source="llm", allow_reference=False, cache_dir=tmp / "cache", log=lambda *a: None)
a = counts(c1)
out["P1_duplicate_document_new_name"] = {"before": {k: b[k] for k in ("events", "findings", "corroborations")},
    "after": {k: a[k] for k in ("events", "findings", "corroborations")}, "skipped": rep["skipped"],
    "new_findings": [f["rule"] + " " + f["title"] for f in rep["new_findings"]]}

# P2: a changed version of a document with the same id keeps the old facts
c2 = fresh("p2.rl")
d = tmp / "p2"; d.mkdir(); doc = d / "97_note.txt"
doc.write_text("20.04.2026 09:00 Malika Yusupova was seen in a hurry.\n", encoding="utf-8")
save_raw_cache(tmp / "cache2", "97_note", {"events": [{"kind": "BADGE_IN", "at": "2026-04-20T09:00:00+05:00", "basis": "record",
    "quote": "Malika Yusupova was seen in a hurry.", "participants": [{"id": "person:malika_yusupova", "role": "holder"}]}]})
ingest_new(c2, [doc], source="llm", allow_reference=False, cache_dir=tmp / "cache2", log=lambda *a: None)
doc.write_text("Correction: nobody was seen.\n", encoding="utf-8")
save_raw_cache(tmp / "cache2", "97_note", {"events": []})
ingest_new(c2, [doc], source="llm", allow_reference=False, cache_dir=tmp / "cache2", log=lambda *a: None)
db = graph.connect(c2, read_only=True)
stale = graph.q(db, "MATCH (e:Event)-[s:SOURCED_FROM]->(:Document {id: '97_note'}) RETURN e.kind AS kind, s.quote AS quote")
txt = graph.q(db, "MATCH (d:Document {id: '97_note'}) RETURN d.text AS t")[0]["t"]
db.close()
out["P2_changed_document_keeps_old_events"] = {"events_still_sourced": stale, "document_text_now": txt.strip()}

# P3: the rules' own check reads only grounded/at; an event that names someone the document never mentions passes
c3 = fresh("p3.rl")
db = graph.connect(c3)
db.execute("""MATCH (p:Person {id: 'person:javlon_usmonov'}), (d:Document {id: '16_access_control_log_HQ_2026-03-12'})
  CREATE (e:Event {id: 'ev:probe', kind: 'MEETING', basis: 'record', grounded: true, physical: true,
                   at: datetime('2026-03-12T12:00:00+05:00'), precision_min: 0})
  CREATE (e)-[:INVOLVES {role: 'attendee', physical: true}]->(p), (e)-[:SOURCED_FROM {quote: 'x', grounded: true}]->(d)""")
moved = quarantine_unsupported(db)
left = graph.q(db, "MATCH (e:Event {id: 'ev:probe'}) RETURN count(e) AS n")[0]["n"]
has_prop = graph.q(db, "MATCH (e:Event) WHERE e.admissible IS NOT NULL RETURN count(e) AS n")[0]["n"]
db.close()
out["P3_rules_trust_grounded_flag_only"] = {"moved": moved, "probe_event_left": left, "events_with_admissible_property": has_prop}


def _two_docs_same_id():
    """The same accounts and amount at 10:00 in one document and 16:00 in another, through normalise()."""
    r = Registry()
    ids = []
    for doc, hhmm in (("d1", "10:00"), ("d2", "16:00")):
        # the line states the currency: since roadmap 1.4 (B3) a currency the document does not give holds
        # the payment back, and the probe would then test held-back items instead of payment identity
        line = f"12.03.2026  {hhmm}  USD 100.00  acct A to acct B"
        text = "Account: A  Beneficiary account: B  Payer Org X, payee Org Y\n" + line + "\n"
        r.add({"id": "acct:a", "type": "Account", "name": "A"}); r.add({"id": "acct:b", "type": "Account", "name": "B"})
        ev = {"kind": "PAYMENT", "at": f"2026-03-12T{hhmm}:00+05:00", "basis": "record", "amount": 100, "currency": "USD",
              "from_account": "acct:a", "to_account": "acct:b", "quote": line, "participants": []}
        ids.append(normalise({"events": [ev]}, doc, text, r)["events"][0]["id"])
    return ids[0] == ids[1]

# P4: payment identity
reg = Registry(); seed_registry(reg, load_gazetteer())
p = {"kind": "PAYMENT", "from_account": "acct:a", "to_account": "acct:b", "amount": 100.0, "basis": "record", "participants": []}
out["P4_payment_identity"] = {
    "two_times_same_day_same_id": _two_docs_same_id(),
    "USD_vs_no_currency_same_id": event_id("d1", {**p, "at": "2026-03-12T10:00:00+05:00", "currency": "USD"}) == event_id("d1", {**p, "at": "2026-03-12T10:00:00+05:00", "currency": None}),
    "utc_vs_local_day_boundary_differs": event_id("d1", {**p, "at": "2026-03-12T23:30:00+00:00"}) != event_id("d1", {**p, "at": "2026-03-13T04:30:00+05:00"}),
}

# P5: roles and accounts are document-level checks: payer/payee swapped, accounts swapped stay admissible
gt = json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8"))
did = "11_bank_statement_AFG_operating_2026-03"
text = read_document(next((ROOT / "case_files").glob(did + ".*")))
reg2 = Registry(); seed_registry(reg2, load_gazetteer())
for raw in gt.values():
    if isinstance(raw, dict):
        for e in raw.get("entities", []): reg2.add(e)
raw = copy.deepcopy(gt[did])
pay = next(e for e in raw["events"] if e["kind"] == "PAYMENT" and len(e.get("participants", [])) >= 2)
sw = copy.deepcopy(pay)
roles = [x["role"] for x in sw["participants"]]
for x, r in zip(sw["participants"], reversed(roles)): x["role"] = r
sw["from_account"], sw["to_account"] = pay["to_account"], pay["from_account"]
n = normalise({"entities": raw.get("entities", []), "events": [sw]}, did, text, reg2)["events"][0]
out["P5_swapped_roles_and_accounts_admissible"] = {"quote": pay["quote"][:80], "roles_before": roles,
    "roles_after": [x["role"] for x in sw["participants"]], "admissible": n["admissible"], "reasons": n["quarantine"]}

# P6: strict evaluator ignores extra participants
ref = {"kind": "PAYMENT", "at": "2026-03-12T10:00:00+05:00", "basis": "record", "participants": [{"id": "org:a", "role": "payer"}]}
pred = copy.deepcopy(ref); pred["participants"].append({"id": "person:x", "role": "payee"})
out["P6_strict_match_with_extra_participant"] = _match(ref, pred, strict=True)

# P7: Quarantine is readable through the ask() path (read-only connection, regex guard) and not labelled
from alibi.agent import WRITE_PATTERN
qy = "MATCH (x:Quarantine) RETURN x.kind AS kind, x.detail AS detail LIMIT 3"
db = graph.connect(c3, read_only=True)
out["P7_ask_can_read_quarantine"] = {"blocked_by_guard": bool(WRITE_PATTERN.search(qy)), "rows": len(graph.q(db, qy))}
db.close()

print(json.dumps(out, indent=1, default=str, ensure_ascii=False))
