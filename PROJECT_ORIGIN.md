# Project origin

Facts only. Dates come from the git history; anything not recorded there is marked as such.

## Context

ALIBI was built for the Relate by Neo4j Hackathon (submission deadline 11 December 2026). The goal set by
the creator, Olmos Turaev: a forensic agent that runs entirely on one machine, keeps a whole case in a
single Relate file, and points an investigator to contradictions in time, place and money across
documents.

## Timeline

| Date | What happened | Record |
|---|---|---|
| before 2026-12-05 | Design and first implementation in a Claude chat conversation directed by the creator. The code, the synthetic case and the docs were generated there and delivered as one packed setup script. | chat history (not in this repo) |
| 2026-12-05 | Setup script unpacked locally, first commit, repository published on GitHub by the creator. | commit `3699175` |
| 2026-12-06 | Work continued in Claude Code on the creator's instructions: comment cleanup, README rewrite, rule merges, authorship disclosure, then the technical roadmap (evaluator, event ids, rules R1/R4/R6, PDF/DOCX, pinned dependencies, CI). | commits `6e3efeb` onwards |

## What is not in this repository

- The original chat conversation.
- Notes or sketches by the creator from before the chat, if any exist (see the table at the end of
  [AUTHORS.md](AUTHORS.md)).

Related: [AUTHORS.md](AUTHORS.md), [AI_USAGE.md](AI_USAGE.md), [CONTRIBUTION_MAP.md](CONTRIBUTION_MAP.md),
[DEVELOPMENT_DECISIONS.md](DEVELOPMENT_DECISIONS.md).
