# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Command line: python -m alibi <command>

  add      add new documents to an existing case.rl and report NEW findings
  build    documents -> case.rl          (read by code, no model; --source llm: written out by a local model)
  investigate  fresh documents -> verified findings and integrity-gated case
  detect   run the 10 Cypher rules, write Findings into case.rl, print them
  settings show a case's time zone, places and rule thresholds, check a settings file, or print a template
  explain  attach LLM explanations to findings (local model)
  brief    print the case brief
  path     shortest chain of facts between two entities
  ask      natural-language question -> read-only Cypher -> rows
  eval     score the LLM extraction cache against data/ground_truth.json
  selftest check that the evaluator and the validator catch planted errors (reports/evaluator_self_tests.json)
  adversarial  plant the attacks of plan 6.3 in a copy of the demo case (reports/adversarial_report.json)
  check    integrity of case.rl: sources, quotes, hashes, held-back items, rule runs, audit trail
  stats    node / relationship counts
  report   export stored evidence and integrity as JSON (read-only)
  lock     lock a case (or any file) with a password: case.rl -> case.rl.age
  unlock   open a locked file again
  versions  list current document digests and recorded predecessor text digests
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import graph
from .agent import ask_full, case_brief, connect_dots, describe_path, explain_all
from .llm import LLM
from .pipeline import ROOT, SOURCES, build
from .private import Locked
from .rules import load_findings, run_rules, write_findings
from .settings import SettingsError

DEFAULT_CASE = ROOT / "case.rl"
SEV_MARK = {"critical": "!!!", "high": "!! ", "medium": "!  ", "low": ".  "}


def _settings(a):
    from .settings import load_settings
    given = getattr(a, "settings", None)
    return load_settings(Path(given)) if given else None


def cmd_build(a):
    print(f"Building {a.out} from {a.cases} (source: {a.source})")
    from .acceleration import AccelerationContext
    context = AccelerationContext(workers=a.workers) if a.workers else None
    res = build(Path(a.cases), Path(a.out), source=a.source, cache_dir=Path(a.cache), acceleration=context,
                settings=_settings(a))
    if context is not None:
        res['acceleration'] = context.stats()
    print(json.dumps(res, indent=1, default=str))


def cmd_investigate(a):
    from .investigate import investigate
    result = investigate(Path(a.cases), Path(a.out), source=a.source, cache_dir=Path(a.cache),
                         workers=a.workers, require_structured=a.require_structured,
                         max_quarantined=a.max_quarantined, settings=_settings(a),
                         log=lambda *msg: print(*msg, file=sys.stderr))
    print(json.dumps(result, ensure_ascii=True, indent=2, default=str))


def cmd_detect(a):
    from .settings import change_rules
    new_settings = _settings(a)
    db = graph.connect(a.case)
    try:
        with graph.transaction(db):     # old findings are replaced only if the whole run succeeds
            if new_settings is not None:
                change_rules(db, new_settings)
            findings = run_rules(db)
            new = set(write_findings(db, findings))
    finally:
        db.close()
    for f in findings:
        print(f"{SEV_MARK[f['severity']]} [{f['rule']}] {f['title']}" + ("   <- NEW" if f["id"] in new and len(new) < len(findings) else ""))
        if a.verbose:
            print("      " + f["explanation"] + "\n")
    print(f"\n{len(findings)} findings written to {a.case}")


def cmd_scan(a):
    """What the recogniser reads on a scan, with the lines it is not sure of; --sheet writes them out for a person to compare."""
    from .documents import UnreadableDocument, check_sheet, checked_file, read_document, scan_of
    for path in map(Path, a.files):
        try:
            text, scan = read_document(path), scan_of(path)
            if scan is None or not (scan.pages or scan.unread):
                print(f"{path.name}: no scanned page")
                continue
            print(f"== {path.name}" + (f", lines {', '.join(map(str, scan.checked))} compared with the page by {scan.checked_by}" if scan.checked else ""))
            for n, line in enumerate(text.splitlines(), 1):
                print(f"{n:>4}  {line}" + (f"      <- not sure of: {' '.join(scan.doubts[n])}" if n in scan.doubts else ""))
            for w in scan.warnings():
                print(f"  ! {w}")
            sheet = checked_file(path)
            if a.sheet and sheet.exists():
                print(f"  ! {sheet.name} is there already and was not touched")
            elif a.sheet and (scan.doubts or a.every):
                sheet.write_text(json.dumps(check_sheet(path, a.every), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                print(f"  {len(text.splitlines()) if a.every else len(scan.doubts)} lines to compare with the page: {sheet.name}. Write the line as it is printed into 'on_the_page', or ok, or - if there is no such line, "
                      "and your name into 'checked_by'; `build` and `add` read the sheet with the scan.")
        except (UnreadableDocument, OSError) as e:
            raise SystemExit(f"  ! {e}") from e


def cmd_settings(a):
    """Show or check; nothing is changed."""
    from .rules import RULES
    from .settings import LIMITS, default_settings, from_db, load_settings, rule_name
    if a.template:
        base = default_settings()
        print(json.dumps({
            "_comment": "Settings of one case. Leave out what should keep the default. Limits of the thresholds: "
                        + ", ".join(f"{k} {lo}-{hi}" for k, (lo, hi) in LIMITS.items()),
            "name": "", "timezone": base.timezone, "locations": [dict(base.locations[0])], "timezones": dict(list(base.timezones.items())[:2]),
            "rules": {rule_name(r): r.params for r in RULES if r.params}}, ensure_ascii=False, indent=2))
        return
    if a.check:
        settings, where = load_settings(Path(a.check)), a.check
    else:
        db = graph.connect(a.case, read_only=True)
        try:
            settings, where = from_db(db), a.case
        finally:
            db.close()
    print(f"{where}: {settings.name or 'no name'}; source of the settings: {settings.source}")
    print(f"time zone {settings.timezone}; {len(settings.locations)} places; zones of places: "
          + (", ".join(f"{k} {v}" for k, v in settings.timezones.items()) or "none"))
    for r in RULES:
        if r.params:
            own = settings.rules.get(rule_name(r), {})
            print(f"  {rule_name(r):17} " + ", ".join(f"{k} {own.get(k, v)}" + (f" (default {v})" if k in own else "")
                                                     for k, v in r.params.items()))


def cmd_explain(a):
    db = graph.connect(a.case)
    try:
        n = explain_all(db, LLM())
    finally:
        db.close()
    print(f"{n} findings explained.")


def cmd_brief(a):
    db = graph.connect(a.case, read_only=True)
    try:
        text, src = case_brief(db, LLM())
    finally:
        db.close()
    print(f"[{src}]\n{text}")


def cmd_path(a):
    db = graph.connect(a.case, read_only=True)
    try:
        steps = connect_dots(db, a.a, a.b)
    finally:
        db.close()
    print(describe_path(steps) if steps else "No fact path found.")
    for s in steps:
        if s.get("doc"):
            print(f"   [{s['doc']}] {s['quote']}")


def cmd_centrality(a):
    from .centrality import RELATIONS, centrality
    try:
        report = centrality(a.case, a.relations or RELATIONS)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(report, indent=2))


def cmd_evidence_tree(a):
    from .evidence_tree import evidence_tree
    try:
        result = evidence_tree(a.case, a.entities)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(result, indent=2))


def cmd_mcp(a):
    from .mcp_server import serve
    serve(a.case)


def cmd_ask(a):
    from .llm import LLMError
    try:
        cypher, res = ask_full(LLM(), a.case, a.question)
    except LLMError as exc:
        raise SystemExit(
            f"No local language model answered ({exc}).\n"
            "'ask' turns a question into Cypher with a local model (see README, 'Running with a local LLM').\n"
            "Without a model you can still:\n"
            "  python -m alibi report                         stored findings, quotes and hashes (read-only JSON)\n"
            "  python -m alibi evidence-tree ID ID [ID ...]   source-cited connection between entities\n"
            "  python -m alibi mcp                            let an AI agent (Claude, ChatGPT...) read the case") from exc
    print(cypher + "\n")
    if res["reads_held_back"]:
        print("NOTE: " + graph.HELD_BACK_NOTE + "\n")
    for r in res["rows"]:
        print(json.dumps(r, ensure_ascii=False, default=str))
    if res["truncated"]:
        print(f"(first {graph.QUERY_MAX_ROWS} rows)")


def cmd_eval(a):
    from .evaluate import evaluate, write_readme
    from .settings import load_settings
    if a.cases and not (a.reference and a.expected):
        raise SystemExit("--cases needs --reference (the facts) and --expected (the contradictions) of that case")
    res = evaluate(Path(a.cache), Path(a.cases) if a.cases else None, source=a.source, reference=Path(a.reference) if a.reference else None,
                   expected=Path(a.expected) if a.expected else None, settings=load_settings(Path(a.settings)) if a.settings else None)
    print(json.dumps(res, indent=1, ensure_ascii=False))
    if a.write_readme and a.cases:
        raise SystemExit("README.md holds the scores of the bundled case; the others are in unseen_cases/README.md")
    if a.write_readme:
        label = a.label or LLM().cfg.model
        write_readme(res, label)
        print(f"README.md updated (row: {label})")


def cmd_check(a):
    from .integrity import check
    db = graph.connect(a.case, read_only=True)
    try:
        res = check(db)
    finally:
        db.close()
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        print(", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in res["counts"].items()) + "\n")
        for c in res["checks"]:
            print(f"{'ok  ' if c['ok'] else 'FAIL'} {c['check']}: {c['what']}"
                  + ("" if c["ok"] else f"\n       {c['violations']} violation(s), e.g. " + "; ".join(c["examples"][:3])))
        for w in res["warnings"]:
            print(f"note {w}")
        print("\n" + ("All checks passed." if res["ok"] else "Integrity check FAILED."))
    return 0 if res["ok"] else 1


def _ask_password(a, new: bool) -> str:
    if a.password_file:
        lines = Path(a.password_file).read_text(encoding="utf-8-sig").splitlines()
        return lines[0] if lines else ""
    from getpass import getpass
    password = getpass("Password: ")
    if new and getpass("The same password again: ") != password:
        raise SystemExit("The two passwords are different. Nothing was changed.")
    return password


def _case_files(a) -> list[Path]:
    from .private import with_copy
    return list(dict.fromkeys(x for f in a.files or [DEFAULT_CASE] for x in with_copy(f)))


def cmd_lock(a):
    from .private import lock
    files = _case_files(a)
    for f, out in zip(files, lock(files, _ask_password(a, new=True), keep=a.keep)):
        print(f"{out} is locked; {f} was {'left open beside it' if a.keep else 'removed'}.")
    print("Keep the password: without it nobody can open the file, and it cannot be reset.\n"
          "Not locked: the source documents, data/extracted, uploads and exported reports. A removed file can stay on the disk\n"
          "until something is written over it; encrypting the whole disk (BitLocker, FileVault, LUKS) covers that.")


def cmd_unlock(a):
    from .private import unlock
    for f in unlock(_case_files(a), _ask_password(a, new=False), keep=a.keep):
        print(f"{f} is open.")


def cmd_selftest(a):
    from .selftest import write
    res = write(Path(a.out))
    for part in ("evaluator", "validator"):
        for row in res[part]:
            print(f"{'ok  ' if row['ok'] else 'FAIL'} {part:9} {row['case']}")
    s = res["summary"]
    print(f"\nevaluator {s['evaluator']}, validator {s['validator']} -> {a.out}")
    return 0 if s["all_ok"] else 1


def cmd_adversarial(a):
    from .adversarial import write
    res = write(Path(a.out))
    s = res["summary"]
    print(f"\n{s['scenarios']} scenarios, {s['planted']} planted facts: {s['held']} held, {s['cleared']} cleared, "
          f"{s['not_written'] + s['removed']} not written or removed, {s['validator_misses']} admitted; "
          f"{s['findings_citing_attack_facts']} findings cite planted facts -> {a.out}")
    for name in s["unexplained_misses"]:
        print(f"FAIL {name}: an attack got through and no known gap explains it")
    for name in s["gaps_not_reproduced"]:
        print(f"FAIL {name}: the known gap no longer shows; update the scenario and the report")
    return 1 if s["unexplained_misses"] or s["gaps_not_reproduced"] else 0


def cmd_add(a):
    from .pipeline import ingest_new
    from .acceleration import AccelerationContext
    context = AccelerationContext(workers=a.workers) if a.workers else None
    if not a.no_backup and Path(a.case).exists():
        from .pipeline import backup_case
        print(f"Copy of the case before this import: {backup_case(Path(a.case))}")
    rep = ingest_new(Path(a.case), [Path(f) for f in a.files], llm=LLM() if a.source == "llm" and not a.no_llm else None, acceleration=context,
                     reactive=a.reactive, source=a.source)
    print(f"\n{len(rep['new_findings'])} NEW findings ({rep['total_findings']} total):")
    for f in rep["new_findings"]:
        print(f"{SEV_MARK[f['severity']]} [{f['rule']}] {f['title']}")


def _alike(a):
    """The entries for the lines that look like the ones a person has entered, and what kept others out."""
    from .by_example import propose
    db = graph.connect(a.case, read_only=True)
    try:
        found = propose(db, a.ignore or [])
    finally:
        db.close()
    print(json.dumps(found["take_back"] + found["entries"], ensure_ascii=False, indent=1))

    def say(text):
        print(text, file=sys.stderr)
    say(f"{len(found['entries'])} line(s) look like a line you have entered. Nothing is in the case yet: save this list, take out the lines that are\n"
        "not what it says, and enter it: python -m alibi review --enter FILE --by \"Your Name\"")
    if found["more"]:
        say(f"{found['more']} more line(s) will be listed when these are entered.")
    if found["take_back"]:
        say(f"{len(found['take_back'])} of the list take back what was entered after a line that turned out to be read wrongly.")
    for x in found["differ"]:
        say(f"Left out, {len(x['lines'])} line(s) like {x['like']} but for " + "; ".join(f"{c['column']}: '{c['shown']}' there, {', '.join(repr(h) for h in c['here'])} here" for c in x["columns"])
            + f" ({', '.join(x['lines'][:4])}{', ...' if len(x['lines']) > 4 else ''})")
    if found["differ"]:
        say("  Enter one of those lines too, and the lines like it follow. If a column means nothing for the fact: --ignore \"its heading\".")
    for x in found["refused"]:
        say(f"Left out, {x['document']}:{x['line']} like {x['like']}: {x['why']}")
    for x in found["unfit"]:
        say(f"{x['line']} shows no form: {x['why']}")


def cmd_review(a):
    """The lines a person should read, as a list to fill in; the entries of a filled-in list; the entries made so far."""
    from .by_hand import EntryError, enter, entered, todo
    if a.alike:
        return _alike(a)
    if a.enter is None:
        db = graph.connect(a.case, read_only=True)
        try:
            rows = entered(db) if a.entered else todo(db)
        finally:
            db.close()
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        if not a.entered:
            print(f"{len(rows)} line(s) for a person to read. Save this list, add to a line what it says, for example\n"
                  '  "kind": "ARRIVAL", "at": "04.03.2026 02:30", "people": {"Full Name": ""}, "place": "Head office"\n'
                  'or "nothing": true, and enter it: python -m alibi review --enter FILE --by "Your Name"', file=sys.stderr)
        return
    try:
        entries = json.loads(Path(a.enter).read_text(encoding="utf-8-sig"))
        if Path(a.case).exists():
            from .pipeline import backup_case
            print(f"Copy of the case before this: {backup_case(Path(a.case))}")
        rep = enter(Path(a.case), entries, a.by or "")
        if any(isinstance(e, dict) and (e.get("kind") or e.get("relation")) and not e.get("like") for e in entries):
            print("The lines that look like this one can be entered at one time. To see them: python -m alibi review --alike")
    except (EntryError, ValueError) as e:
        confirm = "\nIf you know it from elsewhere, add \"confirm\": true and a \"note\" that says how." if getattr(e, "missing", None) else ""
        raise SystemExit(f"Not entered: {e}{confirm}\nThe case is as it was.") from None
    print(f"\n{len(rep['new_findings'])} NEW findings ({rep['total_findings']} total):")
    for f in rep["new_findings"]:
        print(f"{SEV_MARK[f['severity']]} [{f['rule']}] {f['title']}")
    for title in rep["gone_findings"]:
        print(f"  no longer found: {title}")


def cmd_report(a):
    from .report import report_json
    # stdout only: never overwrite the open case file.
    # UTF-8 bytes: a Windows console or pipe encoding must not change or reject a name.
    data = report_json(Path(a.case))
    sys.stdout.flush()
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def cmd_preview(a):
    from .acceleration import parallel_preview
    print(json.dumps(parallel_preview(Path(a.case),workers=a.workers),ensure_ascii=False,default=str,indent=2))


def cmd_stats(a):
    db = graph.connect(a.case, read_only=True)
    try:
        print(json.dumps(graph.stats(db), indent=1))
        print(f"findings: {len(load_findings(db))}")
    finally:
        db.close()


def cmd_versions(a):
    """Inspect version metadata retained in an existing case, without migrating it."""
    db = graph.connect(a.case, read_only=True)
    try:
        documents = graph.q(db, """
            MATCH (d:Document)
            RETURN d.id AS document_id, d.sha256 AS current_text_sha256,
                   d.file_sha256 AS current_file_sha256,
                   coalesce(d.previous_sha256, []) AS previous_text_sha256
            ORDER BY document_id
        """)
    finally:
        db.close()
    print(json.dumps({"schema": "alibi.document-digests.v1", "documents": documents}, indent=2))


def main(argv=None):
    p = argparse.ArgumentParser(prog="alibi", description="Local forensic & audit graph agent on Relate")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build"); b.set_defaults(fn=cmd_build)
    b.add_argument("--cases", default=str(ROOT / "case_files"))
    b.add_argument("--out", default=str(DEFAULT_CASE))
    b.add_argument("--source", choices=SOURCES, default="code", help="code: read by code, no model; auto: the same into a new, separate case file; llm: a local model writes out "
                   "each document; cache: only what a model wrote earlier; ground_truth: the reference of the bundled case; structured_*: nothing but booked transfers")
    b.add_argument("--settings", help="the case's time zone, places and rule thresholds (default: case_settings.json among the documents)")
    b.add_argument("--workers", type=int, choices=range(1,5), default=0, help="opt-in bounded parallel document reading")
    b.add_argument("--cache", default=str(ROOT / "data" / "extracted"), help="where raw LLM extractions are cached")

    inv = sub.add_parser("investigate", help="fresh input to verified findings, published atomically")
    inv.set_defaults(fn=cmd_investigate)
    inv.add_argument("--cases", required=True)
    inv.add_argument("--out", required=True, help="separate .rl output file")
    inv.add_argument("--source", choices=["auto", "structured_ledger", "structured_csv"], default="auto")
    inv.add_argument("--cache", default=str(ROOT / "data" / "extracted"))
    inv.add_argument("--settings", help="the case's time zone, places and rule thresholds (default: case_settings.json among the documents)")
    inv.add_argument("--workers", type=int, choices=range(1, 5), default=0)
    inv.add_argument("--require-structured", action="store_true", help="refuse model or cache based cases")
    inv.add_argument("--max-quarantined", type=int, help="optional upper bound on quarantined candidates")

    d = sub.add_parser("detect"); d.set_defaults(fn=cmd_detect)
    d.add_argument("--case", default=str(DEFAULT_CASE)); d.add_argument("-v", "--verbose", action="store_true")
    d.add_argument("--settings", help="a settings file whose rule thresholds this case uses from now on")

    se = sub.add_parser("settings", help="show a case's settings, check a settings file, or print a template")
    se.set_defaults(fn=cmd_settings)
    se.add_argument("--case", default=str(DEFAULT_CASE))
    se.add_argument("--check", metavar="FILE", help="check this settings file and show what it sets")
    se.add_argument("--template", action="store_true", help="print a settings file with every threshold, to start from")

    pr = sub.add_parser("preview", help="read-only parallel rule preview on verified snapshot")
    pr.set_defaults(fn=cmd_preview)
    pr.add_argument("--case", default=str(DEFAULT_CASE))
    pr.add_argument("--workers", type=int, choices=range(1,5), default=4)

    versions = sub.add_parser("versions", help="list stored document digests (read-only)")
    versions.set_defaults(fn=cmd_versions)
    versions.add_argument("--case", default=str(DEFAULT_CASE))

    for name, fn in (("explain", cmd_explain), ("brief", cmd_brief), ("stats", cmd_stats), ("report", cmd_report)):
        s = sub.add_parser(name); s.set_defaults(fn=fn); s.add_argument("--case", default=str(DEFAULT_CASE))

    ranking = sub.add_parser("centrality", help="rank source-cited bridges, incoming links and communities")
    ranking.set_defaults(fn=cmd_centrality)
    ranking.add_argument("--case", default=str(DEFAULT_CASE))
    ranking.add_argument("--relations", nargs="+", choices=["OWNS", "RELATED_TO", "PAID"])

    tree = sub.add_parser("evidence-tree", help="connect entities using source-backed relationships")
    tree.set_defaults(fn=cmd_evidence_tree)
    tree.add_argument("entities", nargs="+")
    tree.add_argument("--case", default=str(DEFAULT_CASE))

    pa = sub.add_parser("path"); pa.set_defaults(fn=cmd_path)
    pa.add_argument("a"); pa.add_argument("b"); pa.add_argument("--case", default=str(DEFAULT_CASE))

    mc = sub.add_parser("mcp", help="read-only MCP server over stdio for AI agents")
    mc.set_defaults(fn=cmd_mcp); mc.add_argument("--case", default=str(DEFAULT_CASE))

    q = sub.add_parser("ask"); q.set_defaults(fn=cmd_ask)
    q.add_argument("question"); q.add_argument("--case", default=str(DEFAULT_CASE))

    ev = sub.add_parser("eval"); ev.set_defaults(fn=cmd_eval)
    ev.add_argument("--cache", default=str(ROOT / "data" / "extracted"))
    ev.add_argument("--source", choices=["cache", "code"], default="cache",
                    help="cache: what a model wrote out of each document (--cache); code: what `build --source code` reads now")
    ev.add_argument("--cases", help="the documents of another case (default: the bundled one)")
    ev.add_argument("--reference", help="the facts of that case, as in data/ground_truth.json")
    ev.add_argument("--expected", help="the contradictions planted in it, as in unseen_cases/*/expected.json")
    ev.add_argument("--settings", help="its case_settings.json, if it is not among the documents")
    ev.add_argument("--write-readme", action="store_true", help="write the scores into README.md")
    ev.add_argument("--label", help="row label in README (default: model name)")

    ad = sub.add_parser("add"); ad.set_defaults(fn=cmd_add)
    ad.add_argument("files", nargs="+"); ad.add_argument("--case", default=str(DEFAULT_CASE))
    ad.add_argument("--workers", type=int, choices=range(1,5), default=0, help="opt-in bounded parallel document reading")
    ad.add_argument("--source", choices=["code", "llm"], default="code", help="code: read by code, no model; llm: what a local model writes out of each document")
    ad.add_argument("--no-llm", action="store_true", help="with --source llm: only its earlier output and the stored reference")
    ad.add_argument("--no-backup", action="store_true", help="do not keep a copy of the case file as it was (<case>.backup.rl)")
    ad.add_argument("--reactive", action="store_true",
                    help="re-derive and re-check only what the new documents can change (same findings)")

    sc = sub.add_parser("scan", help="what the recogniser reads on a scanned PDF or a picture, and what it is not sure of")
    sc.set_defaults(fn=cmd_scan)
    sc.add_argument("files", nargs="+", metavar="FILE")
    sc.add_argument("--every", action="store_true", help="with --sheet: every line, not only the doubtful ones")
    sc.add_argument("--sheet", action="store_true", help="write the doubtful lines next to the scan, for a person to compare with the page")

    rv = sub.add_parser("review", help="the lines a person should read, and the facts a person enters or sets aside")
    rv.set_defaults(fn=cmd_review)
    rv.add_argument("--case", default=str(DEFAULT_CASE))
    rv.add_argument("--enter", metavar="FILE", help="take the entries of this file: the list this command prints, filled in")
    rv.add_argument("--by", help="who enters them (each entry may also say it itself)")
    rv.add_argument("--entered", action="store_true", help="print what people entered so far, to enter it again in a case built anew")
    rv.add_argument("--alike", action="store_true", help="print the entries for the lines that look like the ones entered so far, to read and to enter")
    rv.add_argument("--ignore", metavar="COLUMN", action="append", help="with --alike: a column that means nothing for the fact, by its heading or as 'column 5'")

    ck = sub.add_parser("check"); ck.set_defaults(fn=cmd_check)
    ck.add_argument("--case", default=str(DEFAULT_CASE)); ck.add_argument("--json", action="store_true")

    for name, fn, text in (("lock", cmd_lock, "lock a case or any other file with a password (age format)"), ("unlock", cmd_unlock, "open a locked file")):
        lk = sub.add_parser(name, help=text); lk.set_defaults(fn=fn)
        lk.add_argument("files", nargs="*", help="default: case.rl; the copy kept by `add` is locked with its case")
        lk.add_argument("--keep", action="store_true", help="leave the file it was made from")
        lk.add_argument("--password-file", help="read the password from the first line of this file instead of asking")

    st = sub.add_parser("selftest"); st.set_defaults(fn=cmd_selftest)
    st.add_argument("--out", default=str(ROOT / "reports" / "evaluator_self_tests.json"))
    av = sub.add_parser("adversarial"); av.set_defaults(fn=cmd_adversarial)
    av.add_argument("--out", default=str(ROOT / "reports" / "adversarial_report.json"))

    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except SettingsError as e:
        raise SystemExit(f"Settings: {e}") from e
    except Locked as e:
        raise SystemExit(str(e)) from e


if __name__ == "__main__":
    sys.exit(main())
