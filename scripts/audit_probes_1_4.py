# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Roadmap 1.4, phase 0: which wrong field values still pass validation. Run: python scripts/audit_probes_1_4.py"""
import copy, json, sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from tests.test_money_checks import fact, check, STATEMENT, SWIFT, text, registry
from alibi.extract import normalise, event_id

out = {}
def run(name, doc, ev):
    r = check(doc, ev)
    out[name] = {"admissible": r["admissible"], "reasons": r["quarantine"], "at": r["at"], "currency": r["currency"], "id": r.get("id")}

base = fact(STATEMENT, "PAYMENT", "02.03.2026")
out["_base_at"] = base["at"]
ev = copy.deepcopy(base); ev["at"] = base["at"].replace("2026-03-02", "2026-03-09"); run("wrong_date_same_time", STATEMENT, ev)
ev = copy.deepcopy(base); ev["at"] = base["at"][:-6] + "+00:00"; run("invented_offset_utc", STATEMENT, ev)
ev = copy.deepcopy(base); ev["currency"] = "EUR"; run("wrong_currency", STATEMENT, ev)
ev = copy.deepcopy(base); ev["kind"] = "SOMETHING_NEW"; run("unknown_kind", STATEMENT, ev)
# two identical lines in one document, no time: one id or two?
doc = "zz_probe"
t = "Account : UZ44 TTRB 0000 1000 0045 2201\n05.03.2026  PAYMENT TO X  1,000.00\n05.03.2026  PAYMENT TO X  1,000.00\n"
pe = {"kind": "PAYMENT", "at": "2026-03-05", "amount": 1000.0, "currency": "USD", "from_account": "acct:uz44ttrb0000100000452201",
      "to_account": None, "participants": [], "quote": "05.03.2026  PAYMENT TO X  1,000.00"}
n = normalise({"events": [dict(pe), dict(pe)]}, doc, t, registry())
out["two_identical_lines_same_doc"] = [e.get("id") for e in n["events"]]
print(json.dumps(out, indent=1, ensure_ascii=False, default=str))
