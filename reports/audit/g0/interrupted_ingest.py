# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""G0 reproduction (no source edits): an ingest that fails on its 2nd file leaves the 1st file's facts
in case.rl with no audit 'import' entry and no rule run. Usage: python interrupted_ingest.py <repo>"""
import shutil, sys, tempfile
from pathlib import Path
repo = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(repo))
from alibi import audit, graph, integrity
from alibi.pipeline import ingest_new, build

tmp = Path(tempfile.mkdtemp())
case = tmp / "case.rl"
build(repo / "case_files", case, source="ground_truth", log=lambda *a: None)
good = repo / "demo_upload" / "31_bank_statement_rustam_aliev_personal_2026-04.txt"
bad = tmp / "99_unknown_note.txt"
bad.write_text("Note: R. Aliev met the vendor on 2026-04-30 at 10:00.\n", encoding="utf-8")

db = graph.connect(case)
before = {"docs": graph.q(db, "MATCH (d:Document) RETURN count(d) AS n")[0]["n"],
          "trail": len(audit.trail(db)),
          "runs": graph.q(db, "MATCH (r:RuleRun) RETURN count(r) AS n")[0]["n"]}
db.close()
try:
    ingest_new(case, [good, bad], llm=None, allow_reference=True, cache_dir=tmp / "cache", log=lambda *a: None)
    print("ingest finished without error (unexpected)")
except RuntimeError as e:
    print("ingest raised:", e)
db = graph.connect(case)
after = {"docs": graph.q(db, "MATCH (d:Document) RETURN count(d) AS n")[0]["n"],
         "trail": len(audit.trail(db)),
         "runs": graph.q(db, "MATCH (r:RuleRun) RETURN count(r) AS n")[0]["n"],
         "doc31_in_graph": graph.q(db, "MATCH (d:Document {id: $d}) RETURN count(d) AS n", {"d": good.stem})[0]["n"],
         "doc31_events": graph.q(db, "MATCH (e:Event)-[:SOURCED_FROM]->(:Document {id: $d}) RETURN count(e) AS n", {"d": good.stem})[0]["n"],
         "last_audit_action": audit.trail(db)[-1]["action"]}
res = integrity.check(db)
db.close()
print("before:", before)
print("after: ", after)
fails = {"ok": res["ok"], "failed": [c["check"] for c in res["checks"] if not c["ok"]], "warnings": res["warnings"]}
print("alibi check failures:", fails)
shutil.rmtree(tmp, ignore_errors=True)
