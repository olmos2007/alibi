"""Self-test of the evaluator and the validator (roadmap 1.4, sections 8.4 and 17.3).

Each case takes a genuine reference fact of the demo case and changes one thing a model could get
wrong. Two checks:
- evaluator: the changed fact must score as the expected kind of match (partial: same real-world
  event; strict: exactly the reference). A metric that rewarded the change would flatter a model.
- validator: reading the source document, the changed fact must be held back for review.
  A change the validator let through could reach the rules.

`python -m alibi selftest` writes the results to reports/evaluator_self_tests.json;
tests/test_selftest.py requires every case to pass.
"""
from __future__ import annotations

import copy
import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .documents import read_document
from .evaluate import _match
from .extract import Registry, normalise
from .pipeline import ROOT, load_gazetteer, seed_registry

STATEMENT = "11_bank_statement_AFG_operating_2026-03"
SWIFT = "13_swift_mt103_copies"
APPROVALS = "14_erp_payment_run_approvals"
ACCESS_LOG = "16_access_control_log_HQ_2026-03-12"
WORKSTATION = "27_workstation_security_log_WS-PROC-07"
VPN_LOG = "28_vpn_gateway_session_log"


def reference() -> dict:
    return json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8"))


def registry(gt: dict | None = None) -> Registry:
    reg = Registry()
    seed_registry(reg, load_gazetteer())
    for raw in (gt or reference()).values():
        if isinstance(raw, dict):
            for e in raw.get("entities", []):
                reg.add(e)
    return reg


def text(doc: str) -> str:
    return read_document(next((ROOT / "case_files").glob(doc + ".*")))


def fact(doc: str, kind: str, quote_start: str, gt: dict | None = None) -> dict:
    """A reference fact as the model would write it (before normalisation)."""
    return copy.deepcopy(next(e for e in (gt or reference())[doc]["events"]
                              if e["kind"] == kind and e["quote"].startswith(quote_start)))


def check(doc: str, ev: dict, gt: dict | None = None) -> dict:
    """The fact after the validator read it against its document."""
    return normalise({"events": [ev]}, doc, text(doc), registry(gt))["events"][0]


def _shift(at: str, **kw) -> str:
    return (datetime.fromisoformat(at) + timedelta(**kw)).isoformat()


def _roles(ev, mapping):
    for p in ev["participants"]:
        p["role"] = mapping.get(p["role"], p["role"])


def _swap_accounts(ev):
    ev["from_account"], ev["to_account"] = ev["to_account"], ev["from_account"]


def _other_digit(acct: str) -> str:
    return acct[:-1] + str((int(acct[-1]) + 1) % 10)


PAYMENT = (STATEMENT, "PAYMENT", "12.03.2026  16:22")     # AFG -> Kestrel, USD 49,800.00

# (case, (doc, kind, quote start), change, partial match expected, strict match expected)
EVALUATOR_CASES = [
    ("unchanged (control)", PAYMENT, lambda e: None, True, True),
    ("amount changed by 1%", PAYMENT, lambda e: e.update(amount=round(e["amount"] * 1.01, 2)), False, False),
    ("currency replaced", PAYMENT, lambda e: e.update(currency="EUR"), False, False),
    ("payer and payee swapped", PAYMENT, lambda e: _roles(e, {"payer": "payee", "payee": "payer"}), True, False),
    ("accounts swapped", PAYMENT, _swap_accounts, False, False),
    ("extra participant", PAYMENT,
     lambda e: e["participants"].append({"id": "person:rustam_aliev", "role": "approver"}), True, False),
    ("participant missing", PAYMENT, lambda e: e.update(participants=e["participants"][:1]), True, False),
    ("role changed", PAYMENT, lambda e: _roles(e, {"payee": "approver"}), True, False),
    ("time moved by 1 h", PAYMENT, lambda e: e.update(at=_shift(e["at"], hours=1)), False, False),
    ("date moved by 1 day", PAYMENT, lambda e: e.update(at=_shift(e["at"], days=1)), False, False),
    ("same instant written in UTC", PAYMENT,
     lambda e: e.update(at=datetime.fromisoformat(e["at"]).astimezone(timezone.utc).isoformat()), True, True),
    ("receiving account changed", PAYMENT, lambda e: e.update(to_account=_other_digit(e["to_account"])), False, False),
    ("place changed", (ACCESS_LOG, "BADGE_IN", "08:51:07"), lambda e: e.update(location="loc:mirabad_hub"), False, False),
    ("extra device", (WORKSTATION, "FILE_ACCESS", "2026-04-02 19:04:37"),
     lambda e: e["devices"].append("device:kst-8gb-0921"), True, False),
    ("other file", (WORKSTATION, "FILE_ACCESS", "2026-04-02 19:04:37"),
     lambda e: e.update(file="file:payroll_2026.xlsx"), False, False),
    ("record turned into testimony", PAYMENT, lambda e: e.update(basis="testimony", claimant="person:rustam_aliev"),
     False, False),
    # by design: the match compares facts, not citations. A wrong quote is caught by the validator
    # (validator case "real quote from another line") and counted by events.quote_support_rate.
    ("quote from another line, facts unchanged", PAYMENT, lambda e: e.update(quote="18.03.2026  11:02  49,500.00"),
     True, True),
]

# (case, (doc, kind, quote start), change): the validator must hold the changed fact back
VALIDATOR_CASES = [
    ("amount changed by 1%", PAYMENT, lambda e: e.update(amount=round(e["amount"] * 1.01, 2))),
    ("currency replaced", PAYMENT, lambda e: e.update(currency="EUR")),
    ("date moved, same clock time", PAYMENT, lambda e: e.update(at=_shift(e["at"], days=7))),
    ("time moved by 1 h", PAYMENT, lambda e: e.update(at=_shift(e["at"], hours=1))),
    ("invented UTC offset", PAYMENT, lambda e: e.update(at=e["at"][:-6] + "+00:00")),
    ("UTC log read as local time", (VPN_LOG, "VPN_LOGIN", "2026-04-02 18:40:11"),
     lambda e: e.update(at=e["at"][:-6] + "+05:00")),
    ("paying account changed", PAYMENT, lambda e: e.update(from_account=_other_digit(e["from_account"]))),
    ("accounts swapped", PAYMENT, _swap_accounts),
    ("payer and payee swapped", PAYMENT, lambda e: _roles(e, {"payer": "payee", "payee": "payer"})),
    ("payee named elsewhere in the document", (STATEMENT, "PAYMENT", "02.03.2026"),
     lambda e: [p.update(id="org:kestrel_supply") for p in e["participants"] if p["role"] == "payee"]),
    ("approver and requester swapped", (APPROVALS, "APPROVAL", "PR-0318"),
     lambda e: _roles(e, {"approver": "requester", "requester": "approver"})),
    ("SWIFT ordering and beneficiary accounts swapped", (SWIFT, "PAYMENT", ":32A:260331"), _swap_accounts),
    ("real quote from another line", PAYMENT, lambda e: e.update(quote="18.03.2026  11:02  49,500.00")),
    ("quote not in the document", PAYMENT, lambda e: e.update(quote="12.03.2026  16:22  49,800.00  refund")),
    ("unknown event kind", PAYMENT, lambda e: e.update(kind="WIRE_RECALL")),
    ("account field pointing to a file", PAYMENT, lambda e: e.update(from_account="file:bank_account")),
]


def _git_commit() -> str | None:
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                             timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                               capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return (sha + ("-dirty" if dirty else "")) if sha else None


def run() -> dict:
    gt = reference()
    evaluator = []
    for name, (doc, kind, start), change, partial, strict in EVALUATOR_CASES:
        ref = check(doc, fact(doc, kind, start, gt), gt)       # scored as the evaluator sees it: normalised
        pred = copy.deepcopy(ref)
        change(pred)
        got = {"partial": _match(ref, pred), "strict": _match(ref, pred, strict=True)}
        exp = {"partial": partial, "strict": strict}
        evaluator.append({"case": name, "document": doc, "expected": exp, "got": got, "ok": got == exp})
    validator = []
    for name, (doc, kind, start), change in VALIDATOR_CASES:
        genuine = check(doc, fact(doc, kind, start, gt), gt)   # control: the unchanged fact is admitted
        ev = fact(doc, kind, start, gt)
        change(ev)
        out = check(doc, ev, gt)
        validator.append({"case": name, "document": doc, "genuine_admitted": genuine["admissible"],
                          "held": not out["admissible"], "reasons": out["quarantine"],
                          "ok": genuine["admissible"] and not out["admissible"]})
    ok_e, ok_v = sum(r["ok"] for r in evaluator), sum(r["ok"] for r in validator)
    return {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "commit": _git_commit(),
            "summary": {"evaluator": f"{ok_e}/{len(evaluator)}", "validator": f"{ok_v}/{len(validator)}",
                        "all_ok": ok_e == len(evaluator) and ok_v == len(validator)},
            "evaluator": evaluator, "validator": validator}


def write(path: Path | None = None) -> dict:
    res = run()
    path = path or ROOT / "reports" / "evaluator_self_tests.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return res
