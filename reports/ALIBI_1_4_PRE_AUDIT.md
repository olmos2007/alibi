<!-- CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment variables and file formats keep the old name for compatibility. -->

# ALIBI 1.4 pre-audit (phase 0, no product code changed)

Checked against `ALIBI_MASTER_ROADMAP_1_4_RU.md` on commit
`b1c0d95c6e87e1805c5c41f9c09b890b6332f0ca` (main, clean working tree, equal to `origin/main`).

- Tests: `python -m pytest -q` -> **164 passed** in 36 s (Windows 11, Python 3.14.0, relate-db 1.5.0).
  CI on this commit: run 47683205743, 4/4 jobs passed (Ubuntu and Windows, Python 3.12 and 3.14).
- Run manifest: `reports/audit/run_manifest_phase0_b1c0d95.json` (moved from `reports/run_manifest.json`
  in stage 7, where the manifest of the latest run now is; commit, OS, versions, prompt hash, case-file and
  reference hashes, test command and result). Ollama is not installed on this machine: no model was
  run in this phase.
- Probes: `python scripts/audit_probes_1_4.py` -> `reports/audit/probes_1_4_b1c0d95.json`. Each probe
  takes a genuine reference payment from the demo case, changes one value and reports whether the
  validator still admits it.
- Status words: **EXISTS** (problem confirmed in HEAD), **FIXED** (handled in HEAD, with the test or
  code named), **PARTIAL**, **NOT VERIFIED**, **NOT APPLICABLE**, **NOT DONE** (a feature the
  roadmap asks for that does not exist yet).

## Confirmed problems

| # | Sev | Where | Problem | Reproduced by |
|---|---|---|---|---|
| B1 | P0 | `extract.check_fields` (`extract.py:363-367`) | The exact-time check looks only for the clock time (`HH:MM`) near the quote. The date is not checked: the 02.03.2026 11:40 payment moved to 09.03.2026 11:40 stays admissible. | probe `wrong_date_same_time` |
| B2 | P0 | same | The UTC offset is not checked: the same payment written as `11:40+00:00` instead of `+05:00` stays admissible, which moves the instant by 5 h. R1 and R2 compute on instants. | probe `invented_offset_utc` |
| B3 | P0 | same | The currency is not checked against the document: the USD payment relabelled EUR stays admissible. R4 compares currencies hop by hop, so a wrong currency can break or create a money path. | probe `wrong_currency` |
| B4 | P1 | `extract.SYSTEM_PROMPT` (`extract.py:49-50`) | The alias example in the extraction prompt is the case's main subject ("R. Aliev", "r.aliev", "ALIEV R.", "Aliev Rustam Bakhtiyorovich"). That is test-case content in the prompt, and exactly the merge the benchmark scores. The prompt text is unchanged since the benchmark commit `e50ab1f` (prompt sha256 `297fefeb...`). | prompt text vs reference entities |
| B5 | P1 | `graph.init_schema` (`graph.py:69-74`) | `except Exception: pass` around every DDL statement: any schema error, not only "already exists", is swallowed. | code reading |
| B6 | P1 | `extract.normalise` (`extract.py:579-582`) | An unknown event kind becomes `OTHER` and can be admissible. No rule reads `OTHER`, so findings are not affected today, but the roadmap (4.3) asks that an unknown type is not admitted by default. | probe `unknown_kind` |
| B7 | P2 | `documents.SUFFIXES`, `app.py:128`, `README.md:39` | Format lists differ: the reader takes .txt .md .log .csv .eml .pdf .docx; the upload widget accepts only .txt .log .csv .pdf .docx; README omits .md. | code reading |
| B8 | P1 | `rules.write_findings` (`rules.py:606-631`) | No `RuleRun`: a finding does not record when it was computed, with which thresholds, rule version or code commit. | code reading |
| B9 | P1 | whole pipeline | No audit trail of import, extraction, quarantine, rule runs (only the last ingest in `CaseMeta` and console logs). | code reading |
| B10 | P1 | `tests/` | Per-rule unit tests (positive, negative, boundary) exist for R1, R4, R6 (`test_rules_negative.py`). R2, R3, R5, R7, R8, R9 and R10 are tested only through the demo case (all 16 planted found, decoys not flagged, `test_engine.py`). | test inventory |
| B11 | P1 | `documents._pdf_text` (`documents.py:62-65`) | PDF pages are joined: a fact's locator is a line number only, the page is lost. | code reading |
| B12 | P2 | `documents._docx_text`, upload, `ingest_new` | No size limit on files, and a .docx is unzipped without a limit on the unpacked size. | code reading |
| B13 | P1 | `rules.CORROBORATE` (`rules.py:635-660`) | R10 links findings on shared evidence, shared entity plus shared document or day; a shared document raises the score. That is relatedness, not independent confirmation, but the edge is called `CORROBORATES` and counted as "corroborations". | code reading |
| B14 | P1 | `evaluate._same` (`evaluate.py:56-57`) | Devices match as a subset (`set(ref) <= set(pred)`): an extra device in the prediction still matches, in the strict score too. | code reading |
| B15 | P1 | `evaluate.py` | Field-level scores are accuracy on paired events, not precision/recall/F1 per field; no admissibility precision/recall, schema validity rate, abstention rate or false positives per 100 documents; the mutation tests run in pytest but write no `evaluator_self_tests.json`. | code reading |
| B16 | P1 | `agent.py`, `graph.read_query` | Ask the case has no query log, no hop limit and no template allowlist or planner: free model-written Cypher behind the guards of A9. | code reading |
| B17 | P1 | `extract.event_id` | Payment ids do not use a bank reference where the document has one (SWIFT `:20:`); booking and value dates are not separated. Two identical lines in one document get a `:2` suffix (order does not matter only because the lines are identical). | probe `two_identical_lines_same_doc` |
| B18 | P2 | app, CLI | No export of a case report (findings, sources, document hashes, run manifest). | code reading |

## Roadmap, section by section

| Section | Item | Status | Where / note |
|---|---|---|---|
| 2 | tests, CI, benchmark numbers | FIXED | 164 passed here; CI run 47683205743; benchmark rows from `data/benchmarks/eval_*_rescored.json` (qwen2.5:7b strict 18/99, llama3.1:8b 11/99, 1/16 findings each) |
| 2 | broad `except Exception: pass` | EXISTS | B5. Other broad excepts only turn a failure into a visible message (`app.py:549,567,587`) or a "server not answering" result (`llm.py:80`) |
| 3 | README commands exist in the CLI | FIXED | `build detect explain brief stats path ask eval add` |
| 3 | pinned dependencies | FIXED | `requirements.txt`, `requirements-lock.txt` |
| 3 | LLM failure, invalid JSON, timeout give no false success | FIXED | `llm.chat_json` raises after 3 attempts; `ingest_new` raises when no extraction is usable (`pipeline.py:215-229`) |
| 3 | live mode never uses the reference | FIXED | `build --source llm` has no reference path; `ingest_new` uses it only with no model running, labelled "NOT a live AI run" |
| 3 | new independent document through a real model | NOT VERIFIED | no Ollama here; doc 31 is in the reference, so it is not independent |
| 3 | re-import idempotent, changed document replaces its facts | FIXED | `test_ingesting_the_same_document_twice_adds_nothing`, A1/A2 tests |
| 3 | rules re-run without duplicate findings | FIXED | `write_findings` deletes and recreates; `test_findings_persist_in_case_file` |
| 3 | `e2e_run.log`, `reproduction_commands.md` | NOT DONE | |
| 4 | `admissible` always boolean, string "false" refused | FIXED | `validate_normalised` (`extract.py:474-483`), `test_quarantine.py` |
| 4 | unknown type not admitted | EXISTS | B6 |
| 4 | source locator | PARTIAL | document id + line; no page (B11), table row/column not stored |
| 4 | per-field evidence status | PARTIAL | `unverified` list of failed fields; no status per field |
| 4 | schema error writes no partial graph | PARTIAL | validation runs before any write; the writes themselves are not one transaction (NOT VERIFIED what a failure mid-write leaves) |
| 5 | amount on the quoted line | FIXED | `check_fields`, `test_payment_with_forged_amount_is_held_back` |
| 5 | clock time near the quote | FIXED | `check_fields` |
| 5 | date, UTC offset, currency | EXISTS | B1, B2, B3 |
| 5 | accounts | PARTIAL | last 4 digits anywhere in the document; plus statement/SWIFT layout checks (A5) |
| 5 | roles | PARTIAL | checked where the layout says them (statement columns, SWIFT :50/:59, approved/requested/posted-by columns); elsewhere not |
| 5 | quote from another document | FIXED | quotes are searched only in their own document |
| 5 | `EvidenceSpan` per field | NOT DONE | larger schema change |
| 6 | review states (proposed, ambiguous, reviewed) | NOT DONE | boolean `admissible` + `:Quarantine` node with reasons |
| 6 | invariants 1, 2, 3, 4, 7, 8 | FIXED | rules guard (`quarantine_unsupported`), relations grounded on their own, derived PAID/ON_SITE removed with their parent, `EVIDENCE` edges, quarantine never written as an event, `forget_document` |
| 6 | invariant 5 (one source cited twice) | PARTIAL | copies refused (A1); R10 see B13 |
| 6 | invariant 6 (manual acceptance with audit trail) | NOT DONE | there is no manual acceptance |
| 6 | adversarial cases: injection, fake quote, changed amount, copy, same-name people, admissible event with unsupported relation | FIXED | `test_prompt_injection.py`, `test_quarantine.py`, `test_registry.py`, A1 tests |
| 6 | sender/receiver swapped | PARTIAL | held back on statement and SWIFT layouts (`test_money_checks.py`) |
| 6 | invented time zone | EXISTS | B2 |
| 6 | `quarantine_adversarial_report.json` | NOT DONE | |
| 7 | raw model output stored | FIXED | `data/extracted/<model>/` |
| 7 | model digest, Ollama version, commit, hardware | FIXED | `data/benchmarks/run_*.txt` (qwen `845dbda0ea48`, llama `46e0c10c039e`) |
| 7 | prompt version | PARTIAL | new runs store the prompt hash (A8); the stored CI runs predate that field, but the prompt text is identical to HEAD (checked: `297fefeb...`) |
| 7 | error analysis file | NOT DONE | field accuracy exists in the JSON; no `error_analysis.csv` |
| 7 | document-type schemas, sectioned extraction, 14B model | NOT DONE | |
| 8 | exact and partial match, F1, ambiguous count | FIXED | `evaluate._match`, `test_strict_match_needs_exactly_the_reference_participants_and_roles` |
| 8 | extra participant fails strict | FIXED | mutation test "participant added" |
| 8 | extra device or file | EXISTS | B14 |
| 8 | field reference absent = not evaluated | FIXED | `_same`, `test_optional_field_absent_in_reference_is_ignored` |
| 8 | mutation tests | FIXED | 10 mutations in `test_evaluate.py:160-176` (amount, currency, date, roles, extra/missing participant, account, time zone) |
| 8 | extra metrics (B15), self-test report | NOT DONE | |
| 8 | label leakage | PARTIAL | no reference data reach the model in live mode (registry seeded from the gazetteer and earlier extractions only); the prompt example names the main subject (B4); one synthetic case, no splits, AI-assisted (disclosed in README and `AI_USAGE.md`) |
| 9 | currency always in the id, day in the case time zone, timed merge window | FIXED | A4, `tests/test_event_ids.py` |
| 9 | no FX conversion | FIXED | R4 follows one currency per path |
| 9 | debit/credit direction | PARTIAL | statements and SWIFT (A5) |
| 9 | bank reference, booking vs value date | EXISTS | B17 |
| 9 | ambiguous merges kept apart with a review note | FIXED | A4 |
| 10 | Cyrillic, Uzbek Cyrillic letters (ў қ ғ ҳ), Uzbek Latin x/q, apostrophe variants (ʻ ʼ ‘ ’ ') | FIXED | `extract.norm_name` |
| 10 | original string kept | FIXED | entity `name` and `aliases` are stored as written |
| 10 | ambiguity shown, not forced | PARTIAL | ambiguous names kept separate with a warning (`test_ambiguity_is_reported_and_entity_kept_separate`); not stored in the graph |
| 10 | multilingual test set (code points, Uzbek Cyrillic vs Latin, name order, companies) | PARTIAL | 6 tests in `test_registry.py`; not every case of 10.4 |
| 11 | IBM AMLSim / AML-Data | NOT DONE | needs a download and a licence check (owner's permission) |
| 12 | thresholds explicit per rule | FIXED | `params` of each rule (`rules.py:112,178,244,331,411,448,521`) |
| 12 | wording as signals | FIXED | `test_r1_wording_is_a_signal_not_a_verdict`, `test_r4_wording_is_a_signal` |
| 12 | alternative innocent explanations | PARTIAL | in R4 kickback text and in the explainer prompt (`agent.py:64`); not in every rule's template |
| 12 | per-rule tests | PARTIAL | B10 |
| 12 | R10 independence | EXISTS | B13 |
| 13 | corrupted .docx/.pdf give a clear error | FIXED | `documents.py:28,63` |
| 13 | format lists in sync | EXISTS | B7 |
| 13 | PDF page, size limits | EXISTS | B11, B12 |
| 13 | OCR | NOT DONE | the roadmap places it after parsing is stable |
| 14 | write refusal, read-only connection, time budget, row cap, held-back label | FIXED | A9, `test_prompt_injection.py` |
| 14 | query log, hop limit, planner | NOT DONE | B16 |
| 15 | idempotent writes | FIXED | `MERGE` throughout; re-ingest tests |
| 15 | `RuleRun` | NOT DONE | B8 |
| 15 | integrity checks as a command | NOT DONE | |
| 16 | file SHA-256 and text SHA-256 separate; reader, model, prompt hash, time | FIXED | 55b890f, `test_documents_record_their_provenance` |
| 16 | code version on a document | PARTIAL | not stored |
| 16 | host parsed, remote opt-in | FIXED | `llm.is_local`, `ALIBI_ALLOW_REMOTE_LLM`, `test_llm_endpoint.py` |
| 16 | API key in logs | FIXED | sent only in the request header; never printed (`llm.py:77,111`) |
| 16 | audit trail | NOT DONE | B9 |
| 18 | finding shows evidence quotes with document and line; quarantine visible with reasons | FIXED | app Findings and Source documents tabs |
| 18 | export | NOT DONE | B18 |
| 19 | AUTHORS, AI_USAGE, CONTRIBUTION_MAP, PROJECT_ORIGIN, DEVELOPMENT_DECISIONS | FIXED | present |
| 19 | `run_manifest.json` | FIXED | added in this phase |

## Status after fixes

The tables above are the phase-0 snapshot of `b1c0d95` and are kept as they were. This table is
updated after each stage. Each fix comes with tests; after each one the demo case was rebuilt from
the reference and compared with phase 0: the same 104 events and ids, the same 16 findings, the same
warnings, 0 held back.

| # | Status | Commit | Tests / evidence |
|---|---|---|---|
| B1 date | FIXED | 9eebccf | `tests/test_field_grounding.py`; probe `wrong_date_same_time` now held back |
| B2 UTC offset | FIXED | 9eebccf | `tests/test_field_grounding.py`, `test_engine.py` UTC trap (both sides); probe `invented_offset_utc` held back |
| B3 currency | FIXED | 9eebccf | `tests/test_field_grounding.py`; probe `wrong_currency` held back |
| B5 schema errors | FIXED | 0e79ecd | `tests/test_pipeline_contract.py` (schema twice is a no-op, a refused statement raises) |
| B6 unknown kind | FIXED | 0e79ecd | `tests/test_pipeline_contract.py` (unknown or missing kind held back, OTHER admitted) |
| B14 extra device | FIXED | 7b6e9ce | `test_extra_device_passes_the_partial_score_and_fails_the_strict_one`; self-test case "extra device" |
| B15 metrics, self-test | FIXED | 7b6e9ce | per-field P/R/F1, admission, schema validity, abstention, quote support, false positives per 100 documents (`tests/test_evaluate.py`); `python -m alibi selftest` -> `reports/evaluator_self_tests.json` (evaluator 17/17, validator 16/16; `tests/test_selftest.py`) |
| N1 time read inside a longer number | FIXED | 7b6e9ce | found while writing the B15 tests: 15:30 was "stated" by the 3:30 in 09:13:30, 12:03 by the date 12.03.2026. `test_a_time_is_stated_only_as_a_time_of_its_own` |
| N2 repeated quote grounded on its first line | FIXED | 7b6e9ce | a log row quoted without its time went to the first identical row. `test_a_quote_found_on_several_lines_is_grounded_on_the_line_with_the_event_time` |
| B8 rule run | FIXED | stage 4 (see `git log`) | `:RuleRun` (time, code commit, SHA-256 of all rules and of each rule, thresholds, counts); every finding `-[:FROM_RUN]->` its run and stores its rule's SHA-256. `tests/test_integrity.py` |
| B9 audit trail | FIXED | stage 4 | `:AuditEntry` per build, import, quarantine, rules and explain, hash-chained (`alibi/audit.py`). Tampering tests: changed entry, removed entry, removed last rules entry, no trail. Detectable, not impossible: whoever can write `case.rl` can rewrite the whole chain |
| 15 integrity checks as a command | FIXED | stage 4 | `python -m alibi check [--case] [--json]`: document hashes, event sources, derived events, admissibility, quotes on their recorded lines, isolated review zone, PAID edges, finding evidence, rule run, audit trail; exit code 1 on any violation |
| N3 guard reason | FIXED | stage 4 | the rules guard said "time not stated near the quote" for every unverified field; it now names the field (date, time, UTC offset). `test_the_guard_says_which_field_failed` |
| B10 per-rule tests | FIXED | stage 5 | `tests/test_rules_unit.py` (49): positive, negative and boundary cases for R2 (badge log, departure time, flight, hotel stay), R3, R5, R7, R8, R9, R10; R1, R4, R6 were already in `test_rules_negative.py` |
| B13 R10 independence | FIXED | stage 5 | a link is `independent` only if the two findings share no evidence and rest on different documents (by content hash, so a renamed copy is the same source); a shared document no longer raises the score; `f.corroborations` counts independent links, `f.related_findings` all. Demo: 25 links, 5 independent (R6-R7 both read doc 14: related, not independent). The app and the case brief say which links are independent. The edge keeps its name `CORROBORATES` for compatibility; its `independent` flag decides |
| B4 case content in the prompt | FIXED | stage 6 | the extraction prompt's examples are neutral (no name, id, place, flight, contract or date of the case); the case's time zone comes from `schema.DEFAULT_TZ`, place time zones from `config/gazetteer.json` through the gazetteer view. New prompt sha256 `2db7c2f4...`; the stored benchmark rows used `297fefeb...` and the README says so. `tests/test_prompt_neutral.py` (also shows the check would have caught the old examples). The model re-run with this prompt: row "B4 benchmark re-run" |
| B7 formats out of sync | FIXED | stage 6 | the app's upload widget takes its list from `documents.SUFFIXES` (it lacked `.md` and `.eml`); the README lists `.md`. `test_one_list_of_formats_in_code_app_and_readme` |
| N4 rebuilt case file marked the code dirty | FIXED | ef4f586 | found when rebuilding the shipped `case.rl`: it is tracked, so its own build recorded `<commit>-dirty`. Case files (`*.rl`) no longer count as changed code; any other tracked change still does. `test_a_rebuilt_case_file_does_not_mark_the_code_dirty` (fails on the old check) |
| B15 checks in the README | FIXED | 8c40b25 | quote support, schema validity, admitted and held-back facts, documents left empty and false findings per 100 documents are written into a second README table by `alibi eval --write-readme`, not by hand. `test_readme_table_of_checks_comes_from_the_scorer` |
| Stage 7 rebuild and re-score | DONE | stage 7 | `case.rl` rebuilt from the reference on the clean tree at ef4f586 (audit trail and rule run record that commit): same 104 event ids, same 16 finding ids, same 25 R10 links (5 independent) as the case shipped before; `python -m alibi check`: all 10 checks pass; preset answers unchanged. Stored model runs re-scored with the current scorer: the event and contradiction scores are the same as before (qwen 26/99 partial, 18/99 strict, 1/16; llama 18/99, 11/99, 1/16); the new checks: qwen 17 of 52 admitted facts match the reference exactly and 56 of 91 others were held back, llama 11 of 60 and 71 of 120 (`data/benchmarks/eval_*_rescored.json`). The rows still come from the old prompt (`297fefeb...`) |
| Probes after the fixes | DONE | stage 7 | `reports/audit/probes_1_4_after_fixes.json`: wrong date, invented UTC offset, wrong currency and unknown kind are all held back with a reason; two identical lines in one document still get ids `...` and `...:2` (B17, not done). The earlier probes (`scripts/audit_probes.py`) give the same results as after the 1.2 fixes (`reports/audit/probes_after_1_4.json`); probe P4's made-up statement now states its currency, because since B3 a payment in a currency the document does not give is held back before its id matters |
| N5 malformed model output stopped the build | FIXED | see `git log` | found in the neutral-prompt benchmark (GitHub Actions run 47740913079): llama3.1:8b wrote an event participant as a plain string, `normalise` raised `AttributeError` and `alibi build` stopped after the first of 30 documents, while the job reported success. A fuzzer found 15 more crash sites of that kind in `normalise` and four in the graph writer and the rules (a relation without ends; year 9999, offset +23:59 or a precision of 10**13 minutes overflow date arithmetic; an approval limit written `50_000`). Every field now has the type the output schema gives it or is dropped with a warning the evaluator counts as a schema problem; times outside 1900-2100 or with an offset outside -12:00..+14:00 are not times; a relation needs both ends. `tests/test_malformed_output.py` (8 of its 10 tests fail on the old code; a seeded fuzz of 300 malformed extractions). Re-scoring the stored runs: only qwen's schema count changes (26/30 to 24/30: two property values were objects, which the graph had already dropped silently) |
| N6 benchmark workflow reused stored output and hid failures | FIXED | 263a560, 607ff6a | found before the re-run: the workflow cached model output in `data/extracted/<model>/`, the folders that hold the old-prompt runs in the repository, and `build --source llm` reads a cached entry back instead of asking the model (all 60 entries had no text hash and counted as usable), so a re-run would have re-scored the old output in minutes. The folder, the artifact and the run files are now named `<model>_p<first 8 hex digits of the prompt sha256>`, the folder is cleared before extraction, and `run_*.txt` records `prompt_sha256`. Run 47740913079 then showed the second problem: a job whose build crashed in all three attempts and whose scorer crashed was green, because the exit code came from `tee`. Such a job now fails; what it produced is still uploaded, with the scorer's error output. Checked with stub commands for all four cases; not covered by `pytest` |
| B4 benchmark re-run | DONE | runs 47740913079, 47777758613 | prompt `2db7c2f4...` on 263a560, Ollama 0.40.21, the same model builds as the old run (qwen `845dbda0ea48`, llama `46e0c10c039e`), 4-core CPU. qwen2.5:7b, all 30 documents in 7362 s: events 38/99 partial (old prompt: 26/99), 19/99 strict (18/99), 22 ungrounded quotes (9), contradictions 0/16 (1/16) with 1 false finding (1); quotes found 0.818 (0.917), schema 25/30 (24/30), 18 of 65 admitted facts match the reference exactly (17 of 52), 55 of 102 others held back (56 of 91). The score the CI step computed on 263a560 and the re-score on d134e17 are identical (`data/benchmarks/eval_qwen2.5_7b_p2db7c2f4*.json`). llama3.1:8b crashed there at document 2 (N5); that run is kept (`*_run47740913079_failed*`). Re-run 47777758613 on a4025e5 (after N5, N7, N8; same prompt and model build), all 30 documents in 14200 s, one build attempt: events 10/99 partial (old prompt: 18/99), 4/99 strict (11/99), 39 ungrounded quotes (36), contradictions 0/16 (1/16), no false finding (none); quotes found 0.672 (0.725), schema 26/30 (28/30), 4 of 55 admitted facts match the reference exactly (11 of 60), 64 of 115 others held back (71 of 120). The CI score on a4025e5 and the local re-score are equal (`data/benchmarks/eval_llama3.1_8b_p2db7c2f4*.json`). With the neutral prompt llama's event scores fall and qwen's do not; neither model finds a planted contradiction. One run per model and prompt, so no estimate of run-to-run variation |
| N8 R6 stopped on a family tie without a kind | FIXED | see `git log` | found by the same fuzzer run on builds that combine several documents: R6 raised `IndexError` when `RELATED_TO` has no kind, `AttributeError` when the kind is a number or a list. Every stored model run writes ties without a kind (12 of 12 in the neutral-prompt qwen run; the output schema does not ask for one), so a run that also links approver, payee and owner would have stopped `alibi eval` and the app's upload. R6 now names the tie only from a non-empty text, otherwise says the two are related and the kind is not stated. `test_a_family_tie_whose_kind_is_not_stated_still_gives_the_conflict_of_interest_finding` (4 cases, all fail on the old code). The demo finding and all stored scores are unchanged; asking for the kind in the prompt waits for the next prompt version |
| N7 a model's prop names reached the query text | FIXED | see `git log` | found while fixing N8: the graph writer put each prop name into the Cypher text between backticks, so a name containing a backtick ran the rest as Cypher (in a test, a prop name set a person's approval limit to 999,999,999, which silences R7). Props were also written after ALIBI's own fields: `props.quote` replaced the quote checked against the document (the stored llama3.1:8b run writes `props.quote` on three relations), `props.doc` forged the source document and `props.name` renamed a person. Props now go in as one map parameter; names ALIBI sets (`schema.PIPELINE_PROPS`) and names that are not plain are dropped with a warning (not a schema problem); the writer refuses a relation type outside the schema. `tests/test_model_props.py` (5 tests, all fail on the old code). The demo case and all stored scores are unchanged |

Tests: 269 passed (`python -m pytest -q`, Windows 11, Python 3.14.0) on 7b6e9ce.
After stage 4: 288 passed (same machine).
After stage 5: 338 passed.
After stage 6: 343 passed.
After stage 7: 345 passed (`reports/pytest.txt`, `reports/run_manifest.json`).
After N5: 355 passed.
After N8: 359 passed.
After N7: 364 passed.

Known limits of these fixes: a date that is neither on the quoted line, within 3 lines of it, on a
dated line above it, in the first 12 lines nor in the document id is not found, and the fact is held
back for review. An offset counts only within 3 lines of the quoted line or when the header declares
it; the case default (+05:00) applies only when the header declares none. The place-name time zones
are only the four in `config/gazetteer.json`. The evaluator's "wrong"
includes true facts the reference does not list, so admission precision is a lower bound. The
self-test cases are built on this one synthetic case.

## Proposed order of fixes

The submission deadline is 11 December 2026, 18:00 PST. Small, separate commits, each with the test
that reproduces the problem first; the demo invariants (104 events, the same 16 findings) checked
after each.

1. **Field checks (P0): B1, B2, B3.** Date: the quoted line or its neighbours must state the date
   (any format the case uses). Offset: must be stated in the document or equal the case default.
   Currency: must be stated on or near the line or in the document header. A failing money fact is
   held back; other events lose the field with a warning, as now.
2. **Fail closed (P1): B6, B5.** Unknown kind held back with a reason; `init_schema` ignores only
   "already exists" errors.
3. **Evaluator (P1): B14, B15.** Devices compared as equal sets; admissibility precision/recall and
   schema validity rate in the JSON; mutation results written to `reports/evaluator_self_tests.json`.
4. **Traceability (P1): B8, B9, integrity check.** `:RuleRun` node (time, commit, thresholds) linked
   from each finding; append-only audit entries in `case.rl`; `alibi check` reports integrity
   counts.
5. **Rules (P1): B10, B13.** Unit tests for R2, R3, R5, R7, R8, R9, R10; R10 states which documents
   are independent (distinct file hashes) and does not count a shared document as confirmation.
6. **Honesty and sync (P1/P2): B4, B7.** Neutral names in the prompt example (new prompt hash;
   README says the stored runs used `297fefeb...`); one list of formats in code, UI and README.

Needs the owner's decision:

- A live end-to-end run on a new, independent document needs a model. Ollama is not installed here;
  the GitHub Actions benchmark workflow can run it (CPU, slow).
- Re-running the model benchmark after the prompt change (B4): done. qwen2.5:7b in run 47740913079,
  llama3.1:8b in run 47777758613 after it crashed in the first one (N5); see "B4 benchmark re-run".
- IBM AMLSim / AML-Data: download and licence check.

After the deadline (larger changes): `EvidenceSpan` per field with page/row/column, review states
with manual acceptance, bank references in payment ids, PDF page locators, size limits, Ask the
case planner and query log, OCR, document-type extraction schemas, a 14B model.
