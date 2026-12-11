# Contribution map — CONTRANEXIS

CONTRANEXIS is the public-facing name of the project formerly known as ALIBI. Existing technical identifiers are retained for compatibility.

Project founder and developer: Olmos Turaev. "Author's decisions" lists the requirements and choices that shaped
each part; "Made with" names the tools; "Checked by" says how the result is verified. How the AI
coding tools (Claude, Claude Code and ChatGPT) were used: [AI_USAGE.md](AI_USAGE.md).

The developer reports that he supplied the original concept, product design, original code examples and documentation materials, and performed independent quality and performance checks alongside AI-assisted testing. According to the developer's revised self-assessment, the architectural contribution is approximately 60% human and 40% AI-assisted, while the contribution to technical solutions is approximately 30% human and 70% AI-assisted. A provisional, illustrative estimate of the overall development contribution is 60% human contribution and 40% combined assistance from Claude (including Claude Code) and ChatGPT. This overall split is not measured or independently verified and does not quantify source-code authorship, lines of code, hours worked, or legal ownership.
The component table describes the tools and decisions, not a per-component percentage allocation.

| Area | Files | Author's decisions | Made with | Checked by |
|---|---|---|---|---|
| Idea, scope, constraints | - | local only, one case = one Relate file, rules decide and the LLM only reads | - | - |
| Graph model and loading | `alibi/schema.py`, `alibi/graph.py`, `alibi/pipeline.py` | single local file, live upload, unsupported facts held back for review | Python, Relate, AI coding tool | `tests/test_engine.py`, `tests/test_event_ids.py`, `tests/test_quarantine.py` |
| Extraction and quote grounding | `alibi/extract.py`, `alibi/llm.py`, `alibi/documents.py` | local LLM only, PDF/DOCX, every fact checked against its document | Python, Ollama, AI coding tool | `tests/test_engine.py`, `tests/test_documents.py`, `tests/test_prompt_injection.py` |
| Rules R1-R10 | `alibi/rules.py`, `alibi/expected.py` | rule merges, review of R1/R4/R6, findings are signals not verdicts | Cypher, AI coding tool | `tests/test_engine.py`, `tests/test_rules_negative.py` |
| Evaluator and benchmark | `alibi/evaluate.py`, `scripts/`, `.github/workflows/benchmark.yml` | real model runs only, numbers never edited by hand | Python, GitHub Actions, AI coding tool | `tests/test_evaluate.py` |
| Agent and UI | `alibi/agent.py`, `alibi/cli.py`, `app.py` | minimal UI, plain-language labels, works without an LLM | Streamlit, pyvis, plotly, AI coding tool | `tests/test_engine.py` (mock LLM), manual run |
| One-command launch and click speed | `start.sh`, `start.ps1`, `.gitattributes`, `app.py` | a judge starts the app with one command; packages are installed only when the requirements change; no click waits for a missing AI model | bash, PowerShell, GitHub Actions, AI coding tool | `tests/test_launchers.py`, `tests/test_app_speed.py`, launcher job in `.github/workflows/submission-check.yml`, timing in a browser |
| Automatic source routing | `alibi/pipeline.py`, `docs/auto-extraction.md` | ledger files never go to a model; a malformed ledger stops the build; origin recorded per document | Python, Relate | `tests/test_auto_routing.py` |
| Forensic review tools | `alibi/case_diff.py`, `alibi/legal_review.py`, `alibi/legal_templates.py`, `alibi/review_ui.py`, `docs/forensic-review.md` | every scenario in temporary cases; contract facts tied to a source line; leads and gaps, not legal conclusions | Python, Relate, Streamlit | `tests/test_forensic_review.py`, `tests/test_document_versions.py` |
| Evidence tree | `alibi/evidence_tree.py`, `scripts/benchmark_evidence_tree.py` | only admitted, grounded relationships; every quote re-checked; an error rather than a partial tree | Python, Relate | `tests/test_evidence_tree.py`, benchmark script |
| Synthetic demo case | `case_files/`, `demo_upload/`, `data/`, `config/` | about 30 documents with planted contradictions and decoys | AI coding tool | `tests/test_engine.py` (all planted contradictions found, decoys not flagged) |
| Documentation | `README.md`, `*.md` | content and claims reviewed by the author | AI coding tool | review by the author |
| Demo video and screenshots | `docs/` | opens with a greeting, shows both workspaces, no repeated pictures, honest labels | headless Chrome, Piper TTS (synthetic voice), numpy (music and sound effects), ffmpeg, AI coding tool | review by the author |
| Publication | GitHub repository | - | GitHub | - |
