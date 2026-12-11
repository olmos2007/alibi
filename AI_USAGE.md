# AI usage disclosure

The author of CONTRANEXIS (formerly ALIBI) is Olmos Turaev ([AUTHORS.md](AUTHORS.md)). This file discloses how AI tools
were used in building it.

## Estimated contribution

The developer reports that he supplied the original concept, product design, original code examples and documentation materials, and performed independent quality and performance checks alongside AI-assisted testing. According to the developer's revised self-assessment, the architectural contribution is approximately 60% human and 40% AI-assisted, while the contribution to technical solutions is approximately 30% human and 70% AI-assisted. A provisional, illustrative estimate of the overall development contribution is 60% human contribution and 40% combined assistance from Claude (including Claude Code) and ChatGPT. This overall split is not measured or independently verified and does not quantify source-code authorship, lines of code, hours worked, or legal ownership.

## Tools

Claude (Anthropic), including Claude chat and Claude Code, and ChatGPT (OpenAI) were used as development assistants. Their specific contributions are disclosed below. They are tools, not human co-authors.

## What the tool was used for

- Source code: `alibi/`, `app.py`, `tests/`, `scripts/`.
- The synthetic demo case: `case_files/`, `demo_upload/`, `data/ground_truth*.json`,
  `config/gazetteer.json`.
- Documentation (`README.md`), screenshots and the demo video, including its synthetic narration, music
  and sound effects.
- Later work on the author's instructions: comment cleanup, README rewrite, realistic metadata in case
  files, merging rules R2/R5 and R4/R12, this disclosure, and the technical roadmap (evaluator, event
  ids, rules R1/R4/R6, PDF/DOCX input, pinned dependencies, CI).
- The reference extraction `data/ground_truth.json` was generated together with the synthetic case.
  It is not an independent human labelling, so a model scored against it is measured against the
  case's own design, not against a second annotator.

Per-component breakdown: [CONTRIBUTION_MAP.md](CONTRIBUTION_MAP.md). Reasons for the main choices:
[DEVELOPMENT_DECISIONS.md](DEVELOPMENT_DECISIONS.md).

## What the author did

Defined the idea and the requirements, made the design decisions, set the tasks and constraints for
each step, reviewed the results, decided which changes to keep, and published the repository.

## How AI output is checked

- AI-generated code counts as working only if the test suite passes (`python -m pytest -q`).
- Numbers in the README come from actual runs. The quality table states which rows are the
  reference scored against itself and which are real model runs.
- Git history is not rewritten.

## Inside the product

Separately from how the code was written, CONTRANEXIS itself uses a local LLM (Ollama) at runtime:

| Component | LLM role | Limits |
|---|---|---|
| Extraction (`alibi/extract.py`) | turns a document into entities, relations and events | each fact needs a verbatim quote; unknown kinds and roles are dropped; ungrounded facts are counted |
| Explanations (`alibi/agent.py`) | rewrites a finding's template text | the rule's template text is kept next to it; the finding itself is unchanged |
| Ask the case (`alibi/agent.py`) | answers questions using graph queries | read-only; cannot create or delete findings |
| Rules (`alibi/rules.py`) | none | findings are produced only by the Cypher rules |

Without an LLM the app runs in deterministic mode: rules and template explanations.

## Public structured ledger challenge (2026-12-09)

ChatGPT assisted with the explicit ALIBI-LEDGER/1 adapter, synthetic fixtures, tests and judge documentation. The owner remains responsible for review and the submission. These are new public Community components, not imported proprietary extensions. The adapter runs deterministic Python code at runtime; no AI extraction is involved in this mode.

## Interactive public challenge and evidence reporting (2026-12-10)

ChatGPT assisted with the public challenge UI, financial chronology, deterministic report export, cross-platform regression tests and bounded synthetic load benchmark. These changes use the public core only; the benchmark is synthetic and is not an LLM accuracy or production validation claim.

## Performance work (2026-12-10)

ChatGPT assisted with the indexed payment provenance check, exact-line quote fast path, normalization reuse, structured transaction optimization, parity tests and measurement instrumentation. No changes to rule definitions, licenses or private extensions.

## Second performance revision (2026-12-10)

ChatGPT assisted with bounded structured-write transactions, batched account and event writing, shared event properties and query, actual Relate parity tests, and profiling. Existing rules and general extraction remain unchanged. No private code imported.

## Review of the challenge (2026-12-10)

Claude reviewed the changes above, ran the app in a browser, and wrote the interface and error-message fixes, their tests and the load results in `docs/performance.md`.

## Guided workspace (2026-12-10)

ChatGPT assisted with a separate beginner-friendly, read-only workspace, shared report export, mode switching and regression tests. The Professional workflow and analytical rules are retained; no private implementation is included.

## Hybrid retrieval, WASM, acceleration and public data replay (2026-12-11)

On the owner's instructions, ChatGPT assisted with the evidence experience, balanced hybrid search, typed WASM rule replay, bounded parallel preview, exact-content cache, R4 query reuse, Stellar mainnet experiment, tests, benchmarks and updated contest materials. Runtime hybrid concept vectors use a fixed vocabulary; the browser demonstration and structured replay do not call an LLM. Reported metrics come from CI with their scope and limitations. The new public components do not import private enterprise code. Earlier authorship estimates are not re-measured by this update; ownership, attribution and license remain unchanged.

## Live case explorer, MCP server and evidence-tree interface (2026-12-11)

On the owner's instructions, Claude wrote the browser case explorer (`web-demo/index.html`, `explorer.js`: the bundled case rebuilt in Relate WebAssembly, findings, source lines, a JavaScript port of the owner's Steiner connector checked edge for edge against the native answers), the GitHub Pages workflow, the read-only MCP server (`python -m alibi mcp`), the evidence-tree views in the Guided and Professional workspaces, the clearer `ask` message without a local model, their tests, the new start of the README, and the browser-demo builder (`scripts/build_web_demo.py`) with page guards that explain a missing build or a `file://` page instead of hanging. The Steiner connector itself, the rules and the case data are unchanged. No private code imported.
