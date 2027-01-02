<!-- CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment variables and file formats keep the old name for compatibility. -->

# ALIBI 2.0 pre-audit (G0, audit only)

This report checks every measure M01-M20 of the ALIBI 2.0 plan
(`ALIBI_2_0_MASTER_IMPLEMENTATION_PLAN_RU.md`, kept outside the repo) against the code at one commit.
It is G0 from section 30 of the plan. No source file was changed. The only new files are this report,
`reports/audit/run_manifest_g0_f24dd19.json` and `reports/audit/g0/`, which holds three probe scripts
and their output.

## 1. Baseline (commands run on 2026-12-07)

| Item | Value | How it was obtained |
|---|---|---|
| Commit | `f24dd19482d9959fd5bf9c187a52db959786da42` on `main`, same as `origin/main`; tree clean | `git rev-parse HEAD`, `git status --porcelain` |
| OS | Windows-11-10.0.22621-SP0 | `platform.platform()` |
| Python | 3.14.0 (project `.venv`) | `sys.version` |
| Relate | relate-db 1.5.0 | `importlib.metadata` |
| Ollama | **not installed** on this machine | `ollama --version` → command not found |
| CLI | `build, detect, explain, brief, stats, path, ask, eval, add, check, selftest` | `python -m alibi --help` |
| Tests | **364 passed in 75.11 s**, exit 0 | `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider` |
| CI | tests run 47821206368 on f24dd19: success (Ubuntu and Windows × Python 3.12 and 3.14) | `gh run list` |
| Lock file | `requirements-lock.txt`, 58 pinned lines, no hashes | file |
| Not installed | python-docx, hypothesis, pydantic, rapidfuzz | `importlib.metadata` |

The first test run in this audit used the Windows Store `python` stub instead of the venv and exited
with code 49 without running any test. That run does not count; the result above is from the venv.

All live model numbers below come from runs that are already stored, made in GitHub Actions
(`data/benchmarks/`). No model ran during this audit.

## 2. Status legend

Each status describes the gap the measure is meant to close, at f24dd19:

- **FIXED**: closed, with a test or probe as evidence.
- **PARTIAL**: some of it is in place, and the rest is listed.
- **EXISTS**: the gap is open.
- **NOT_VERIFIED**: could not be checked here, with the reason given.
- **NOT_APPLICABLE**: does not apply to this code.

A status is a code-reading result unless the row names a probe or test that was run.

## 3. Confirmed defect reproduced in this audit

**A1. A failed multi-file import leaves a partial case that `alibi check` accepts** (M02, M04, M13; P0 for case integrity)

- **Where:** `alibi/pipeline.py` `ingest_new` (line 195).
  - Each file is written as soon as it has been extracted (`graph.write_document`).
  - The audit entry (`audit.append(db, "import", ...)`) and the rule run come only after the loop.
  - Relate runs in autocommit mode, and ALIBI never turns it off (no `autocommit`, `commit` or `rollback` anywhere in `alibi/`).
- **Reproduction:** `reports/audit/g0/interrupted_ingest.py`, output in `interrupted_ingest.out.txt`.
  1. Build the demo case into a temp file.
  2. Run `ingest_new` on `[31_bank_statement_..., 99_unknown_note.txt]` with no model. There is no extraction for the second file.
  3. The import raises `RuntimeError`.
  - Document 31 and its 3 events stay in the graph.
  - The audit trail still ends at `build`, and no rule run took place.
  - `integrity.check` returns `ok: True` with no warnings.
- **Why it matters:**
  - Facts are in the case with no record of how they got there.
  - A second `add` of document 31 reports "already in the case, unchanged". The audit trail then lists it only as skipped, so it never records when the document was added or from which extraction.
- **What is available to fix it:** `reports/audit/g0/tx_probe.py` shows that Relate 1.5 rolls back uncommitted writes when `autocommit = False`, and keeps committed ones after reopening.

**A2. `alibi build` deletes the old case before the new one is written** (M13; code reading only, not run)

- `pipeline.build` removes `out` (line 157) and only then writes the new graph into the same path.
- If a document fails during writing, the previous `case.rl` is gone and a partial one is left in its place.
- Extraction and validation run before the delete, so most model failures stop the build earlier. What remains exposed is a failure during the graph write itself.

## 4. Measures M01-M20

### M01 Baseline — FIXED (this audit)
- **Evidence:** section 1 and `reports/audit/run_manifest_g0_f24dd19.json`. The earlier manifest `reports/run_manifest.json` (stage 7, 273cf7a) is kept.
- **Open:**
  - No model version can be recorded locally because Ollama is not installed.
  - The lock file has no hashes.

### M02 One data contract, one admission point — PARTIAL
- **In place:**
  - Every model or reference output goes through `extract.normalise` (line 632). Admission is decided there (`out["admissible"] = not reasons`, line 818), and the result is checked by `validate_normalised` (line 522).
  - Both input paths call it:
    - `build` (pipeline.py:141-142);
    - `ingest_new` (pipeline.py:241-242), which is used by CLI `add` (cli.py:136) and the app upload (app.py:140).
  - `graph.write_document` validates again before writing (graph.py:143-145).
  - The model cannot set `admissible`, provenance or identity fields (N7: `PIPELINE_PROPS`, tests in `tests/test_model_props.py`).
  - Malformed model output costs a field, never the build (N5 and N8, `tests/test_malformed_output.py`).
  - There is no third path, such as a structured importer, that could bypass this.
- **Open:**
  - A1: writes are not atomic.
  - Admission is one boolean plus reason strings. There are no separate `admission_state` and `review_state` axes (plan 28.2).
- **Minimal change:** G1-1 and G1-4 below.
- **Test:** a 2-file import whose second file fails leaves the case unchanged (documents, events, audit length).
- **Risk:** a transaction around rule runs must also cover `write_findings`, which deletes and recreates findings.

### M03 Field-level evidence — PARTIAL
- **In place:**
  - The quote must be on a line of the document.
  - Time, date, UTC offset, currency and amount are checked against the quoted line and its neighbours (`source_values.py`, window of 3 lines).
  - On statements, SWIFT copies and approval tables, who paid whom, which accounts and who approved are checked against the columns and fields (`money_checks.money_fact_checks`, `statement_side`, `swift_accounts`).
  - People, accounts, devices and files must be named in the document.
  - Tests: `test_field_grounding.py`, `test_money_checks.py`, `test_quarantine.py`.
- **Open:**
  - The result is stored as a list of failed fields (`e.unverified`) plus reasons. There is no per-field record of value, normalised value, locator, method and status.
  - The locator is a line number only: no PDF page and no CSV column.
  - Roles are checked against document structure only for money documents; elsewhere the person must only be named in the document.
- **Minimal change:** G1-3.
- **Risk:** low if the change only records what the existing checks already decide.

### M04 Quarantine as a real boundary — PARTIAL
- **In place:**
  - Inadmissible items become `:Quarantine` nodes with no edges (graph.py `write_quarantine`).
  - Before every rule run, `rules.quarantine_unsupported` moves any inadmissible event or relation, and what was derived from it, out of the graph.
  - An ON_SITE interval is admissible only if both badge events are (graph.py ENRICH).
  - `forget_document` removes a replaced document's events, derived intervals, PAID edges, relations and held items, and keeps facts that another document also records.
  - Findings are replaced on every run, so a rerun does not duplicate them.
  - R10 marks a link as independent only when the documents differ by content hash; a copy of a document is not added at all.
  - `alibi check` covers `quarantine_isolated`, `findings_have_evidence` and `derived_events_have_parents`.
  - Plan 6.2 invariants with dedicated tests:
    - 1 (`test_rules_use_only_facts_marked_admissible`, `test_rules_refuse_unsupported_facts_written_by_other_means`);
    - 4 (`test_every_finding_links_to_the_rule_run_that_produced_it`, finding EVIDENCE edges);
    - 5 (`test_a_copy_of_a_document_under_another_name_is_not_a_second_source`, `test_r10_a_copy_under_another_name_is_not_an_independent_source`);
    - 7 (`test_ingesting_the_same_document_twice_adds_nothing`);
    - 8 for a single document (`test_a_changed_document_replaces_its_old_facts`, `test_forgetting_a_document_keeps_an_event_another_document_also_records`).
  - Invariants 2 and 3 are enforced in code: the guard drops unsupported relations, and an ON_SITE interval's `admissible` is the AND of its parents'. I found no test dedicated to either.
- **Open:**
  - A1 (invariant 8 holds per document, not per import).
  - No dedicated tests for invariants 2 and 3.
  - No manual review or release of a held item exists yet, so invariant 6 has nothing to apply to.
  - No adversarial report in the format of plan 6.3 has been written.
- **Minimal change:** G1-1, then G1-5 (adversarial report generated from the existing tests).

### M05 Evaluator — PARTIAL
- **In place:**
  - One-to-one matching per document (`evaluate._pairs`, line 120).
  - Strict and partial scores reported separately.
  - Field accuracy, where a value the reference does not give counts as `not_evaluable`.
  - Admission, schema and abstention metrics.
  - The number of reference events that more than one prediction could match (`ambiguous`).
  - A mutation self-test (`selftest.py`, `reports/evaluator_self_tests.json`).
  - Finding scoring is also one-to-one (`expected.score`).
- **Open:**
  - Matching is greedy, not maximum. It can only under-count matches, but it is not the unique optimal pairing the plan asks for.
  - A zero denominator gives 0.0 instead of N/A.
  - No uncertainty intervals: 16 planted findings means one finding is 6.25 points.
  - No per-rule TP/FP/FN table, only lists of missed and unexpected findings.
  - No frozen holdout. All 30 documents are one development case, and the earlier prompt took its examples from it; the current prompt is neutral (2db7c2f4).
- **Minimal change:** G2-1 to G2-3. Re-score the stored runs, and keep the old JSON next to the new.

### M06 Payment identity — PARTIAL
- **In place:**
  - `extract.event_id` (line 499) builds the payment key from accounts, amount to 2 decimals, currency (`UNKNOWN` if missing, never assumed USD) and the day in the case time zone.
  - Look-alikes within one document get occurrence suffixes.
  - Records of the same accounts, amount and day more than 2 h apart are kept separate with a review note (`PAYMENT_MERGE_WINDOW`).
  - Tests: `test_event_ids.py`.
- **Open:**
  - A bank or SWIFT reference (`:20:`, UETR, statement reference) is neither stored nor used in the key.
  - Amounts are written to the graph as `float` (graph.py `write_event`), with no exact decimal text.
  - Equal look-alikes in two documents are paired by their order (k-th with k-th) instead of being sent to review.
- **Minimal change:** G3-1.
- **Risk:** the ids of existing payments would change. That needs a rebuild of the demo case and a re-score, compared against the stored numbers.

### M07 Parsing and extraction structure — PARTIAL
- **In place:**
  - `documents.py` reads .txt, .md, .log, .csv and .eml as UTF-8.
  - .docx is read with the standard library, table rows as tab-separated lines.
  - .pdf is read through its pypdf text layer; a PDF without one is rejected with a clear error, and no text is guessed.
  - The model call retries a bounded number of times when the output is not JSON (`llm.py:145`).
- **Open:**
  - PDF pages are joined without page numbers.
  - .eml is read as raw text, so base64 or quoted-printable bodies are not decoded.
  - There is no per-document-type schema and no chunking: one call per document.
  - Format is detected from the file suffix only.
- **Minimal change:** G3-3.

### M08 LLM extraction quality — EXISTS (measured, low)
Stored runs with the case-neutral prompt 2db7c2f4, from README and `data/benchmarks/eval_*_p2db7c2f4.json`:

| Model | Events matched (partial) | Strict | Planted contradictions found | False findings |
|---|---|---|---|---|
| qwen2.5:7b | 38/99 | 19 | 0/16 | 1 |
| llama3.1:8b | 10/99 | 4 | 0/16 | 0 |

- The older demo-example prompt scored 26 (18) and 18 (11), with 1/16 contradictions each. Those rows are kept.
- **In place:** raw output, prompt SHA-256, Ollama version and model id are stored per run.
- **Open:**
  - No `error_analysis.csv`.
  - No ablation (E1-E6).
  - One run per model.
  - No 14B run. This is likely BLOCKED_RESOURCE on the 4-core GitHub runner, given the time limit, but that has not been measured.
- **Minimal change:**
  - G3-2: error analysis from the stored outputs, which needs no new model run.
  - Then the ablation runs, after the user approves CI time.

### M09 End to end — NOT_VERIFIED (BLOCKED locally)
- **Blocker:** no Ollama on this machine. The CI benchmark is a live run, but on the 30 known documents, not on a new one.
- **In place:**
  - The upload path is tested with a mock model (`tests/mock_llm.py`, `test_pipeline_contract.py`).
  - Re-adding an unchanged file is skipped.
  - A changed file replaces its old facts.
- **Open:**
  - No new independent document.
  - No `reports/reproduction_commands.md` or `reports/e2e_run.log`.
  - No export command: `brief` prints a summary, but there is no JSON report with hashes.
- **Minimal change:** G4-1. It needs a new document written or approved by the user, plus either Ollama installed locally or one CI job.

### M10 Entity resolution across languages — PARTIAL
- **In place:** `extract.norm_name`:
  - NFKC, case folding, Russian and Uzbek Cyrillic transliteration, x→kh and q→k;
  - all apostrophe forms of o‘ and g‘ are removed;
  - honorifics and job titles are ignored.
- **Merging (`Registry.resolve`):** an entity is merged only when exactly one candidate is compatible; otherwise it stays separate and a warning is written. Probe results:
  - `Рустам Алиев` → `person:rustam_aliev`;
  - a bare `Aliev` → not merged;
  - `Anvar Aliev` → not merged.
- **Tests:** `test_registry.py` (6 tests).
- **Open:**
  - Transliteration merges happen automatically; they are not proposed for review.
  - The candidates are not stored.
  - Several cases of plan 10.4 have no test: Uzbek Cyrillic against Latin with ʻ and ’ forms, a company in both scripts, a hyphenated name with diacritics.
- **Minimal change:** G5-1 (tests first; change behaviour only if a test fails).

### M11 Rules outside the demo — PARTIAL
- **In place:**
  - Registry `rules.RULES` (line 535): R1, R2 badge and interval, R3, R4 loop and kickback, R5-R9, plus R10 as a meta-rule.
  - Each rule run is a `(:RuleRun)` with the commit, a SHA-256 per rule over its query, thresholds and severity, and the parameters as JSON.
  - Positive and negative unit tests (`test_rules_unit.py`, `test_rules_negative.py`).
- **Open:**
  - No matrix showing the 6 cases of plan 17.2 (positive, benign, boundary, ambiguous, missing evidence, quarantined input) per rule.
  - Thresholds live in code. They are recorded per run, but there is no config file.
  - No data outside the demo case.
- **Minimal change:** G5-2, a coverage matrix generated from the tests, with gaps filled by tests only.

### M12 Independent datasets — EXISTS (BLOCKED)
- Nothing is integrated.
- IBM AMLSim and AML-Data need the user's permission to download (filename, source, size) and a license check. That is BLOCKED_LICENSE until both are done.
- No independent document corpus exists.

### M13 Case integrity and history — PARTIAL
- **In place:**
  - Hash-chained audit trail inside `case.rl` (`audit.py`), verified by `alibi check`.
  - Document text SHA-256 and file SHA-256 are stored.
  - The previous SHA-256 of a replaced document is kept.
- **Open:**
  - A1 and A2.
  - No `schema_version` and no migrations.
  - No backup before a write.
  - Moving a case file to another folder or OS is untested.
- **Minimal change:** G1-1, G1-2, then G5-4.

### M14 Local data and execution safety — PARTIAL
- **In place:**
  - The LLM endpoint host is parsed, not substring-matched; a remote host needs `ALIBI_ALLOW_REMOTE_LLM=1` (`llm.py:36,64-71`).
  - The model request has a timeout.
  - Questions run through `graph.read_query`, which has three layers:
    - a write-clause regex;
    - a read-only connection, which Relate enforces on its own: `reports/audit/g0/ro_probe.py` shows CREATE, SET and DELETE refused;
    - a 10 s timeout and a 200-row cap.
  - Prompt-injection tests.
  - Model prop names never become query text (N7).
  - Streamlit is bound to 127.0.0.1.
- **Open:**
  - No limits on file size, PDF page count or rows.
  - .docx is unzipped with `z.read` and no size check (zip-bomb exposure; code reading only, not run).
  - Format is detected from the suffix only.
- **Minimal change:** G5-3.

### M15 OCR — EXISTS (optional, G7)
Scanned PDFs are rejected with a clear message. No OCR engine is installed. Not started, as the plan advises.

### M16 Semantic search — EXISTS (optional, G7)
None. The exact and lexical baseline is `norm_name` plus aliases.

### M17 Bounded investigation assistant — PARTIAL (optional, G7)
- **In place:**
  - "Ask the case": the model writes a read-only Cypher query, run through `read_query` (above).
  - Three preset questions work without a model.
  - The explanation model cannot create findings and must cite `[doc:line]`.
- **Open:** the plan asks for typed tools instead of free Cypher written by the model, plus limits on steps and hops.

### M18 Interface and report — PARTIAL (optional, G7)
- **In place:** the Streamlit app has finding cards with quotes, a graph, a timeline, held-back items, and NEW markers after an upload.
- **Open:** no review queue and no export.

### M19 Speed, stability, caching — PARTIAL
- **In place:**
  - A cached extraction is used only if it was made from exactly this text (SHA-256), and is reported as `cache`.
  - Time is logged per document.
  - The CI benchmark has 3 build attempts and a 355-minute timeout.
- **Open:**
  - The cache key does not include the model or the prompt, so an output from an older prompt is reused silently.
  - No resource profiles and no peak-memory record.
- **Minimal change:** G3-4.

### M20 Release without unproven claims — PARTIAL
- **In place:**
  - CI on two OSes and two Python versions.
  - Lock file, MIT LICENSE, `AI_USAGE.md`, `AUTHORS.md`, `CONTRIBUTION_MAP.md`.
  - Manifests.
  - README benchmark rows are written only by `alibi eval --write-readme`.
- **Open:**
  - The lock file has no hashes.
  - Dependency licenses have not been audited.
  - Offline install has not been tried.
  - Scorecard subcriteria are not agreed yet (plan 30.1). No score is given in this report.

## 5. Proposed patches, in gate order

Rules for every patch:

- One small commit each, with a regression test, a real test run and its SHA.
- No push without the user's approval.
- Patches marked **(needs user)** wait for a decision.

**G1 Contract (M02-M04)**
1. **Atomic import.** `ingest_new` extracts and validates every file first, then writes documents, audit entry, rule run and findings in one Relate transaction (`autocommit = False`, commit, or rollback on error). Fixes A1.
   - Test: the A1 scenario leaves documents, events and audit length unchanged, and the error is reported.
2. **Safe rebuild.** `build` writes to a temp file next to `case.rl` and replaces the old file only after success (`os.replace` after closing handles). Fixes A2.
   - Test: a forced failure during the write leaves the old case intact.
3. **Per-field status record.** Store what the existing checks already decide as `field_status` on each event and held item: SUPPORTED, UNSUPPORTED or NOT_APPLICABLE per checked field. Admission logic does not change.
   - Test: a wrong amount marks `amount` UNSUPPORTED and holds the event.
4. **New `alibi check`: `documents_in_audit_trail`.** Every Document has a build or import record with the same SHA-256.
   - Test: a document written outside the pipeline fails the check.
5. **Adversarial report.** `reports/adversarial_report.json` is generated from the existing quarantine, injection and field tests. It lists tests run, facts held back, validator misses, and facts that reached findings.

**G2 Evaluator (M05)**
1. Maximum one-to-one matching, small augmenting-path code from the standard library, no new dependency. Re-score every stored run and keep the old JSON. Report any change.
2. Zero denominators give `null` (N/A) instead of 0.0.
3. Wilson 95% intervals on counts, and a TP/FP/FN table per rule for findings.
4. Mark the Kestrel case as `dev` in the reports. State that no holdout exists yet.

**G3 Extraction (M06-M08)**
1. Payment reference: store `source_reference` when the quoted line or its SWIFT block has one, and prefer it in the key. Look-alikes with no reference are flagged for review. Exact decimal text is stored next to the float. Requires a rebuild of the demo case and a re-score.
2. `reports/error_analysis.csv` from the stored qwen and llama outputs. No new model run.
3. PDF page numbers per line, and .eml MIME decoding.
4. Cache key includes the prompt SHA-256 and the model; a mismatch counts as stale.
5. **(needs user)** Ablation E1-E4 and fresh live runs in CI, about 6 h of runner time per model per variant. A 14B run only if a pilot fits the runner.

**G4 End to end (M09)**
1. **(needs user)** A new document the user writes or approves, a live model (local Ollama install or one CI job), `reports/reproduction_commands.md` and `reports/e2e_run.log`, a rerun showing no duplicates, a replaced version, and a JSON export.

**G5 Robustness (M10-M14, M19)**
1. Multilingual entity tests from plan 10.4.
2. Rule coverage matrix (6 cases per rule); missing cases added as tests.
3. Input limits: file size, PDF pages, total unzipped .docx size, and content checks beyond the suffix.
4. `schema_version` in CaseMeta; unknown versions open read-only; a backup copy before every write.
5. **(needs user)** IBM AML data: permission to download and a license check, then a small fixture and adapter.

**G6 Release (M20).** Refresh the manifest, sync README with code, run an offline install test and a dependency license list.

**G7 Optional (M15-M18).** OCR pilot, retrieval, typed read-only assistant tools, review queue and export UI. Each one is separate and must cause no regression.

## 6. Not run in this audit

- No live model run: Ollama is not installed (BLOCKED).
- No clean-machine install.
- No OS-transfer test of `case.rl`.
- No zip-bomb or large-file run. The finding in M14 is from code reading.
- No IBM data download. It needs permission.

## 7. Progress after the audit

| Patch | What changed | Evidence |
|---|---|---|
| G1-1 | Atomic import: files are checked first, then written in one transaction (D22). Fixes A1. | `tests/test_atomic_writes.py`: 4 tests. On f24dd19 code, both A1 scenarios fail on their assertions. 368 passed. Demo build invariants unchanged. |
| G1-1b | `alibi detect` and the app's re-check replace findings in one transaction (D22). | `test_a_rule_run_that_fails_keeps_the_previous_findings` fails without the transaction. 369 passed. |
| G1-2 | `alibi build` writes `case.building.rl` and replaces `case.rl` only when it is complete (D22). Fixes A2. | 3 tests in `tests/test_atomic_writes.py`, all failing on the previous code (A2 is now reproduced, not only read). 372 passed. Demo build invariants unchanged. |
| G1-3 | Per-field check status on every event and relation, stored on the source edge and held items; the contract refuses an admitted fact that keeps a failed value (D23). | `tests/test_field_status.py`: 15 tests, including invariants over the reference and every stored model run (569 events). Demo build identical; 4 stored runs re-score unchanged. 389 passed. |
| G1-4 | `alibi check` gains `documents_in_audit_trail`: each document against the SHA-256 its build or import entry recorded, earlier versions included; a document recorded but missing is a violation (D24). | `tests/test_integrity.py`: 3 new tests (text and hash changed together, document added or removed by another tool, replaced document and its history); they fail on the previous check code. Bundled `case.rl` passes. 392 passed. |
| G1-5 | `alibi adversarial` adds the 9 attacks of plan 6.3 to a copy of the demo case through the import path, runs the rules, and writes `reports/adversarial_report.json` (D25). 17 planted facts: 8 held, 5 not written, 1 removed, 3 admitted. **2 known misses:** prompt injection that quotes the injected note (changes the R6 finding), and a namesake attached to the suspect (6 findings). | `tests/test_adversarial.py`: 25 tests. Defended attacks must be held and reach no finding; controls must be admitted; the two gaps must still show; the committed report must equal a fresh run. 417 passed. |
| M06 | Bank references decide which records are one transfer (D33). | `tests/test_payment_references.py`: 23 tests, 7 fail on the previous code. |
| M07, M14 | Email decoding, input limits, disguised files, encodings, PDF pages (D35). | `tests/test_input_boundaries.py`: 21 cases, 18 fail on the previous code; the other 3 check that ordinary files read as before. |
| M07 | Exact readers for SWIFT MT103, MT940 and camt.052/053/054; `add` takes the same path as `build` (D34). | `tests/test_bank_formats.py`; `demo_bank_formats/`: a round trip across three formats found with no model. 8,000 rows are checked in 3 to 5 s. Not tried on exports of a real bank. |
| M05 (G2) | Maximum matching, null rates, 95% intervals, per-rule and relation scores, dev-set label (D36). | `tests/test_scoring.py`, matching compared with brute force on 300 random cases. Matched counts of the 4 stored runs unchanged. The holdout case: see the row M05, M08, M09 (G4) below. |
| M08 (G3) | Error analysis of the stored runs; repairs from the source and stricter checks (D37, D38). | `reports/error_analysis.csv`, `tests/test_repair.py` on texts outside the demo case, before/after table in D38. Self-test 33/33, adversarial 0 of 17 admitted. A live model on an unseen case: see the row M05, M08, M09 (G4) below. |
| M10 | Same given name and surname with or without a patronymic are one person if only one is known; people referred to by id only are matched. | `tests/test_repair.py`. |
| M13 (G5) | Layout version, read-only for newer files, copy before `add`, visible review notes (D39). | `tests/test_case_file.py`. Encryption and access rights: see D47 below. |
| M10 (G5-1) | Names in Uzbek and Russian Cyrillic, Latin, with accents and legal forms (D41). Close spellings are listed, not merged. | `tests/test_names.py`: 62 tests. 33 of 34 spellings of one person's name merge (19 before), no different people do. |
| M11 (G5-2) | Rule coverage matrix, six cases per rule; eight weaknesses in R2, R3, R6, R7 and R8 fixed (D40). | `reports/rule_coverage.md`, `tests/test_rule_matrix.py`: 91 tests, 11 fail on the previous rules. Thresholds in a file: D43; data outside the demo case: D48, both below. |
| M20 (G6) | Lock file with hashes, licence list, install and run without internet (D42). | `scripts/offline_install_check.py` (Linux), `reports/dependency_licenses.md`, `tests/test_release.py`. |
| M11 | A case has its own time zone, places and rule thresholds in `case_settings.json`; an unknown key or a value outside its limits stops the build (D43). | `tests/test_settings.py`: 28 tests. |
| M03, M04 | Checks read the layout of a record (tables, blocks of `Name: value`) and the grammatical case of a Russian or Uzbek name (D44). | `tests/test_layout.py`: 53 tests. On `clinic`, true facts held back: 6 before, 0 after. |
| M07, M08 | Records and statements are read by code, with no model; names are joined over the whole case, and two candidates mean nobody (D45, D46). | `tests/test_record_reader.py`, `test_prose_reader.py`, `test_spoken.py`, `test_linking.py`, `test_case_reader.py`. The bundled case without a model: 16 of 16 findings, before 1 of 16 with qwen2.5:7b. |
| M07, M11 | The reader on papers it had not seen, five batches, 144 papers: 112 of 297 facts at the first try (38%), 6 wrong; no growth from batch to batch (D48). | `tests/papers/`, `tests/test_invented_papers.py`. **Open:** papers of a real organisation; all of these were written by the program's author. |
| M13 (G5) | A case can be locked with a password (`age` format); case files are readable by their owner only (D47). | `tests/test_private.py`: 20 tests; files opened with `age` 1.3.2 and back. **Open:** accounts and roles. On Windows the rights are those of the folder. |
| M04, M18 | Review queue: the lines a person should read, and facts a person enters or takes back, checked, signed and recorded (D49). Invariants 2, 3 and 6 of plan 6.2 have tests. | `tests/test_by_hand.py`: 31 tests, one drives the form in the app; `tests/test_admission_invariants.py`: 8 tests, four of them fail without the guard. **Open:** a second person's consent; export. |
| M07, M18 | Of the facts missed at the first try a quarter was neither read nor listed; now a line that may hold a fact is listed (D50). | `tests/test_unread.py`: 42 tests. The same readers, 352 facts: 52 silent before, 10 now. |
| M05, M08, M09 (G4) | Two cases the program had not seen. `silk` stayed closed until the work was finished and was run once: 17 of 22 events, 7 of 10 ties, 4 of 9 contradictions, 1 false. `clinic`, opened first: with the local model as before 15 of 56 events and 2 of 12 contradictions. | [`unseen_cases/README.md`](../unseen_cases/README.md), `reports/reproduction_commands.md`, `reports/e2e_run.log`. |
| M05, M07 | The causes of the errors on `silk` were fixed by general rules after its result was published (D51). On `silk`, **no longer unseen**: 19 of 22 events, 9 of 10 ties, 7 of 9 contradictions, 1 false, no fact lost in silence. | `tests/test_forms_of_the_closed_case.py`: 34 tests, 27 of them fail on the program as it was. **Open:** a new closed case. |
| M15 | Scans are read by Tesseract on this computer; a fact on a doubtful word waits for a person, who compares the doubtful lines with the page once (D52). Two silent losses fixed on the way: a scanned page inside a PDF with text, and files of an unsupported format. | `tests/test_scans.py`: 101 tests, all but one with the recogniser replaced. The three cases as drawn scans: 31 of 31 contradictions after the comparison, none false before or after. **Open:** real scans; handwriting. |
| M12, M16 | Not started. | IBM AML data needs the owner's permission to download; semantic search is optional. |
