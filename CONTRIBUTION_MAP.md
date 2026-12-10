# Contribution map

Author of every part: Olmos Turaev. "Author's decisions" lists the requirements and choices that shaped
each part; "Made with" names the tools; "Checked by" says how the result is verified. How the AI
coding tool was used: [AI_USAGE.md](AI_USAGE.md).

| Area | Files | Author's decisions | Made with | Checked by |
|---|---|---|---|---|
| Idea, scope, constraints | - | local only, one case = one Relate file, rules decide and the LLM only reads | - | - |
| Graph model and loading | `alibi/schema.py`, `alibi/graph.py`, `alibi/pipeline.py` | single local file, live upload, unsupported facts held back for review | Python, Relate, AI coding tool | `tests/test_engine.py`, `tests/test_event_ids.py`, `tests/test_quarantine.py` |
| Extraction and quote grounding | `alibi/extract.py`, `alibi/llm.py`, `alibi/documents.py` | local LLM only, PDF/DOCX, every fact checked against its document | Python, Ollama, AI coding tool | `tests/test_engine.py`, `tests/test_documents.py`, `tests/test_prompt_injection.py` |
| Rules R1-R10 | `alibi/rules.py`, `alibi/expected.py` | rule merges, review of R1/R4/R6, findings are signals not verdicts | Cypher, AI coding tool | `tests/test_engine.py`, `tests/test_rules_negative.py` |
| Evaluator and benchmark | `alibi/evaluate.py`, `scripts/`, `.github/workflows/benchmark.yml` | real model runs only, numbers never edited by hand | Python, GitHub Actions, AI coding tool | `tests/test_evaluate.py` |
| Agent and UI | `alibi/agent.py`, `alibi/cli.py`, `app.py` | minimal UI, plain-language labels, works without an LLM | Streamlit, pyvis, plotly, AI coding tool | `tests/test_engine.py` (mock LLM), manual run |
| Synthetic demo case | `case_files/`, `demo_upload/`, `data/`, `config/` | about 30 documents with planted contradictions and decoys | AI coding tool | `tests/test_engine.py` (all planted contradictions found, decoys not flagged) |
| Documentation | `README.md`, `*.md` | content and claims reviewed by the author | AI coding tool | review by the author |
| Demo video and screenshots | `docs/` | opens with a greeting, shows both workspaces, no repeated pictures, honest labels | headless Chrome, Piper TTS (synthetic voice), numpy (music and sound effects), ffmpeg, AI coding tool | review by the author |
| Publication | GitHub repository | - | GitHub | - |
