"""A fresh, atomic full-cycle investigation with an explicit quality report.

A completed rule run is not evidence that extraction recall is high. Report what
was actually handled, and do not replace an earlier case until integrity passes.
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

from . import graph, pipeline
from .integrity import check
from .private import refuse_locked
from .rules import run_rules, write_findings
from .settings import FILE_NAME


def investigate(case_dir: Path, out: Path, *, source: str = "auto",
                cache_dir: Path | None = None, llm=None, workers: int = 0,
                require_structured: bool = False, max_quarantined: int | None = None,
                settings=None, log=print) -> dict:
    """Publish only after build, rule execution, explicit quality gates and integrity.

    The report counts extraction candidates/admissions, not ground-truth recall.
    A negative investigation (zero findings) is valid; zero admitted events is
    refused rather than silently presented as an investigation that found nothing.
    """
    case_dir, out = Path(case_dir), Path(out)
    if source not in {"auto", "structured_ledger", "structured_csv"}:
        raise ValueError("Investigation supports auto, structured_ledger or structured_csv")
    if out.suffix.lower() != ".rl" or out.is_dir() or out.is_symlink():
        raise ValueError("Investigation needs a separate regular .rl output file")
    if out.resolve() == (pipeline.ROOT / "case.rl").resolve():
        raise ValueError("Refusing to replace bundled case.rl")
    refuse_locked(out)
    if not case_dir.is_dir():
        raise ValueError("Investigation input must be a directory")
    from .documents import SUFFIXES
    # The new workflow must never silently omit an input (.xlsx, scan, nested
    # directory). The caller prepares an explicit, flat set of supported files.
    inputs = [p for p in case_dir.iterdir() if p.name != FILE_NAME or not p.is_file()]
    if not inputs:
        raise ValueError("Investigation input directory is empty")
    if any(not item.is_file() or item.is_symlink() or item.suffix.lower() not in SUFFIXES for item in inputs):
        raise ValueError("Input directory contains unsupported entries; supply a flat set of supported source files")
    if max_quarantined is not None and max_quarantined < 0:
        raise ValueError("max_quarantined must be non-negative")
    if workers not in range(5):
        raise ValueError("workers must be 0..4")
    acceleration = None
    if workers:
        from .acceleration import AccelerationContext
        acceleration = AccelerationContext(workers=workers)
    started = time.perf_counter()
    phases: dict[str, float] = {}
    def observe(phase: str, seconds: float) -> None:
        phases[phase] = seconds

    # The stage is a sibling filesystem directory; os.replace publishes one file.
    # No incomplete graph, partial rule output, or failed gate can replace out.
    with tempfile.TemporaryDirectory(prefix=".contranexis-investigate-", dir=out.parent) as work:
        stage = Path(work) / "case.rl"
        result = pipeline.build(case_dir, stage, source=source, cache_dir=cache_dir,
                                llm=llm, log=log, observe=observe, acceleration=acceleration,
                                require_structured=require_structured, settings=settings)
        coverage = result["coverage"]
        if require_structured and any(not item["source"].startswith("structured:") for item in coverage):
            raise ValueError("A document was not read by a deterministic adapter")
        if not sum(row["admitted_events"] for row in coverage):
            raise ValueError("No admitted events; investigation cannot evaluate a case")
        if max_quarantined is not None and result["quarantined"] > max_quarantined:
            raise ValueError("Quarantine exceeds requested limit")
        db = graph.connect(stage)
        try:
            t = time.perf_counter()
            with graph.transaction(db):
                findings = run_rules(db)
                write_findings(db, findings)
            phases["rule_execution_and_write"] = time.perf_counter() - t
            t = time.perf_counter()
            integrity = check(db)
            phases["integrity"] = time.perf_counter() - t
            if not integrity["ok"]:
                raise RuntimeError("Integrity gate failed; previous case left unchanged")
        finally:
            db.close()
        pipeline._publish(stage, out)
    return {
        "schema": "contranexis.investigation-result.v1",
        "output": str(out),
        "documents": coverage,
        "duplicates": result["duplicates"],
        "warning_count": result["warnings"],
        "quarantined_count": result["quarantined"],
        "admitted_event_candidates": sum(row["admitted_events"] for row in coverage),
        "finding_count": len(findings),
        "findings": findings,
        "integrity": integrity,
        "phase_seconds": phases,
        "total_seconds": time.perf_counter() - started,
        "scope": "candidate/admission counts; not independent extraction recall or fraud verdict",
    }
