<!-- CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment variables and file formats keep the old name for compatibility. -->

# Project origin

CONTRANEXIS was previously called ALIBI. The repository, Python package and CLI still use `alibi` for compatibility.

Facts only. Dates come from the git history; anything not recorded there is marked as such.

## Context

ALIBI was built for the Relate by Neo4j Hackathon (submission deadline 11 December 2026). The goal set by
the author, Olmos Turaev: a forensic agent that runs entirely on one machine, keeps a whole case in a
single Relate file, and points an investigator to contradictions in time, place and money across
documents.

## Timeline

| Date | What happened | Record |
|---|---|---|
| before 2026-12-05 | Design by the author; first implementation with an AI assistant (chat), delivered as one packed setup script. | chat history (not in this repo) |
| 2026-12-05 | Setup script unpacked locally, first commit, repository published on GitHub by the author. | commit `3699175` |
| 2026-12-06 | Work continued with an AI coding tool (Claude Code) on the author's instructions: comment cleanup, README rewrite, rule merges, authorship disclosure, then the technical roadmap (evaluator, event ids, rules R1/R4/R6, PDF/DOCX, pinned dependencies, CI). | commits `6e3efeb` onwards |

## What is not in this repository

- The original chat conversation.
- Notes or sketches by the author from before the chat, if any exist (see the table at the end of
  [AUTHORS.md](AUTHORS.md)).

Related: [AUTHORS.md](AUTHORS.md), [AI_USAGE.md](AI_USAGE.md), [CONTRIBUTION_MAP.md](CONTRIBUTION_MAP.md),
[DEVELOPMENT_DECISIONS.md](DEVELOPMENT_DECISIONS.md).
