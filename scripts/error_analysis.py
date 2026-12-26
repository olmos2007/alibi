# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Why the stored model runs miss facts: one row per reference event and per extra prediction (plan G3).

    python scripts/error_analysis.py            writes reports/error_analysis.csv and prints a summary

Causes, checked in this order for a reference event:
  correct          exact match (strict score)
  wrong_field      an event of this kind at this time was read, with the fields listed in `fields` wrong
  wrong_kind       an event at this time with a shared participant, account or the same quoted line, another kind
  wrong_time       an event of this kind quotes the same line, but its time is off by more than two minutes
  not_extracted    nothing in the output corresponds to it
An extra prediction (no reference event uses it): extra_admitted or extra_held (kept for review).
No model runs here: the script reads data/extracted/<run>/ only."""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from alibi.evaluate import FIELDS, _ALWAYS, _field_ok, _normalised_docs, _pairs, _t  # noqa: E402
from alibi.scoring import maximum_matching  # noqa: E402

RUNS = ["qwen2.5_7b", "llama3.1_8b", "qwen2.5_7b_p2db7c2f4", "llama3.1_8b_p2db7c2f4"]
COLUMNS = ["run", "document", "line", "kind", "cause", "fields", "predicted_kind", "in_graph", "reasons"]


def _wrong(r: dict, p: dict) -> list[str]:
    return [f for f in FIELDS if (f in _ALWAYS or r.get(f) not in (None, "", [])) and not _field_ok(r, p, f)]


def _gap(a: dict, b: dict) -> float:
    ta, tb = _t(a["at"]), _t(b["at"])
    return abs((ta - tb).total_seconds()) if ta and tb else float("inf")


def analyse(run: str, ref_raw: dict, pred_raw: dict) -> list[dict]:
    known = [e for raw in ref_raw.values() for e in raw.get("entities", [])]
    cases = ROOT / "case_files"
    ref, pred = _normalised_docs(ref_raw, cases), _normalised_docs(pred_raw, cases, known)
    exact, _ = _pairs(ref_raw, ref, pred, strict=True)
    rows = []
    for doc in ref_raw:
        R, E = ref[doc]["events"], pred[doc]["events"]
        done = {ri: i for i, ri in exact[doc].items()}

        def stage(test, key):
            """Pair what is still free, the best candidate first."""
            left = [ri for ri in range(len(R)) if ri not in done]
            free = [i for i in range(len(E)) if i not in done.values()]
            done.update(maximum_matching(left, lambda ri: sorted((i for i in free if test(R[ri], E[i])),
                                                                key=lambda i: key(R[ri], E[i]))))
            return set(left) & set(done)
        cause = {ri: "correct" for ri in done}

        def people(e):
            return {p["id"] for p in e["participants"]} | {e.get("from_account"), e.get("to_account")} - {None}
        same_line = lambda r, e: bool(r.get("line")) and r.get("line") == e.get("line")          # noqa: E731
        for name, test, key in (
                ("wrong_field", lambda r, e: r["kind"] == e["kind"] and _gap(r, e) <= 120, lambda r, e: len(_wrong(r, e))),
                ("wrong_time", lambda r, e: r["kind"] == e["kind"] and same_line(r, e), _gap),
                ("wrong_kind", lambda r, e: same_line(r, e) or (_gap(r, e) <= 120 and people(r) & people(e)), _gap)):
            cause.update({ri: name for ri in stage(test, key)})
        for ri, r in enumerate(R):
            e = E[done[ri]] if ri in done else None
            rows.append({"run": run, "document": doc, "line": r.get("line"), "kind": r["kind"],
                         "cause": cause.get(ri, "not_extracted"),
                         "fields": " ".join(_wrong(r, e)) if e and cause[ri] != "correct" else "",
                         "predicted_kind": e["kind"] if e else "", "in_graph": "" if e is None else "yes" if e["admissible"] else "held",
                         "reasons": "; ".join(e.get("quarantine") or []) if e else ""})
        for i, e in enumerate(E):
            if i not in done.values():
                rows.append({"run": run, "document": doc, "line": e.get("line"), "kind": "", "fields": "",
                             "cause": "extra_admitted" if e["admissible"] else "extra_held", "predicted_kind": e["kind"],
                             "in_graph": "yes" if e["admissible"] else "held", "reasons": "; ".join(e.get("quarantine") or [])})
    return rows


def main() -> None:
    gt = {k: v for k, v in json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8")).items()
          if not k.startswith("_")}
    rows = []
    for run in RUNS:
        raw = {d: json.loads((ROOT / "data" / "extracted" / run / f"{d}.json").read_text(encoding="utf-8")) for d in gt}
        rows += analyse(run, gt, raw)
    out = ROOT / "reports" / "error_analysis.csv"
    with open(out, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for run in RUNS:
        mine = [r for r in rows if r["run"] == run]
        print(run, dict(Counter(r["cause"] for r in mine).most_common()))
        print("   wrong fields:", dict(Counter(f for r in mine if r["cause"] == "wrong_field" for f in r["fields"].split()).most_common()))
        alone = Counter(r["fields"] for r in mine if r["cause"] == "wrong_field" and len(r["fields"].split()) == 1)
        print("   only one field wrong:", dict(alone.most_common()))
    print(f"{len(rows)} rows -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
