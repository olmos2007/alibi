# Contribution map

Who did what, per part of the repository. "Specified" means the requirement or decision came from the
creator; "Generated" means the content was produced by Claude; "Checked by" says how the result is
verified.

| Area | Files | Specified | Generated | Checked by |
|---|---|---|---|---|
| Idea, scope, constraints | - | Olmos Turaev | - | - |
| Graph model and loading | `alibi/schema.py`, `alibi/graph.py`, `alibi/pipeline.py` | Olmos Turaev (single local file, live upload) | Claude | `tests/test_engine.py`, `tests/test_event_ids.py` |
| Extraction and quote grounding | `alibi/extract.py`, `alibi/llm.py`, `alibi/documents.py` | Olmos Turaev (local LLM only, PDF/DOCX) | Claude | `tests/test_engine.py`, `tests/test_documents.py` |
| Rules R1-R10 | `alibi/rules.py`, `alibi/expected.py` | Olmos Turaev (rule merges, roadmap for R1/R4/R6) | Claude | `tests/test_engine.py`, `tests/test_rules_negative.py` |
| Evaluator | `alibi/evaluate.py`, `scripts/benchmark_ollama.ps1` | Olmos Turaev (roadmap) | Claude | `tests/test_evaluate.py` |
| Agent and UI | `alibi/agent.py`, `alibi/cli.py`, `app.py` | Olmos Turaev | Claude | `tests/test_engine.py` (mock LLM), manual run |
| Synthetic demo case | `case_files/`, `demo_upload/`, `data/`, `config/` | Olmos Turaev (about 30 documents, planted contradictions) | Claude | `tests/test_engine.py` (all planted contradictions found, decoys not flagged) |
| Documentation | `README.md`, `*.md` | Olmos Turaev | Claude | review by the creator |
| Demo video and screenshots | `docs/` | Olmos Turaev | Claude (synthetic narration) | review by the creator |
| Publication | GitHub repository | Olmos Turaev | - | - |

## Code written by hand

None is recorded in the git history up to the commit that added this file. If the creator adds their
own code, list the files and commits here.
