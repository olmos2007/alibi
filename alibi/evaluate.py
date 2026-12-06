"""Score the LLM extraction against the reference extraction (data/ground_truth.json).

Events are scored twice:
- partial: document, kind, time (+/-2 min), basis, at least one shared participant, and the fields
  that identify that kind of event (see _match);
- strict: the same, and exactly the reference participants with the same roles (a missing, extra or
  re-roled participant fails).
Field accuracy: reference and predicted events paired on document, kind and time only, then each field
compared, so it shows which fields a model gets wrong (roles, amounts, accounts, ...).
Findings: rules run on the model's graph, compared with planted paradoxes (expected.py).
"""
from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from . import graph
from .documents import SUFFIXES, read_document
from .expected import EXPECTED_BASE, score
from .extract import Registry, normalise, parse_dt
from .pipeline import ROOT, build, load_gazetteer, seed_registry
from .rules import run_rules
from .schema import EVENT_KINDS

README_START, README_END = "<!-- EVAL:START -->", "<!-- EVAL:END -->"


def _t(s):
    iso, _ = parse_dt(s)
    return datetime.fromisoformat(iso) if iso else None


MONEY_KINDS = {"PAYMENT", "APPROVAL", "JOURNAL_ENTRY"}
ACCESS_KINDS = {"LOGIN", "LOGOFF", "FILE_ACCESS", "FILE_COPY", "USB_MOUNT", "USB_REMOVE", "VPN_LOGIN", "VPN_LOGOUT"}


def _same(ref, pred, key) -> bool:
    """A field set in the reference must be equal in the prediction; missing there is a mismatch.
    A field absent in the reference is not checked."""
    r, p = ref.get(key), pred.get(key)
    if r in (None, "", []):
        return True
    if p in (None, "", []):
        return False
    if key == "amount":
        try:
            return abs(float(r) - float(p)) < 0.01
        except (TypeError, ValueError):
            return False
    if key == "currency":
        return str(r).upper() == str(p).upper()
    if key == "devices":
        return set(r) <= set(p)
    return r == p


def _roles(ev) -> set:
    return {(p["id"], p.get("role")) for p in ev["participants"]}


def _f1(p: float, r: float) -> float:
    return round(2 * p * r / (p + r), 3) if p + r else 0.0


def _match(ref, pred, strict: bool = False) -> bool:
    """Is `pred` the same real-world event as the reference event `ref`?

    strict: the predicted (participant, role) pairs must equal the reference's."""
    if ref["kind"] != pred["kind"] or ref.get("basis") != pred.get("basis"):
        return False
    ta, tb = _t(ref["at"]), _t(pred["at"])
    if not ta or not tb or abs((ta - tb).total_seconds()) > 120:
        return False
    pa = {p["id"] for p in ref["participants"]}
    pb = {p["id"] for p in pred["participants"]}
    if not ((not pa and not pb) or pa & pb):
        return False
    if strict and _roles(ref) != _roles(pred):
        return False
    keys = ["claimant"] if ref.get("basis") == "testimony" else []
    if ref["kind"] in MONEY_KINDS:
        keys += ["amount", "currency", "from_account", "to_account", "contract"]
    if ref["kind"] in ACCESS_KINDS:
        keys += ["devices", "file"]
    if EVENT_KINDS.get(ref["kind"], (False, None))[0]:
        keys += ["location"]
    return all(_same(ref, pred, k) for k in keys)


def _normalised_docs(raws: dict, cases: Path, known: list[dict] | None = None) -> dict:
    """Normalise all raw extractions like build does.

    `known`: entities to resolve names against. A model cannot guess the reference's ids
    ('person:rustam_aliev'); its 'person:r_aliev' named "R. Aliev" is mapped by name and alias, the
    same Registry.resolve the pipeline uses. Ambiguous names stay unmapped (and then do not match)."""
    reg = Registry()
    seed_registry(reg, load_gazetteer())
    for e in known or []:
        reg.add(e)
    out = {}
    for doc_id in sorted(raws):
        p = next((cases / f"{doc_id}{sfx}" for sfx in SUFFIXES if (cases / f"{doc_id}{sfx}").exists()), None)
        text = read_document(p) if p else ""
        out[doc_id] = normalise(raws[doc_id], doc_id, text, reg)
    return out


def _score_events(docs, ref: dict, pred: dict, strict: bool) -> dict:
    """Greedy one-to-one matching of predicted events to reference events, per document."""
    tp, fp, fn = Counter(), Counter(), Counter()
    ambiguous = 0
    for doc_id in docs:
        used = set()
        for r in ref[doc_id]["events"]:
            cands = [i for i, e in enumerate(pred[doc_id]["events"]) if i not in used and _match(r, e, strict)]
            ambiguous += len(cands) > 1
            hit = cands[0] if cands else None
            if hit is None:
                fn[r["kind"]] += 1
            else:
                used.add(hit)
                tp[r["kind"]] += 1
        for i, e in enumerate(pred[doc_id]["events"]):
            if i not in used:
                fp[e["kind"]] += 1
    T, P, N = sum(tp.values()), sum(fp.values()), sum(fn.values())
    prec, rec = (round(T / (T + P), 3) if T + P else 0.0), (round(T / (T + N), 3) if T + N else 0.0)
    return {"precision": prec, "recall": rec, "f1": _f1(prec, rec),
            "tp": T, "fp": P, "fn": N, "ambiguous": ambiguous,
            "missed_by_kind": dict(fn), "extra_by_kind": dict(fp)}


FIELDS = ["participants", "roles", "amount", "currency", "from_account", "to_account", "location", "devices",
          "file", "claimant", "basis", "time_exact"]


def _field_ok(ref, pred, f) -> bool:
    if f == "participants":
        return {p["id"] for p in ref["participants"]} == {p["id"] for p in pred["participants"]}
    if f == "roles":
        return _roles(ref) == _roles(pred)
    if f == "time_exact":
        return _t(ref["at"]) == _t(pred["at"])
    if f == "basis":
        return ref.get("basis") == pred.get("basis")
    return _same(ref, pred, f)


def _field_accuracy(docs, ref: dict, pred: dict) -> dict:
    """Pair events on document, kind and time (+/-2 min) only, then score each field the reference sets."""
    ok, total, paired = Counter(), Counter(), 0
    for doc_id in docs:
        used = set()
        for r in ref[doc_id]["events"]:
            ta = _t(r["at"])
            hit = next((i for i, e in enumerate(pred[doc_id]["events"]) if i not in used and e["kind"] == r["kind"]
                        and ta and _t(e["at"]) and abs((ta - _t(e["at"])).total_seconds()) <= 120), None)
            if hit is None:
                continue
            used.add(hit)
            paired += 1
            for f in FIELDS:
                if f in ("participants", "roles", "basis", "time_exact") or r.get(f) not in (None, "", []):
                    total[f] += 1
                    ok[f] += _field_ok(r, pred[doc_id]["events"][hit], f)
    return {"paired_events": paired,
            "fields": {f: {"correct": ok[f], "of": total[f], "accuracy": round(ok[f] / total[f], 3)}
                       for f in FIELDS if total[f]}}


def evaluate(cache_dir: Path | None = None, cases: Path | None = None) -> dict:
    cache_dir = cache_dir or ROOT / "data" / "extracted"
    cases = cases or ROOT / "case_files"
    gt = {k: v for k, v in json.loads((ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8")).items()
          if not k.startswith("_")}
    pred_raw = {}
    for doc_id in gt:
        p = cache_dir / f"{doc_id}.json"
        pred_raw[doc_id] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"events": []}
    missing_docs = [d for d in gt if not (cache_dir / f"{d}.json").exists()]
    known = [e for raw in gt.values() for e in raw.get("entities", []) if isinstance(e, dict) and e.get("id")]
    ref, pred = _normalised_docs(gt, cases), _normalised_docs(pred_raw, cases, known)

    ungrounded = sum(0 if e["grounded"] else 1 for d in gt for e in pred[d]["events"])
    res = {"events": {**_score_events(gt, ref, pred, strict=False), "ungrounded": ungrounded},
           "events_strict": _score_events(gt, ref, pred, strict=True),
           "field_accuracy": _field_accuracy(gt, ref, pred),
           "documents_missing_from_cache": missing_docs}
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "eval.rl"
        build(cases, out, source="cache", cache_dir=cache_dir, log=lambda *a: None) if not missing_docs else None
        if not missing_docs:
            db = graph.connect(out)
            findings = run_rules(db)
            names = {r["id"]: r["name"] for r in graph.q(
                db, "MATCH (n) WHERE n.id IS NOT NULL AND n.name IS NOT NULL RETURN n.id AS id, n.name AS name")}
            db.close()
            res["findings"] = score(findings, EXPECTED_BASE, names)
        else:
            res["findings"] = {"planted": len(EXPECTED_BASE), "found": 0, "reported": 0, "recall": 0.0,
                               "precision": 0.0, "f1": 0.0, "missed": ["(extraction incomplete)"], "unexpected": []}
    return res


def write_readme(res: dict, label: str, readme: Path | None = None) -> None:
    """Write a row into the README table between EVAL markers."""
    readme = readme or ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    if README_START not in text:
        raise SystemExit("README.md has no <!-- EVAL:START --> marker")
    head, rest = text.split(README_START, 1)
    block, tail = rest.split(README_END, 1)
    rows = [ln for ln in block.strip().splitlines() if ln.startswith("| ") and not ln.startswith("| Extraction")
            and not set(ln.replace("|", "").strip()) <= set("-: ")]
    ev, st, fi = res["events"], res["events_strict"], res["findings"]

    def prf(x):
        return f"{x['precision']:.3f} / {x['recall']:.3f} / {x['f1']:.3f}"
    row = (f"| {label} | {prf(ev)} | {ev['tp']}/{ev['tp'] + ev['fn']} | {prf(st)} | {st['tp']}/{st['tp'] + st['fn']} "
           f"| {ev['ungrounded']} | {prf(fi)} | {fi['found']}/{fi['planted']} | {date.today().isoformat()} |")
    width = row.count("|")
    # rows written by an older scorer have other columns: they are dropped, re-run `alibi eval` for them
    rows = [r for r in rows if not r.startswith(f"| {label} |") and r.count("|") == width] + [row]
    table = ("| Extraction | Events P / R / F1 (partial) | Matched (partial) | Events P / R / F1 (strict) "
             "| Matched (strict) | Ungrounded quotes | Contradictions P / R / F1 | Contradictions found | Measured |\n"
             "|" + "---|" * 9 + "\n" + "\n".join(rows))
    readme.write_text(head + README_START + "\n" + table + "\n" + README_END + tail, encoding="utf-8")


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=1))
