<!-- CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment variables and file formats keep the old name for compatibility. -->

# ALIBI 1.2 audit (stage 1, no product code changed)

- Commit audited: `350a9f2ef2a16c42b8deb685fedab270ca5766db` (main), clean working tree.
- Python 3.14.0, relate-db 1.5.0, Windows 11. `python -m compileall alibi`: OK. `python -m pytest -q`:
  117 passed (`reports/pytest.txt`). CI on this commit: 4/4 jobs passed.
- Reproduction: `python scripts/audit_probes.py` builds the demo case into a temporary directory and
  runs probes P1-P7 on copies. Output of this run: `reports/audit/probes_350a9f2.json`.
- Severity: **P0** can change findings or let an unsupported fact reach the rules; **P1** weakens
  evidence or metrics; **P2** transparency or hygiene.

## Problems found

| # | Sev | Where | Problem | Reproduced by |
|---|---|---|---|---|
| A1 | P0 | `pipeline.ingest_new` (`pipeline.py:142`) | The same document added under another file name is ingested again. Non-payment event ids include the document id (`extract.event_id`, `extract.py:426`), so every fact is duplicated. Demo case: 16 -> 20 findings (4 duplicate R2/R5/R9 findings) and corroboration links 25 -> 45. A copy inflates both the findings and R10. | P1 |
| A2 | P0 | `pipeline.ingest_new`, `graph.write_document` (`graph.py:113`) | A changed version of a document with the same id replaces `d.text`, but the events, relations and quarantine records of the old version stay. Probe: the old BADGE_IN remains sourced from a document whose text no longer contains its quote. | P2 |
| A3 | P0 | `rules.quarantine_unsupported` (`rules.py:541`), `graph.write_event` (`graph.py:177`) | `:Event` nodes carry no `admissible` flag; the rules' own guard checks only `grounded = false` and an unverified time. An event written by another tool with `grounded: true` and a person the document never names is used by the rules. 0 of 104 events carry `admissible`. | P3 |
| A4 | P1 | `extract.event_id` (`extract.py:432-435`) | Payment identity is accounts + amount + calendar day: two different transfers with equal accounts and amount at 10:00 and 16:00 on one day become one event. `USD` and a missing currency give the same id (USD is a special case). The day is taken from the local date string, so the same instant written in UTC and in UTC+5 can fall on different days. No bank reference is used. | P4 |
| A5 | P1 | `extract.unsupported_refs` / `mentioned` (`extract.py:388-409`) | Participant roles and account direction are not checked against the text: payer/payee swapped and from/to accounts swapped on a real bank-statement line stay admissible. Names and accounts are checked at document level, not on the quoted line. | P5 |
| A6 | P1 | `evaluate._match` (`evaluate.py:71`) | The strict score requires the reference participants as a subset: an extra participant (here an invented payee) still counts as a strict match. No F1, no field-level accuracy, no count of ambiguous matches. | P6 |
| A7 | P1 | `expected.score` (`expected.py:46`) | Finding-level matching uses rule + regex on the finding title + evidence document prefixes. Structured fields (subjects, evidence event ids) are not compared. | code reading |
| A8 | P2 | `pipeline.ingest_new` (`pipeline.py:146`), `extract.load_raw_cache` | The extraction cache is keyed by file name, not by content hash. With the local LLM running, a cached file of the same name is used instead of a live run (shown as "cached extraction"); for a changed document the old extraction is applied to the new text (its quotes then fail and go to Quarantine). | code reading |
| A9 | P2 | `agent.ask` (`agent.py:222-225`) | Read-only connection plus a regex guard, but no query timeout and `LIMIT 50` is only requested in the prompt, not enforced. `:Quarantine` is not in the schema prompt yet is readable; answers are raw rows with no label saying a row is held back. | P7 (guard does not block a Quarantine query) |

Found later, while re-scoring the stored model runs after the A5 fix:

| # | Sev | Where | Problem | Reproduced by |
|---|---|---|---|---|
| A10 | P1 | `extract.normalise` (`fix_id`, event reference fields) | Account ids were not in one form: `acct:UZ09 TTRB 0000 ...` became `acct:uz09_ttrb_0000...`, not the canonical `acct:uz09ttrb0000...`, so a model that read the right account still counted as wrong and the account was a second node. Reference fields were not type-checked: qwen2.5:7b wrote `from_account: "file:bank_account"` on 23 money events, and it passed the account check at the time because the document contains the words "bank" and "account". | stored qwen2.5:7b and llama3.1:8b runs in `data/extracted/` |

## Status after stage 2 (fixes)

| # | Status | Commit | Test |
|---|---|---|---|
| A1 | fixed | 4bd9f92 | `test_a_copy_of_a_document_under_another_name_is_not_a_second_source`, `test_build_skips_a_duplicated_file` |
| A2 | fixed | 4bd9f92 | `test_a_changed_document_replaces_its_old_facts`, `test_forgetting_a_document_keeps_an_event_another_document_also_records` |
| A3 | fixed | 4bd9f92 | `test_rules_use_only_facts_marked_admissible` |
| A4 | fixed (no bank reference: the demo statements carry none) | 5cad25e | `tests/test_event_ids.py` (currency, days, time zones, 2 h merge window, date-only records) |
| A5 | fixed | 36069b1 | `tests/test_money_checks.py` (statement Debit/Credit column, SWIFT :50/:59, approved/requested/posted-by columns, account holders, participant near the line) |
| A6 | fixed | 362e044 | `test_strict_match_needs_exactly_the_reference_participants_and_roles`, mutation tests |
| A7 | fixed | 362e044 | `test_planted_finding_is_matched_on_structure_not_title_words` |
| A8 | fixed | 9ee4dbc | `test_a_cached_extraction_of_another_version_is_not_used`, `test_the_reference_extraction_is_only_for_the_file_it_was_made_for`, `test_with_the_model_running_an_unrecorded_cache_entry_is_not_used` |
| A9 | fixed | 874ede6 | `test_a_runaway_question_is_stopped_by_the_time_budget`, `test_answers_are_capped_and_held_back_items_are_flagged`, `test_ask_says_when_the_model_read_held_back_items` |
| A10 | fixed | (this commit) | `test_account_ids_have_one_canonical_form`, `test_money_account_pointing_to_another_entity_type_is_held_back`, `test_reference_field_of_the_wrong_type_is_cleared_with_a_warning` |

Also added in 55b890f (plan item, not an audit finding): every `:Document` records its provenance -
file and text SHA-256, the reader that turned it into text, the model, the prompt hash and the
extraction time (`test_documents_record_their_provenance`).

Probes after the fixes: P1 16 findings / 25 R10 links with the copy offered (copy refused), P2 no stale
event, P3 probe event moved to Quarantine, P4 all three identity checks pass, P6 extra participant fails
strict. P5 (swapped roles and accounts stay admissible) was unchanged at that point: that was A5.
After the A5 fix (`reports/audit/probes_after_fixes.json`, re-run on 55b890f plus the A10 change) P5
is held back: "the statement books this amount as a debit of its own account". The other probes give
the same results as before.

Effect on the demo case: none. 104 events, the same 16 findings, the same event ids, 0 facts held back
(compared with a build before A5, A8, A9 and A10). Effect on the stored model runs (same raw output,
re-scored): event scores unchanged (qwen2.5:7b 26/99 partial, 18/99 strict; llama3.1:8b 18/99, 11/99);
account field accuracy up (qwen2.5:7b `to_account` 0/17 -> 6/17; llama3.1:8b `from_account` 0/14 -> 3/14,
`to_account` 2/14 -> 3/14). The money events these models got wrong are now held back with a reason
instead of reaching the graph.

## Checked and in order

| Check | Result |
|---|---|
| `admissible`, `grounded`, `quarantine` on every normalised event and relation | Yes: `validate_normalised` raises `NormalisedSchemaError`; `write_document` calls it first (tests in `test_quarantine.py`). |
| Inadmissible events/relations kept out of the graph at write time | Yes: written only as `:Quarantine` (no edges). |
| Stale findings after facts change | `write_findings` deletes and recreates all findings on every rules run; R10 is recomputed. |
| Derived facts of a quarantined event | `quarantine_unsupported` removes its PAID edge and ON_SITE intervals before the rules run. |
| Reference data in live mode | `build --source llm` never falls back to `ground_truth.json`. `ingest_new` falls back to the reference only with no LLM and no cache, and the document is labelled "stored reference extraction, not a live AI run" in the log and the UI. |
| Same file twice (same name, same content) | Skipped, nothing added (`test_ingesting_the_same_document_twice_adds_nothing`). |
| Write queries from Ask the case | Refused by regex and by the read-only connection (`test_prompt_injection.py`). |

## Proposed P0 fixes (stage 2), each with tests

1. **A1** - refuse a document whose SHA-256 equals one already in the case (report it as a duplicate
   of that document). R10: a link counts a shared document only once per content hash. Test: copy of
   doc 18 under a new name changes no finding and no corroboration.
2. **A2** - on a changed document with the same id: remove the events only it sources, its relations
   and quarantine records, then write the new version; keep the old SHA-256 in a history property.
   Test: P2 leaves no stale event; findings recomputed.
3. **A3** - write `admissible: true` on `:Event` and on relations written from documents;
   `quarantine_unsupported` moves anything from a document without it; derived ON_SITE events inherit
   it from their sources. Test: P3 moves the probe event.
4. **A4** - payment id: always include currency; include the time when the statement states one;
   use a bank reference when both statements give it; normalise the day in one time zone. This
   changes payment ids, so the demo invariants (104 events, 16 findings) are re-checked and any change
   is explained. Tests: the seven transaction cases of the plan (P0.4).
5. **A5** (start) - money events: accounts and amount must be on the quoted line or its neighbours,
   and payer/payee must agree with the from/to account holders where the registry knows them;
   otherwise the fact is held back. Full field-level evidence spans (char offsets per field) are a
   larger schema change and are proposed after these.
6. **A6/A7** - strict = exact participant set with roles (extras fail); add F1, field-level accuracy
   and ambiguous-match counts; findings matched on rule + evidence event/document sets + subjects.

## Not covered by this audit

- Live Ollama run: no local Ollama on this machine; model runs so far were in GitHub Actions.
- IBM AMLSim / AML-Data: needs downloading external data (AML-Data is CDLA-Sharing-1.0); not started.
- Independent blind-labelled text benchmark: needs labels not produced with this case.
