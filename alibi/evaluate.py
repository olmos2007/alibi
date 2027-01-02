# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Score the LLM extraction against the reference extraction (data/ground_truth.json).

Events are scored twice:
- partial: document, kind, time (+/-2 min), basis, at least one shared participant, and the fields
  that identify that kind of event (see _match);
- strict: the same, and exactly the reference participants with the same roles (a missing, extra or
  re-roled participant fails).
Field accuracy: reference and predicted events paired on document, kind and time only, then each field
compared, so it shows which fields a model gets wrong (roles, amounts, accounts, ...): correct, wrong,
missing, precision, recall and F1 per field; a value where the reference has none is not evaluable.
Admission: whether the validator admitted the exactly right facts and held the wrong ones.
Relations: the admitted ties (ownership, directorship, kinship, account holding, ...) against the reference.
Schema: documents whose model output broke the extraction schema; abstention: documents with
reference events where the model returned none.
Findings: rules run on the model's graph, compared with planted paradoxes (expected.py), per rule and
with false positives per 100 documents.

Pairs are a maximum one-to-one matching; a rate with nothing to divide by is null, not 0; precision and
recall carry 95% intervals (scoring.py, D36). The bundled case is a development set: the rules and the
prompt were written while looking at it, so no number here says how the system does on an unseen case.

Two ways of reading can be scored (`source`): 'whole', stored extractions in which a model wrote out each document;
and 'records', 'llm' or 'cache', the reading of D45 as `build` does it. Any case with a reference can be scored:
its documents, reference facts, planted contradictions and settings are parameters. The reader gives its own ids
('person:aliev_rustam_bakhtiyorovich'), so its people and things are first matched to the reference's by name,
login or number; `entities` counts where it took one for two or two for one.
"""
from __future__ import annotations

import json
import tempfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from . import graph
from .documents import SUFFIXES, read_document
from .expected import EXPECTED_BASE, score
from .extract import Registry, normalise, parse_dt
from .layout import records
from .linking import match_entities
from .pipeline import ROOT, build, read_facts, seed_registry, write_facts
from .rules import run_rules
from .schema import EVENT_KINDS
from .scoring import maximum_matching, prf as prf_of, ratio, shown
from .settings import CaseSettings, settings_for

DATASET = {"name": "kestrel (bundled, synthetic)", "split": "dev", "holdout": None,
           "note": "rules, validator and prompt were developed on this case; there is no holdout score yet"}

README_START, README_END = "<!-- EVAL:START -->", "<!-- EVAL:END -->"
CHECKS_START, CHECKS_END = "<!-- EVAL-CHECKS:START -->", "<!-- EVAL-CHECKS:END -->"


def _t(s):
    iso, _ = parse_dt(s)
    return datetime.fromisoformat(iso) if iso else None


MONEY_KINDS = {"PAYMENT", "APPROVAL", "JOURNAL_ENTRY"}
ACCESS_KINDS = {"LOGIN", "LOGOFF", "FILE_ACCESS", "FILE_COPY", "USB_MOUNT", "USB_REMOVE", "VPN_LOGIN", "VPN_LOGOUT"}


def _same(ref, pred, key, strict: bool = False) -> bool:
    """A field set in the reference must be equal in the prediction; missing there is a mismatch.
    A field absent in the reference is not checked (not evaluable, not counted as right).
    Devices: the strict score needs exactly the reference devices (an extra one fails); the partial
    score accepts extra ones."""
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
        return set(r) == set(p) if strict else set(r) <= set(p)
    return r == p


def _roles(ev) -> set:
    return {(p["id"], p.get("role")) for p in ev["participants"]}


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
    return all(_same(ref, pred, k, strict) for k in keys)


def _normalised_docs(raws: dict, cases: Path, known: list[dict] | None = None, settings: CaseSettings | None = None) -> dict:
    """Normalise all raw extractions like build does.

    `known`: entities to resolve names against. A model cannot guess the reference's ids
    ('person:rustam_aliev'); its 'person:r_aliev' named "R. Aliev" is mapped by name and alias, the
    same Registry.resolve the pipeline uses. Ambiguous names stay unmapped (and then do not match)."""
    settings = settings or settings_for(cases)
    reg = Registry()
    seed_registry(reg, settings.gazetteer, settings.timezone)
    for e in known or []:
        reg.add(e)
    out = {}
    for doc_id in sorted(raws):
        p = next((cases / f"{doc_id}{sfx}" for sfx in SUFFIXES if (cases / f"{doc_id}{sfx}").exists()), None)
        text = read_document(p) if p else ""
        out[doc_id] = normalise(raws[doc_id], doc_id, text, reg)
    return out


def _pairs(docs, ref: dict, pred: dict, strict: bool) -> tuple[dict, int]:
    """Maximum one-to-one matching per document: {doc: {predicted index: reference index}}, and the
    number of reference events that more than one prediction could match."""
    pairs, ambiguous = {}, 0
    for doc_id in docs:
        options = {ri: [i for i, e in enumerate(pred[doc_id]["events"]) if _match(r, e, strict)]
                   for ri, r in enumerate(ref[doc_id]["events"])}
        ambiguous += sum(len(c) > 1 for c in options.values())
        pairs[doc_id] = {i: ri for ri, i in maximum_matching(options, options.get).items()}
    return pairs, ambiguous


def _score_events(docs, ref: dict, pred: dict, strict: bool) -> dict:
    """Precision, recall and F1 of the predicted events against the reference events."""
    tp, fp, fn = Counter(), Counter(), Counter()
    pairs, ambiguous = _pairs(docs, ref, pred, strict)
    for doc_id in docs:
        hit = set(pairs[doc_id].values())
        for ri, r in enumerate(ref[doc_id]["events"]):
            (tp if ri in hit else fn)[r["kind"]] += 1
        for i, e in enumerate(pred[doc_id]["events"]):
            if i not in pairs[doc_id]:
                fp[e["kind"]] += 1
    T, P, N = sum(tp.values()), sum(fp.values()), sum(fn.values())
    return {**prf_of(T, P, N), "tp": T, "fp": P, "fn": N, "ambiguous": ambiguous,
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
    return _same(ref, pred, f, strict=True)


_ALWAYS = ("participants", "roles", "basis", "time_exact")      # every event has them


def _field_accuracy(docs, ref: dict, pred: dict) -> dict:
    """Pair events on document, kind and time (+/-2 min) only, then score each field the reference sets.

    Per field: correct, wrong (another value), missing (no value), of = all three; precision =
    correct / (correct + wrong), recall = accuracy = correct / of. A value the model gives where the
    reference has none is `not_evaluable`: the reference does not say it is wrong."""
    ok, total, paired = Counter(), Counter(), 0
    wrong, missing, not_eval = Counter(), Counter(), Counter()
    for doc_id in docs:
        refs, preds = ref[doc_id]["events"], pred[doc_id]["events"]

        def near(ri):
            """Predictions of the same kind and time, the one with most fields right first, so two events
            of one minute are not swapped by their order in the output."""
            r, ta = refs[ri], _t(refs[ri]["at"])
            hits = [i for i, e in enumerate(preds) if e["kind"] == r["kind"] and ta and _t(e["at"])
                    and abs((ta - _t(e["at"])).total_seconds()) <= 120]
            return sorted(hits, key=lambda i: -sum(_field_ok(r, preds[i], f) for f in FIELDS
                                                   if f in _ALWAYS or r.get(f) not in (None, "", [])))
        for ri, hit in sorted(maximum_matching(range(len(refs)), near).items()):
            r, p = refs[ri], preds[hit]
            paired += 1
            for f in FIELDS:
                if f in _ALWAYS or r.get(f) not in (None, "", []):
                    total[f] += 1
                    good = _field_ok(r, p, f)
                    ok[f] += good
                    if not good:
                        empty = (not p["participants"]) if f in ("participants", "roles") else \
                            (f not in _ALWAYS and p.get(f) in (None, "", []))
                        (missing if empty else wrong)[f] += 1
                elif p.get(f) not in (None, "", []):
                    not_eval[f] += 1

    def row(f):
        if not total[f]:        # only values the reference does not have: nothing to score, shown not hidden
            return {"correct": 0, "wrong": 0, "missing": 0, "of": 0, "accuracy": None, "precision": None,
                    "recall": None, "f1": None, "not_evaluable": not_eval[f]}
        m = prf_of(ok[f], wrong[f], total[f] - ok[f])
        return {"correct": ok[f], "wrong": wrong[f], "missing": missing[f], "of": total[f], "accuracy": m["recall"],
                "precision": m["precision"], "recall": m["recall"], "recall_ci95": m["recall_ci95"],
                "f1": m["f1"], "not_evaluable": not_eval[f]}
    return {"paired_events": paired, "fields": {f: row(f) for f in FIELDS if total[f] or not_eval[f]}}


def _admission(docs, pred: dict, strict_pairs: dict) -> dict:
    """Did the validator let the right facts into the graph? A predicted event is correct if it
    matches a reference event exactly (strict score). Admitted = written as a fact; held = kept for
    review. precision: admitted facts that are correct; recall: correct facts that were admitted;
    wrong_held: wrong facts the validator kept out. "Wrong" is "no exact reference match": a true
    fact the reference does not list counts as wrong too, so precision here is a lower bound."""
    c = Counter()
    for doc_id in docs:
        for i, e in enumerate(pred[doc_id]["events"]):
            c["admitted" if e["admissible"] else "held", i in strict_pairs[doc_id]] += 1
    ac, aw, hc, hw = c["admitted", True], c["admitted", False], c["held", True], c["held", False]
    return {"admitted_correct": ac, "admitted_wrong": aw, "held_correct": hc, "held_wrong": hw,
            **prf_of(ac, aw, hc), "wrong_held": ratio(hw, hw + aw)}


def _relations(docs, ref: dict, pred: dict) -> dict:
    """Ties the rules rest on (who owns, runs, is related to, holds): distinct (type, from, to) over the whole
    case. A kinship has no direction. admitted: written to the graph; wrong: the reference does not list it."""
    def ties(source, admitted=None):
        out = set()
        for d in docs:
            for r in source[d]["relations"]:
                if admitted is None or r["admissible"] == admitted:
                    ends = tuple(sorted((r["from"], r["to"]))) if r["type"] == "RELATED_TO" else (r["from"], r["to"])
                    out.add((r["type"], *ends))
        return out
    want, got = ties(ref), ties(pred, True)
    held = ties(pred, False) - got
    tp = len(want & got)
    return {**prf_of(tp, len(got - want), len(want - got)), "admitted_correct": tp, "admitted_wrong": len(got - want),
            "not_admitted": len(want - got), "held_correct": len(held & want), "held_wrong": len(held - want)}


# warnings of normalise() that mean the model's output broke the extraction schema
SCHEMA_PROBLEMS = {"not_a_json_object": "extraction is not a JSON object", "not_a_list": "is not a list, ignored",
                   "items_not_objects": "are not objects, ignored", "event_without_time": "without parseable time",
                   "unknown_event_kind": "unknown event kind", "unknown_entity_type": "dropped entity with unknown",
                   "unknown_relation_type": "dropped relation type", "wrong_field_type": "has the wrong type",
                   "relation_without_ends": "relation without both ends"}


def _schema(docs, pred: dict) -> dict:
    """Documents whose model output followed the extraction schema (no structural warning)."""
    problems, valid = Counter(), 0
    for doc_id in docs:
        ws = pred[doc_id].get("warnings") or []
        n = {k: sum(1 for w in ws if s in w) for k, s in SCHEMA_PROBLEMS.items()}
        problems.update({k: v for k, v in n.items() if v})
        valid += not any(n.values())
    return {"documents": len(docs), "valid_documents": valid,
            "validity_rate": ratio(valid, len(docs)), "problems": dict(problems)}


def _abstention(docs, ref: dict, pred_raw: dict, missing: list) -> dict:
    """Documents with reference events where the model returned no events. A document missing from
    the cache is an incomplete run, not an abstention: it is left out here (see documents_missing_from_cache)."""
    with_events = [d for d in docs if ref[d]["events"] and d not in missing]
    abstained = [d for d in with_events if not (isinstance(pred_raw[d], dict) and pred_raw[d].get("events"))]
    return {"documents_with_reference_events": len(with_events), "documents_with_no_events": len(abstained),
            "rate": ratio(len(abstained), len(with_events)), "documents": abstained}


def _not_read(docs, ref: dict, pred: dict, texts: dict[str, str]) -> dict:
    """What became of the reference facts the reader did not give: read, but otherwise (a fact of the same kind stands on
    its line); held for review or listed, so that a person sees the line, or another line of the same form; or silent:
    nobody is told (D50)."""
    forms = {d: [range(x.first, x.last + 1) for x in records(texts[d].splitlines())] for d in docs}
    pairs, _ = _pairs(docs, ref, pred, strict=False)

    def became(d: str, fact: dict, label: str, mine: list[dict]) -> str:
        n = pred[d]
        near = {fact.get("line"), *(k for form in forms[d] if fact.get("line") in form for k in form)}
        if any(x["admissible"] and x.get("line") == fact.get("line") and label == (x.get("kind") or x.get("type")) for x in mine):
            return "read_otherwise"
        if any(x.get("line") in near for x in [*(n.get("held") or []), *(y for y in n["events"] + n["relations"] if not y["admissible"])]):
            return "held_for_review"
        return "listed_for_a_person" if near & set(n.get("unread") or []) else "silent"

    items = []
    for d in docs:
        left = [e for i, e in enumerate(pred[d]["events"]) if i not in pairs[d]]
        items += [{"document": d, "line": e.get("line"), "fact": f"{e['kind']} {e['at']}", "became": became(d, e, e["kind"], left)}
                  for i, e in enumerate(ref[d]["events"]) if i not in set(pairs[d].values())]

    def ends(x):
        return (x["type"], *(sorted((x["from"], x["to"])) if x["type"] == "RELATED_TO" else (x["from"], x["to"])))
    given = {ends(x) for d in docs for x in pred[d]["relations"] if x["admissible"]}
    ties: dict[tuple, list[dict]] = {}
    for d in docs:
        for x in ref[d]["relations"]:
            if ends(x) not in given:
                ties.setdefault(ends(x), []).append({"document": d, "line": x.get("line"), "fact": f"{x['type']} {x['from']} -> {x['to']}",
                                                     "became": became(d, x, x["type"], [y for y in pred[d]["relations"] if y["admissible"]])})
    order = ("read_otherwise", "held_for_review", "listed_for_a_person", "silent")
    items += [min(told, key=lambda x: order.index(x["became"])) for told in ties.values()]         # one paper that shows it is enough
    return {"facts": len(items), **{k: sum(x["became"] == k for x in items) for k in order}, "items": items,
            "lines_for_a_person": sum(len(set(pred[d].get("unread") or []) | {h["line"] for h in pred[d].get("held") or []}) for d in docs)}


def _renamed(norm: dict, ids: dict[str, str]) -> dict:
    """An extraction with the reference's ids. What the reference does not know keeps its own id."""
    def new(x):
        return ids.get(x, x) if isinstance(x, str) else x

    events = [{**e, **{f: new(e.get(f)) for f in ("claimant", "location", "file", "contract", "from_account", "to_account") if e.get(f)},
               "participants": [{**p, "id": new(p["id"])} for p in e["participants"]], "devices": [new(d) for d in e.get("devices") or []],
               **({"denies": {**e["denies"], "target": new(e["denies"].get("target"))}} if isinstance(e.get("denies"), dict) else {})} for e in norm["events"]]
    return {**norm, "events": events, "relations": [{**r, "from": new(r["from"]), "to": new(r["to"])} for r in norm["relations"]]}


def _entities(entities: list[dict], known: list[dict], ids: dict[str, str]) -> dict:
    """People, companies and things of the reader against the reference's."""
    wanted = {e["id"] for e in known if e["type"] in ("Person", "Organization", "Device", "Account", "Contract", "File")}
    got = Counter(ids[e["id"]] for e in entities if e["id"] in ids)
    return {"reference": len(wanted), "found": len(wanted & set(got)), "one_taken_for_several": sorted(k for k, n in got.items() if n > 1),
            "not_in_reference": sorted(e["id"] for e in entities if e["id"] not in ids and e["type"] != "Location"),
            "not_found": sorted(wanted - set(got))}


def evaluate(cache_dir: Path | None = None, cases: Path | None = None, *, source: str = "cache", reference: Path | None = None,
             expected: Path | None = None, settings: CaseSettings | None = None, log=lambda *a: None) -> dict:
    """Score a reading of a case against its reference. Without `cases`, the bundled case.

    `source`: 'cache' for the extractions of a model stored in `cache_dir`, 'code' for what `build --source code` reads now."""
    if source not in ("cache", "code"):
        raise ValueError(f"scores are given for 'cache' or 'code', not {source}")
    cache_dir = cache_dir or ROOT / "data" / "extracted"
    own_case = cases is not None and cases.resolve() != (ROOT / "case_files").resolve()
    cases = cases or ROOT / "case_files"
    if own_case and (reference is None or expected is None):
        raise ValueError("another case than the bundled one needs its reference facts and its expected contradictions")
    settings = settings or settings_for(cases)
    gt = {k: v for k, v in json.loads((reference or ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8")).items()
          if not k.startswith("_")}
    planted = [tuple(x) for x in json.loads(expected.read_text(encoding="utf-8"))["contradictions"]] if expected else EXPECTED_BASE
    known = list({e["id"]: e for raw in gt.values() for e in raw.get("entities", []) if isinstance(e, dict) and e.get("id")}.values())
    ref, missing_docs, linked, facts = _normalised_docs(gt, cases, settings=settings), [], None, None
    if source == "cache":
        pred_raw = {}
        for doc_id in gt:
            p = cache_dir / f"{doc_id}.json"
            pred_raw[doc_id] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"events": []}
        missing_docs = [d for d in gt if not (cache_dir / f"{d}.json").exists()]
        pred = _normalised_docs(pred_raw, cases, known, settings)
    else:
        facts = read_facts(cases, source, settings, log=log)
        found = [e for e in facts.registry.entities.values() if e["type"] != "Location"]
        ids = match_entities(found, known)
        linked = _entities(found, known, ids)
        pred = {doc_id: _renamed(norm, ids) for _, doc_id, norm, _, _ in facts.documents}
        # a computer stands where an equipment list says: the graph adds the place to its events (graph.enrich)
        stands = {r["from"]: r["to"] for n in pred.values() for r in n["relations"] if r["type"] == "LOCATED_IN" and r["admissible"]}
        for n in pred.values():
            for e in n["events"]:
                e["location"] = e.get("location") or next((stands[d] for d in e.get("devices") or [] if d in stands), None)
        pred_raw = pred = {d: pred.get(d) or _normalised_docs({d: {"events": []}}, cases, None, settings)[d] for d in gt}

    ungrounded = sum(0 if e["grounded"] else 1 for d in gt for e in pred[d]["events"])
    n_pred = sum(len(pred[d]["events"]) for d in gt)
    strict_pairs, _ = _pairs(gt, ref, pred, strict=True)
    res = {"dataset": DATASET if not own_case else {"name": settings.name or cases.name, "documents": len(gt), "split": None},
           "source": source,
           "events": {**_score_events(gt, ref, pred, strict=False), "ungrounded": ungrounded,
                      "quote_support_rate": ratio(n_pred - ungrounded, n_pred)},
           "events_strict": _score_events(gt, ref, pred, strict=True),
           "field_accuracy": _field_accuracy(gt, ref, pred),
           "admission": _admission(gt, pred, strict_pairs),
           "relations": _relations(gt, ref, pred),
           **({"entities": linked, "not_read": _not_read(gt, ref, pred, {doc_id: read_document(path) for path, doc_id, *_ in facts.documents})} if linked else {}),
           "schema": _schema(gt, pred),
           "abstention": _abstention(gt, ref, pred_raw, missing_docs),
           "documents_missing_from_cache": missing_docs}
    if missing_docs:
        res["findings"] = {"planted": len(planted), "found": None, "reported": None, "recall": None,
                           "precision": None, "f1": None, "missed": ["(extraction incomplete)"], "unexpected": [],
                           "per_rule": {},
                           "false_positives": None, "false_positives_per_100_documents": None}   # not evaluated
        return res
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "eval.rl"
        if facts is None:
            build(cases, out, source="cache", cache_dir=cache_dir, settings=settings, log=lambda *a: None)
        else:
            write_facts(facts, out, source, settings)
        db = graph.connect(out)
        findings = run_rules(db)
        names = {r["id"]: r["name"] for r in graph.q(
            db, "MATCH (n) WHERE n.id IS NOT NULL AND n.name IS NOT NULL RETURN n.id AS id, n.name AS name")}
        db.close()
    res["findings"] = score(findings, planted, names)
    res["findings"]["false_positives_per_100_documents"] = round(
        100 * res["findings"]["false_positives"] / len(gt), 1)
    return res


def differences(res_docs, ref: dict, pred: dict) -> list[str]:
    """For a person who looks at errors: reference events nobody read and read events the reference lacks."""
    pairs, _ = _pairs(res_docs, ref, pred, strict=False)
    out = []
    for d in res_docs:
        hit = set(pairs[d].values())
        for label, events in (("missed", [e for i, e in enumerate(ref[d]["events"]) if i not in hit]),
                              ("extra", [e for i, e in enumerate(pred[d]["events"]) if i not in pairs[d]])):
            out += [f"{d} {label} {e['kind']} {e['at']} {', '.join(p['id'] + '/' + str(p.get('role')) for p in e['participants'])} | {(e.get('quote') or '')[:90]}" for e in events]
    return out


SCORE_COLUMNS = ["Extraction", "Events P / R / F1 (partial)", "Matched (partial)", "Events P / R / F1 (strict)",
                 "Matched (strict)", "Ungrounded quotes", "Contradictions P / R / F1", "Contradictions found", "Measured"]
CHECK_COLUMNS = ["Extraction", "Quotes found in their document", "Documents that follow the schema",
                 "Admitted facts matching the reference", "Matching facts admitted", "Non-matching facts held back",
                 "Documents with nothing extracted", "False findings per 100 documents", "Measured"]


def _put_row(text: str, start: str, end: str, columns: list[str], row: str, label: str) -> str:
    """Put `row` into the table between `start` and `end`, replacing the row with the same label.
    Rows written by an older scorer have other columns: they are dropped, re-run `alibi eval` for them."""
    head, rest = text.split(start, 1)
    block, tail = rest.split(end, 1)
    rows = [ln for ln in block.strip().splitlines() if ln.startswith("| ") and not ln.startswith(f"| {columns[0]} |")
            and not set(ln.replace("|", "").strip()) <= set("-: ")]
    rows = [r for r in rows if not r.startswith(f"| {label} |") and r.count("|") == row.count("|")] + [row]
    table = "| " + " | ".join(columns) + " |\n|" + "---|" * len(columns) + "\n" + "\n".join(rows)
    return head + start + "\n" + table + "\n" + end + tail


def _check_row(res: dict, label: str, day: str) -> str:
    """Quote support, schema validity, what the validator admitted and held back, abstention and false
    findings: the checks of roadmap 1.4 (B15), as counts where a count says more than a rate."""
    ev, sc, ad, ab, fi = res["events"], res["schema"], res["admission"], res["abstention"], res["findings"]
    fp = fi.get("false_positives_per_100_documents")
    return (f"| {label} | {shown(ev['quote_support_rate'])} | {sc['valid_documents']}/{sc['documents']} "
            f"| {ad['admitted_correct']}/{ad['admitted_correct'] + ad['admitted_wrong']} "
            f"| {ad['admitted_correct']}/{ad['admitted_correct'] + ad['held_correct']} "
            f"| {ad['held_wrong']}/{ad['held_wrong'] + ad['admitted_wrong']} "
            f"| {ab['documents_with_no_events']}/{ab['documents_with_reference_events']} "
            f"| {'not run' if fp is None else f'{fp:.1f}'} | {day} |")


def write_readme(res: dict, label: str, readme: Path | None = None) -> None:
    """Write this extraction's row into the README score table (between the EVAL markers) and, if the
    README has the EVAL-CHECKS markers, into the table of checks."""
    readme = readme or ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    if README_START not in text:
        raise SystemExit("README.md has no <!-- EVAL:START --> marker")
    ev, st, fi = res["events"], res["events_strict"], res["findings"]
    day = date.today().isoformat()

    def prf(x):
        return " / ".join(shown(x[k]) for k in ("precision", "recall", "f1"))
    row = (f"| {label} | {prf(ev)} | {ev['tp']}/{ev['tp'] + ev['fn']} | {prf(st)} | {st['tp']}/{st['tp'] + st['fn']} "
           f"| {ev['ungrounded']} | {prf(fi)} | {'not run' if fi['found'] is None else fi['found']}/{fi['planted']} | {day} |")
    text = _put_row(text, README_START, README_END, SCORE_COLUMNS, row, label)
    if CHECKS_START in text:
        text = _put_row(text, CHECKS_START, CHECKS_END, CHECK_COLUMNS, _check_row(res, label, day), label)
    readme.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=1))
