# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Read-only, minimal data access for the guided workspace."""
from pathlib import Path
from . import graph
from .agent import evidence_pack
from .rules import load_findings, SEVERITY_ORDER


def overview(path: Path) -> dict:
    db = graph.connect(path, read_only=True)
    try:
        stats = graph.stats(db)["nodes"]
        findings = load_findings(db)
        held = graph.q(db, "MATCH (x:Quarantine) WHERE x.settled_by IS NULL RETURN count(x) AS n")[0]["n"]
        return {"documents": stats.get("Document", 0), "held": held,
                "findings": sorted(findings, key=lambda f: (SEVERITY_ORDER.get(f["severity"], 9), f["rule"], f["title"], f["id"]))}
    finally:
        db.close()


def finding_evidence(path: Path, finding_id: str) -> list[dict]:
    db = graph.connect(path, read_only=True)
    try:
        return evidence_pack(db, {"id": finding_id})
    finally:
        db.close()
