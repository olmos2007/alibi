# AI usage disclosure

## Tool

Claude (Anthropic), used through Claude chat and Claude Code.

## What it produced

- Source code: `alibi/`, `app.py`, `tests/`, `scripts/`.
- The synthetic demo case: `case_files/`, `demo_upload/`, `data/ground_truth*.json`,
  `config/gazetteer.json`.
- Documentation (`README.md`), screenshots and the demo video, including its synthetic narration.
- Later refactoring on the creator's instructions: comment cleanup, README rewrite, realistic metadata
  in case files, merging rules R2/R5 and R4/R12, this disclosure.

## What the creator did

Defined the idea and the requirements, set the tasks and constraints for each step, reviewed the
results, decided which changes to keep, and published the repository. See [AUTHORS.md](AUTHORS.md).

## How AI output is checked

- AI-generated code counts as working only if the test suite passes (`python -m pytest -q`).
- Numbers in the README come from actual runs. The quality table states which rows are the
  hand-labelled reference and which are real model runs.
- Git history is not rewritten.

## Inside the product

Separately from how the code was written, ALIBI itself uses a local LLM (Ollama) at runtime to extract
facts from documents and to explain findings. Findings are produced only by the Cypher rules.
