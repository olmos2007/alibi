# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Read-only export of stored rule findings, evidence and provenance (no LLM)."""
from __future__ import annotations
import json
from pathlib import Path
from . import audit, graph
from .agent import evidence_pack
from .integrity import check
from .rules import load_findings

def evidence_report(path: Path) -> dict:
    path=Path(path)
    if not path.is_file():
        raise ValueError("Select an existing persistent case file")
    db=graph.connect(path,read_only=True)
    try:
        integrity=check(db)
        docs=graph.q(db,"MATCH (d:Document) RETURN d.id AS id, d.sha256 AS text_sha256, "
                     "d.file_sha256 AS file_sha256, d.extraction AS extraction, d.parser AS parser, "
                     "d.model AS model, d.prompt_sha256 AS prompt_sha256 ORDER BY d.id")
        runs=graph.q(db,"MATCH (r:RuleRun) RETURN r.id AS id, r.at AS at, r.commit AS commit, "
                     "r.rules_sha256 AS rules_sha256, r.audit_seq AS audit_seq ORDER BY r.audit_seq")
        entries=audit.trail(db)
        findings=[]
        for f in load_findings(db):
            findings.append({k:f.get(k) for k in ("id","rule","rule_name","severity","title","question",
                                                 "rule_sha256","facts","subjects","evidence_docs","corroborated_by")} |
                            {"rule_explanation":f.get("template_explanation") or
                             (f.get("explanation") if f.get("explanation_source")=="template" else None),
                             "evidence":evidence_pack(db,f)})
        return {"format":"alibi-evidence-report/1","case_file":path.name,
                "scope":"Stored analytical leads; not a new rule run, source authentication or finding of guilt.",
                "integrity":integrity,"documents":docs,"latest_rule_run":runs[-1] if runs else None,
                "audit_head":entries[-1]["sha"] if entries else None,
                "findings":findings}
    finally:
        db.close()

def report_json(path: Path) -> bytes:
    return (json.dumps(evidence_report(path),ensure_ascii=False,indent=2,sort_keys=True,default=str)+"\n").encode("utf-8")
