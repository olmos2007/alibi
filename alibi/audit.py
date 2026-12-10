# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""What was done to a case file, kept in the case file (roadmap 1.4, sections 15 and 16; audit B8, B9).

- :AuditEntry, one per action that changes the case (build, import, quarantine, rules, explain),
  numbered 1, 2, 3, ... Each stores the SHA-256 of the entry before it and its own, computed over its
  content. An entry changed or removed afterwards breaks the chain and `alibi check` reports it.
  This makes a change detectable, not impossible: whoever can write case.rl can rewrite the whole
  chain, and removing the last entries leaves no gap (a rule run's entry is also referenced from its
  :RuleRun node, which narrows that).
- :RuleRun, one per rule run, linked from each finding it produced: when, from which code commit,
  and the SHA-256 of every rule's query and thresholds (see rules.rules_sha256).
"""
from __future__ import annotations

import functools
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import graph

ROOT = Path(__file__).resolve().parent.parent


@functools.lru_cache(maxsize=4)
def code_commit(root: Path = ROOT) -> str | None:
    """The git commit this code was loaded from, with '-dirty' if tracked files differ from it;
    None outside a git checkout (an installed copy, a zip download). Case files (*.rl) are what the
    tool writes, not code: without this exclusion, rebuilding the committed case.rl marked its own
    build '-dirty'."""
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True,
                             timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--", ".", ":(exclude)*.rl"],
                               cwd=root, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return (sha + ("-dirty" if dirty else "")) if sha else None


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _digest(prev: str, seq: int, at: str, action: str, commit: str | None, details: str) -> str:
    return hashlib.sha256(json.dumps([prev, seq, at, action, commit, details], ensure_ascii=False).encode()).hexdigest()


def append(db, action: str, details: dict) -> dict:
    """Add one entry at the end of the case's audit trail; returns it."""
    last = graph.q(db, "MATCH (a:AuditEntry) RETURN a.seq AS seq, a.sha256 AS sha ORDER BY a.seq DESC LIMIT 1")
    seq, prev = (last[0]["seq"] + 1, last[0]["sha"]) if last else (1, "")
    entry = {"seq": seq, "at": now_utc(), "action": action, "commit": code_commit(),
             "details": json.dumps(details, ensure_ascii=False, sort_keys=True, default=str), "prev": prev}
    entry["sha"] = _digest(prev, seq, entry["at"], action, entry["commit"], entry["details"])
    db.execute("CREATE (:AuditEntry {id: $id, seq: $seq, at: $at, action: $action, commit: $commit, "
               "details_json: $details, prev_sha256: $prev, sha256: $sha})", {"id": f"audit:{seq:06d}", **entry})
    return entry


def trail(db) -> list[dict]:
    """The audit trail in order; `details` parsed."""
    rows = graph.q(db, "MATCH (a:AuditEntry) RETURN a.seq AS seq, a.at AS at, a.action AS action, a.commit AS commit, "
                       "a.details_json AS details, a.prev_sha256 AS prev, a.sha256 AS sha ORDER BY a.seq")
    for r in rows:
        try:
            r["details"] = json.loads(r["details"] or "{}")
        except ValueError:
            r["details"] = {"unreadable": r["details"]}
    return rows


def verify_trail(db) -> list[str]:
    """Problems in the audit trail (empty if intact): a gap in the numbering, an entry whose content
    no longer gives its SHA-256, an entry that does not follow the one before it."""
    rows = graph.q(db, "MATCH (a:AuditEntry) RETURN a.seq AS seq, a.at AS at, a.action AS action, a.commit AS commit, "
                       "a.details_json AS details, a.prev_sha256 AS prev, a.sha256 AS sha ORDER BY a.seq")
    problems, prev, expect = [], "", 1
    for a in rows:
        if a["seq"] != expect:
            problems.append(f"entry {a['seq']} appears twice" if a["seq"] < expect else
                            f"entr{'y' if a['seq'] - expect == 1 else 'ies'} {expect}"
                            + (f"-{a['seq'] - 1}" if a["seq"] - expect > 1 else "") + " missing")
        if (a["prev"] or "") != prev:
            problems.append(f"entry {a['seq']} ({a['action']}) does not follow the entry before it")
        if _digest(a["prev"] or "", a["seq"], a["at"], a["action"], a["commit"], a["details"]) != a["sha"]:
            problems.append(f"entry {a['seq']} ({a['action']}) was changed after it was written")
        prev, expect = a["sha"], a["seq"] + 1
    return problems
