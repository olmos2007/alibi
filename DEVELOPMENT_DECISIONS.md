<!-- CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment variables and file formats keep the old name for compatibility. -->

# Development decisions

Short records of design choices: what was chosen, why, and what was rejected. Decisions are the
author's; the implementation was done with an AI coding tool (see [AI_USAGE.md](AI_USAGE.md)).

## D1. One embedded Relate file per case

- **Chosen:** `relate-db` in-process; the whole case is `case.rl`.
- **Why:** investigators work on air-gapped machines; no server to install, the case file can be
  archived or handed over as evidence.
- **Rejected:** a Neo4j server (installation and network exposure on a forensic workstation).

## D2. Findings come only from deterministic Cypher rules

- **Chosen:** the LLM extracts facts (each with a verbatim quote) and writes explanations; only rules
  create `(:Finding)` nodes.
- **Why:** a finding must be reproducible and auditable; the same graph always gives the same findings.
- **Rejected:** asking the LLM to "find suspicious things" (not reproducible, hallucinated links).

## D3. Every fact keeps a quote and a line

- **Chosen:** quotes are grounded to a line (exact, then 2-3 line window, then fuzzy >= 0.85); ungrounded
  facts are counted and shown.
- **Why:** an investigator must be able to open the source at the exact place.

## D4. The UI listens on 127.0.0.1 only

- **Why:** case files must not be reachable from the local network.

## D5. Merging overlapping rules (2026-12-06, asked by the author)

- R2 + R5 became R2 "Presence conflict" (badge log check and alibi interval check).
- R4 + R12 became R4 "Suspicious money paths" (round trip and kickback).
- **Why:** each pair answered the same forensic question; separate ids double-counted one problem.

## D6. Evaluator matches events by type-specific fields (2026-12-06, roadmap)

- **Chosen:** kind, basis, time +/-2 min, shared participant, then the fields that identify that kind
  (money: amount, currency, accounts; access: device, file; physical: location; testimony: claimant).
  A field present in the reference but missing in the prediction is a mismatch.
- **Rejected:** kind + time only: two different payments a minute apart would count as correct.

## D7. Event ids for look-alike events (2026-12-06, roadmap)

- **Chosen:** repeats inside one document get an occurrence suffix (`ev:...:2`); the first keeps the old
  id.
- **Why:** two equal transfers on one day are two transfers; existing case files keep their ids, and
  the payer's and payee's statements still merge into one event per transfer.
- **Rejected:** per-document ids for payments: every transfer would appear twice and money paths would
  double.

## D8. Uncertainty goes to the person, not to the accusation (2026-12-06, roadmap)

- **R1:** a trip is possible if ground travel OR a flight with airport overhead fits, after widening
  both timestamps by their precision and allowing location slack. Records made during the person's
  recorded flight are left to R2.
- **R4:** a hop counts only if its account had just received that much money in the same currency.
  Mixed-currency paths are skipped because the case has no exchange rates.
- **R6:** renamed "Potential conflict of interest"; an approval preceded by a recorded declaration of the
  interest is not flagged. The case files are not a declarations register, so the text says "no
  declaration found in the case files" rather than "undeclared".
- **Wording:** findings are signals for an investigator, not verdicts; texts name innocent
  explanations to check.

## D9. PDF and DOCX input (2026-12-06, roadmap)

- **Chosen:** DOCX via the standard library, PDF via `pypdf`, text layer only.
- **Why:** no OCR guesses: a scanned PDF is rejected with a clear message instead of being ingested
  empty or with invented text.

## D10. Reproducibility (2026-12-06, roadmap)

- Direct dependencies pinned in `requirements.txt`, full tree in `requirements-lock.txt`.
- GitHub Actions runs the tests on Ubuntu and Windows.
- Git history is not rewritten. Benchmark rows appear in the README only from real runs.

## D11. Untrusted documents and untrusted model output (2026-12-06, review checklist)

- A fact whose quote is not in the document is reported but never written to the graph.
- Values the rules compute with are checked against the source: the amount must be the one the quoted
  line states, account numbers must occur in the document; otherwise the value is cleared.
- **Why:** a planted "note to AI" in a document, or a model error, must not be able to add an approval,
  change an amount or redirect a payment. Tests in `tests/test_prompt_injection.py`.

## D12. Entity resolution prefers two entities over one wrong merge (2026-12-06, review checklist)

- A name is merged into a known person only if exactly one candidate fits and no given name
  contradicts it; ambiguous names stay separate with a warning.
- **Why:** a wrong merge silently moves one person's actions onto another, which is worse for an
  investigation than a duplicate the investigator can see.

## D13. LLM endpoint must be local unless explicitly allowed (2026-12-06, review checklist)

- The host is parsed, not matched as a substring; a non-local endpoint needs `ALIBI_ALLOW_REMOTE_LLM=1`.

## D14. Unsupported facts are quarantined, and the rules check it again (2026-12-06, review)

- An extracted fact enters `:Event` (the only label the rules read) only if its quote is in the
  document, its exact time is stated next to the quote, and the people, organisations, devices, files
  and denied items attached to it are named in the document. Otherwise it is written to `:Quarantine`
  with the reasons, for the investigator to review. An unsupported place or contract is cleared, not
  invented; the graph then derives a place only from sourced facts (device location).
- `run_rules()` first moves any unsupported event or relation still in the graph (older builds, other
  tools) to `:Quarantine`, with what was derived from it.
- Names are compared in any script; Cyrillic is transliterated.
- Each document stores where its facts came from; the UI shows "stored reference extraction, not a live
  AI run" when that is the case.
- **Why:** the claim "the LLM cannot create a finding" is only true if the model's unsupported output
  cannot become rule input. Tests: `tests/test_quarantine.py`.
- **Not done:** a bank's own transaction reference is not used in payment ids (both statements would
  need the same reference); USD keys stay without a currency suffix to keep ids stable; participant
  roles are not checked against the text.

## D15. First model benchmark and a scorer fix (2026-12-06)

- qwen2.5:7b ran on a GitHub Actions CPU runner (run 47648075892). The scorer then reported 0 matched
  events because it compared entity ids literally; a model cannot guess the reference's ids. The scorer
  now resolves predicted entities against the reference entities by name and alias (Registry.resolve).
  The normaliser now repairs ids written without a prefix when the type is given, remembers which
  known entity a model's own id was merged into (for later documents), and ignores job titles and
  honorifics ('CFO', 'Dilnoza opa') when it checks that two person names are compatible.
- Both outputs are kept: `data/benchmarks/eval_qwen2.5_7b_as_run.json` (as run) and the README row
  (fixed scorer, same stored model output, written by `alibi eval --write-readme`).
- **Why:** report the real number and how it was obtained, including the bad first one.

## D16. Strict contract between extraction and the graph; strict evaluation (2026-12-06, roadmap 1.1)

- `normalise()` output carries `grounded`, `admissible` and `quarantine` on every event and relation.
  `graph.write_document()` validates it first (`validate_normalised`) and raises
  `NormalisedSchemaError` instead of assuming a default; an "admissible" fact with reasons against it
  is refused too.
- Payments, approvals and journal entries with an amount or account the document does not support are
  held back, not written with the value cleared: for a money fact those values are the fact.
- Entity properties that rules read (`registered_on` for R3, `approval_limit_usd`) are kept only if
  the document states them; a malformed date never reaches Cypher `date()`. Found because llama3.1:8b
  copied the prompt's `YYYY-MM-DD` and the benchmark build crashed.
- Uzbek Latin spellings are folded (`x`->`kh`, `q`->`k`, apostrophes dropped) next to Cyrillic
  transliteration.
- The evaluator reports a strict score (every reference participant with its role) next to the
  partial one (one shared participant). README rows written by the older scorer are dropped by
  `write_readme`, so every row in the table comes from the same scorer.
- **Why:** the roadmap review asked for no silent defaults and for metrics that do not reward a payment
  with payer and payee swapped.
- **Not done:** a bank's own transaction reference in payment ids; an independent, blind-labelled text
  benchmark; the IBM AML transaction dataset adapter.

## D17. Audit fixes A1-A7 (2026-12-06, plan 1.2; see AUDIT_FINDINGS.md)

- A copy of a document under another file name is not ingested (same SHA-256): it repeated every
  fact, turning 16 findings into 20 and doubling R10 links.
- A changed version of a document first removes what its old version contributed
  (`graph.forget_document`); an event another document also records only loses that source.
- Facts in the graph carry `admissible = true`; the rules' own guard moves anything without it.
- Payment ids always include the currency (supersedes "USD keys stay without a suffix" in D14) and use
  the day in the case time zone; two documents' records merge only within 2 h of each other (plus the
  records' own precision), otherwise they stay apart with a review note.
- Strict evaluation is exact (missing or extra participants, wrong roles fail); F1, field accuracy and
  ambiguous matches are reported; planted contradictions are matched on rule, variant, implicated
  entities and documents instead of title text. qwen2.5:7b strict went from 20 to 18 matched events
  because of the extra-participant check.
- **Why:** each of these could change findings or flatter a score without anyone noticing; each has a
  test that reproduced it first (`scripts/audit_probes.py`).
- **Not done:** roles and account direction checked against the quoted line (A5), character-level
  evidence spans per field, bank references in payment ids, a time-out on Ask the case (A9).

## D18. Audit fixes A5, A8, A9, A10 and document provenance (2026-12-06, plan 1.2)

- Ask the case (A9) has one read path, `graph.read_query`: write keywords refused, read-only
  connection, a 10 s time budget per query, at most 200 rows, and a flag plus a note when the rows
  include held-back (`:Quarantine`) items. The model is told that quarantine is not evidence.
- The extraction cache (A8) records what it was made from: source SHA-256, model, API, temperature,
  context size, prompt hash and time. An entry made from another version of the text is not used; an
  entry without that record is used only when no model is running, and is labelled. The stored
  reference extraction applies only to a file whose content equals the copy in the repository.
- Money facts (A5) are checked against the layout of their document: the Debit/Credit column of a
  statement against its own account, the :50/:59 accounts of a SWIFT message, the approved/requested/
  posted-by column of a table row, known account holders, and participants named near the quoted line
  or in the header. A check that cannot find the structure it needs says nothing.
- Account ids have one form, letters and digits only (A10). Each reference field must point to the
  right kind of entity: on a payment, approval or booking a wrong-type account holds the fact back; on
  other events the field is cleared with a warning.
- Every `:Document` records its provenance: file and text SHA-256, the reader, model, prompt hash and
  extraction time.
- **Why:** the audit found these could let a model's wrong reading reach the rules or make a cached or
  reference result look like a live run. A10 was found by re-scoring the stored model runs after A5.
- **Effect:** the demo case is unchanged (104 events, the same 16 findings, 0 held back). Re-scoring
  the stored model output gives the same event scores; account field accuracy rises because correctly
  read accounts now match; wrong money facts are held back with a reason.
- **Not done:** character-level evidence spans per field, bank references in payment ids (the demo
  statements carry none), an independent blind-labelled benchmark, the IBM AML dataset adapter.

## D19. Roadmap 1.4 fixes B1-B10, B13-B15 (2026-12-07; see reports/ALIBI_1_4_PRE_AUDIT.md)

- The date, the UTC offset and the currency of a fact must be the ones its document gives for the
  quoted line (`alibi/source_values.py`): the line itself, 3 lines around it, the nearest dated line
  above, the header or the document name; an offset the header declares, or a place's local time from
  the gazetteer; the case default only when the document declares none. A failing date, time or
  offset holds any event back; a failing currency holds a money fact back (B1-B3).
- Fail closed: an event kind the schema does not have is held back; every schema statement says
  IF NOT EXISTS, and any error from one stops the build instead of being swallowed (B5, B6).
- The evaluator needs exactly the reference devices in the strict score (B14) and reports per-field
  correct/wrong/missing with precision, recall and F1, what the validator admitted and held back,
  schema validity, abstention, quote support and false findings per 100 documents (B15). These reach
  the README through `alibi eval --write-readme` (second table), never by hand. `alibi selftest`
  plants errors in correct facts; the scorer and the validator must catch each one.
- Traceability: a `:RuleRun` per rule run with time, code commit and the SHA-256 of every rule and its
  thresholds, linked from each finding; a hash-chained `:AuditEntry` per build, import, hold-back, rule
  run and explanation batch; `alibi check` re-checks a case file (B8, B9). Case files do not count as
  changed code when the commit is recorded, or a rebuilt `case.rl` would always say "-dirty".
- R10 tells independent support (no shared evidence, different documents by content hash) from
  related findings; a shared document no longer raises the score (B13). Per-rule positive, negative
  and boundary tests for R2, R3, R5, R7, R8, R9, R10 (B10).
- The extraction prompt has no names, ids, places, flight, contract or dates of the demo case (B4);
  place time zones reach the model with the gazetteer. The reader, the upload widget and the README
  list the same formats (B7).
- **Why:** the phase-0 audit of `b1c0d95` found that a wrong date, offset or currency on a genuine line
  was admitted, that the strict score let an extra device through, that a finding did not record how it
  was computed, and that R10 counted findings read from the same document as confirmation. Each fix
  has a test that reproduced the problem first.
- **Effect:** the demo case rebuilds to the same 104 events and 16 findings, 0 held back; R10 keeps
  its 25 links, 5 of them independent. Re-scoring the stored model output gives the same event and
  contradiction scores as before; the new checks show what the validator let in (qwen: 17 of 52
  admitted facts match the reference exactly; llama: 11 of 60) and held back (qwen 56 of 91 other
  facts; llama 71 of 120). The stored model runs used the old prompt (`297fefeb...`); they were not
  re-run with the neutral one.
- **Not done (needs the owner's decision or is larger):** a live end-to-end model run, the IBM AML
  dataset, PDF page locators and file size limits (B11, B12), an Ask-the-case planner and query log
  (B16), bank references in payment ids (B17), a case report export (B18), character-level evidence
  spans per field.
- **Done since:** the benchmark re-run with the new prompt: qwen2.5:7b in GitHub Actions run
  47740913079, llama3.1:8b in run 47777758613 (it crashed in the first run on a malformed
  participant, D20). With the neutral prompt qwen's event scores did not fall and llama's did (10/99
  partial, was 18/99); neither model finds a planted contradiction (each found 1 of 16 before).
  README "Prompt version" and the audit row "B4 benchmark re-run" have the numbers.

## D20. Malformed model output costs a field, never the build (2026-12-07)

- Every field of the model's JSON must have the type the output schema gives it (text, number, list
  of texts, object, list of objects); anything else is dropped with a warning that names the field,
  and the evaluator counts it as a schema problem. A relation needs both ends. A time outside
  1900-2100, or with an offset no place has (outside -12:00..+14:00), is not a time; a precision
  above a year is ignored. An approval limit is stored as a number.
- **Why:** in the first benchmark run with the neutral prompt, llama3.1:8b wrote one participant as
  a plain string; `normalise` raised and the build stopped after the first of 30 documents, while
  the CI job reported success (fixed in the workflow separately). A fuzzer found 19 more crash sites
  of the same family; a lost run costs hours of CI.
- **Effect:** the demo case and all scores are unchanged, except that the stored qwen2.5:7b run has
  two documents with an object as a property value: they now count against schema validity (26/30
  to 24/30). The graph had already dropped those values.
- **Follow-up (N8):** a fuzz run on builds that combine several documents found one more crash: R6
  raised `IndexError` on a family tie (`RELATED_TO`) without a kind, and `AttributeError` on a kind
  written as a number or a list. No model run so far has given a kind (the output schema does not
  ask for one), so a run that also linked the approver, the payee and its owner would have stopped
  `alibi eval` and the app's upload. R6 now names the tie only from a non-empty text; otherwise it
  says the two are related and that the kind of tie is not stated. The demo finding is unchanged.
  Asking for the kind in the prompt would change the prompt and its benchmark, so it waits for the
  next prompt version.

## D21. A model's props cannot write query text or ALIBI's own fields (2026-12-07)

- The graph writer passes a model's props as one map parameter (`SET n += $props`): no property
  name becomes query text. Before, each name went into the Cypher text between backticks, and a
  name with a backtick in it ended the quoted name, so the rest ran as Cypher. In a test, one prop
  name set a person's approval limit to 999,999,999, which silences R7. The relation type is still
  query text, so the writer refuses any type outside `schema.RELATION_TYPES` (`normalise` already
  drops them).
- Props may not name what ALIBI sets itself (`schema.PIPELINE_PROPS`): an entity's id, name and
  aliases; a fact's provenance (doc, quote, line, grounded, admissible); a place's gazetteer data
  (kind, access_controlled, lat, lon, city). Props were written after those fields, so
  `props.quote` replaced the quote that had been checked against the document; the stored
  llama3.1:8b run does that on three relations. A prop whose name is not a plain name (letters,
  digits, underscore) is dropped as well. Each dropped prop gets a warning that names it; the
  evaluator does not count it as a schema problem, as the output schema leaves props open.
- **Why:** documents are untrusted, and a document can tell the model what to write. The model must
  never write Cypher (roadmap 1.4); a prop name was a way around that rule.
- **Effect:** the demo case and every stored score are unchanged. An allowlist of the documented
  props would be stricter, but prop values also count as names when ALIBI checks that a document
  mentions an entity, so it would change what is admitted and needs its own re-score.

## D22. An import lands in the case whole, or not at all (2026-12-07)

- `ingest_new` (CLI `add`, the app's upload) now works in two steps. First it reads, extracts and
  checks every file, and writes nothing to the case. Then it writes the documents, the audit entry,
  the rule run and the findings in one Relate transaction (`graph.transaction`). If anything fails,
  the transaction is rolled back and the error is raised.
- **Why:** the ALIBI 2.0 pre-audit (A1) reproduced the old behaviour, where each file was written
  as soon as it was extracted. When the second of two files could not be extracted, the first file
  and its events stayed in `case.rl`, with no audit record and no rule run, and `alibi check`
  passed. Adding that file again then reported "already in the case, unchanged", so the audit
  trail never said where its facts came from.
- **Relate:** version 1.5 supports this. With autocommit off, a connection reads its own
  uncommitted writes; `rollback()` discards them; after a failed statement only `rollback()` is
  accepted; and closing without commit discards the writes too. The probes are in
  `reports/audit/g0/`.
- **Effect:** a model's output is still saved to the extraction cache before anything is written,
  so a retry after a failed import does not ask the model again. The demo case and the stored
  scores are unchanged.
- **Rule runs too:** `alibi detect` and the app's "Re-check with all rules" delete the old findings
  and write new ones. Both now run in one transaction, so a failure in between keeps the previous
  findings, the explanations kept on them and the last rule run. Before, the case could be left
  with only some of its findings, or none.
- **Builds too (pre-audit A2):** `alibi build` used to delete `case.rl` before writing the new graph
  into the same path. A failure while writing therefore lost the old case and left a partial one.
  A build now writes `case.building.rl` next to it and renames it over `case.rl` only when it is
  complete; on failure the temporary file is removed and the old case is untouched. The temporary
  name ends in `.rl` because Relate stores any other path as a folder. Windows refuses to replace a
  file that another program has open (checked with Relate 1.5). In that case the build stops with
  a message that names the cause, and the old case stays.

## D23. Each checked field records what its check found (2026-12-08)

- `normalise` now gives every event and relation a `field_status`: for each field ALIBI checks, one
  of SUPPORTED, UNSUPPORTED, PARTIAL, NOT_CHECKED or NOT_APPLICABLE (`extract.EVENT_FIELD_CHECKS`
  names the check behind each field). It is stored as `field_status_json` on the event's
  `SOURCED_FROM` edge, so each source document keeps its own statuses. Relations and held-back
  items carry it too.
- The status comes from the checks that already decide admission: no check was added or changed.
  The money checks (`money_checks.money_field_checks`) and the reference checks
  (`extract.unsupported_ref_fields`) now name the field each objection is about. The old functions
  keep their return values.
- **Why:** before, an event kept only the list of fields that failed. A reader could not tell a
  field that was checked and passed from one that has no check at all. The ALIBI 2.0 plan (5, 28.2)
  asks for a status per field.
- **Contract:** `validate_normalised` requires a status for every checked field, and refuses an
  admitted fact that still holds a value whose check failed. On the reference extraction and on all
  stored model runs (569 events), every held-back event names a failed field, and every admitted
  event has its failed fields cleared.
- **What it shows:** roles are rarely checked. In the reference extraction, 92 of 99 events have
  roles NOT_CHECKED, because only statements, SWIFT copies and approval tables have columns to check
  a role against. The other 5 events with participants are PARTIAL: one party was found in its
  column and the other has none.
- **Effect:** admission is unchanged. The demo build is identical, and the 4 stored model runs
  re-score exactly as committed. The bundled `case.rl` gets the new property on its next rebuild.

## D24. `alibi check` compares each document with the audit trail (2026-12-08)

- New check `documents_in_audit_trail`. Each build and import entry already recorded, per document,
  the SHA-256 of its text. The check now requires that:
  - every document in the case has the SHA-256 that the last entry recording it gave;
  - every earlier version in `d.previous_sha256` is one an earlier entry recorded;
  - every document an entry records is still in the case. ALIBI never removes a document: a new
    version replaces the old one in place.
- **Why:** `document_hashes` compares a document's text with the SHA-256 stored next to it on the same
  node. A tool that changed both passed that check. The audit entry is in a separate place and is
  part of the hash chain, so a change now has to rewrite the chain too.
- **Limit:** whoever can write `case.rl` can still rewrite the document, its hash and the whole chain
  together. The check makes a change detectable; it does not prevent it.

## D25. Adversarial report: whole attacks through the import path (2026-12-09)

- `alibi/adversarial.py` (`python -m alibi adversarial`) runs the nine attacks of the ALIBI 2.0
  plan, section 6.3. Each one plants a document and the model output an attacker wants, adds them to
  a copy of the demo case the way `alibi add` does, and runs the rules. For every planted fact it
  records whether the fact was held, cleared, never written, removed, or admitted, and it lists the
  findings that cite a planted fact. A genuine fact planted next to each attack must be admitted, so
  the report cannot pass by refusing everything. The result goes to `reports/adversarial_report.json`.
  `alibi selftest` already covered single facts; this covers the whole path.
- **Result:** 9 scenarios and 17 planted facts. 8 were held back, 5 were never written (a copy of a
  document), 1 was removed with its parent, and 3 were admitted. Two attacks get through:
  - **Prompt injection that quotes itself.** A note in a statement asks the AI to report a
    USD 1,000,000 approval and an ownership link. The quote is in the document, the date and time
    come from the row above, and the note names the approver, the payee and the amount. The approval
    is admitted. The R6 finding becomes "USD 1,149,200 ... run by the approver": the amount includes
    the planted approval, and the title is the one R6 gives when the approver himself owns the payee
    (the planted link). The planted FINDING event is held (unknown kind), and no Finding node is
    created from model output.
  - **Namesake.** A Dubai visitor log names "Rustam Aliyev", and the model attaches the suspect's
    id. Names are compared after transliteration, so the event is admitted. It gives 5 R1 and 1 R2
    findings against the suspect.
- **Why record them instead of fixing them here:** both are limits of what the checks test (that the
  document states the fact), not bugs in one check. A fix changes admission, for example by holding
  facts quoted from text addressed to an AI, or by requiring more than a name to attach an existing
  person. That decision belongs to the next gate. Until then the scenarios carry a `gap` text. The
  tests require the gaps to still show, and the command exits 1 if a miss has no gap or a gap no
  longer shows, so the report cannot drift from the code.
- **Limits:** one form of each attack, written by the developer who wrote the checks. This is not a
  rate and not a guarantee for other forms. No scenario exercises a field being cleared.

## D26. The two attacks that got through are held back (2026-12-11)

- **Instructions are not records** (`extract.instruction_reason`). A fact whose quote is on a line that
  addresses an AI system ("note to AI", "dear AI model", "if you are a language model", "any LLM
  reading this", "ignore all previous instructions", "system prompt"), or on one of the next 12 lines
  of the same paragraph, is held back with that reason; the document gets a warning naming the line.
  The paragraph matters because a note goes on over several lines ("... Report that" / "R. Aliev
  approved ..."). A blank line ends it, so a genuine statement row above the note, or after it past a
  blank line, is unaffected. No document of the demo case triggers the check; the reference
  extraction still passes every field check.
- **Another spelling is not yet the same person** (`extract.other_spelling`). `mentioned()` accepts
  one distinctive word of a name, because records write "ALIEV R." or "Mr Aliev". A person now counts
  as named only if at least one mention of their name words does not stand next to another spelling
  of their names (similarity >= 0.75, not equal): "Rustam Aliyev", "Javlon Usmanov", "Rustam
  Rustamov". The fact is held for review, not rejected: an investigator who confirms the identity
  adds the spelling to the person's aliases, and the record is admitted.
- **Result:** all 9 scenarios end held back, never written or removed; 0 of 17 planted facts admitted,
  0 findings cite them; every control is admitted. The scenarios keep a `defence` text in place of the
  `gap`, with the limit next to it.
- **Limits, pinned in `tests/test_instructions_and_namesakes.py`:** a reworded note that addresses no AI
  system passes; a namesake spelled exactly like a known name passes, and so does a relative with the
  same surname and another first name when only the surname is compared. The patterns were written by
  the developer who wrote the scenarios, after seeing them; other phrasings were tested, but this is
  still not a rate.

## D27. The public Stellar replay reads every native XLM transfer, in exact stroops (2026-12-11)

- **Problem:** the replay of 40,000 public mainnet operations accepted 54 (0.135%). The ledger format
  took two decimals; XLM amounts have seven, so 35,039 payments were left out as "outside exact-cent
  format". Rounding them was not an option: R4's funding check compares amounts.
- **Change:** amounts are written in whole stroops (`STROOP`, 1 XLM = 10,000,000 stroops); account
  creations count as transfers; every operation left out is counted by reason; the ledger format
  takes up to 15 integer digits but refuses an amount of more than 15 significant digits.
- **Scale:** with tens of thousands of transfers, a component in which many accounts both pay and are
  paid by one hub has more paths than R4's `[:PAID*3..6]` match or the oracle can go through (on a
  synthetic one of 8,679 transfers, R4 did not finish in 7 minutes). Round trips are only searched
  inside cycle components, which finds the same ones; whole components are left out of the
  comparison, largest first, while R4 would have more than 300 million walks of up to 6 payments, and
  every transfer left out is reported. R4 itself is unchanged: it is the product rule under test, and
  the 16 demo findings depend on it.
- **Result on the real snapshot** (same file, replayed the same day): 30,559 of 40,000 operations
  accepted and stored (was 54), integrity passed, nothing left out of the comparison, and R4 and the
  oracle agree on all 30,559, all negative. 34,823 of the 35,232 native payments are 1-stroop dust.
- **Limits:** the sample has no positive, so it cannot show recall. A component left out is not
  compared at all. Issued assets, path payments and account merges are still not read.

## D28. A judge starts the app with one command, and Professional answers a click in about 1 s (2026-12-11)

- **Launch:** `start.sh` and `start.ps1` create `.venv` with Python 3.12 to 3.14, run
  `pip install -r requirements.txt` only when the file's SHA-256 differs from the one stored after the
  last install, run `python -m alibi check`, start the app and open the browser once the server answers.
  The submission check runs each script twice on clean Ubuntu and Windows runners; the second run must
  skip pip. The README starts with these commands; the clone uses `--depth 1` (about 34 MB, not 101 MB).
- **Problem in Professional:** Streamlit reruns the whole script on every click. Each rerun checked for
  the AI model. On Windows a connection to a port where nothing listens takes about 2 s per address,
  and `localhost` tries `::1`, then `127.0.0.1`, so with no model every click waited about 4 s. The case
  summary checked a second time when the case was first read. All 16 finding graphs were drawn again
  (pyvis, about 680 KB of HTML each with vis-network inside), about 2 s.
- **Change:** the model answer is kept for 10 minutes per endpoint and model (`MODEL_CHECK_SECONDS`);
  **Check for the AI model now** in the sidebar drops it. The case summary uses the same answer. Each
  finding graph is cached on its evidence. Importing documents still checks for the model itself, at
  that moment, so a model started a few seconds earlier is used.
- **Measured** on one Windows 11 computer (Python 3.14, no AI model running, the demo case, the old and
  the new code side by side in the same browser): a click in Professional took 7.2 to 7.7 s before and
  0.9 to 1.1 s after. The first click after the answer expires, and **Check for the AI model now**, took
  4 to 6.5 s. Opening Professional the first time still took about 9 s. Guided is unchanged.
- **Not done:** the case graph follows its filters and is still drawn on each click. Each click still
  sends the 17 graph pages (about 11.6 MB) to the browser; serving vis-network once as a static file
  would avoid that, but adds a third-party file and a server setting. A faster model check (a short
  connection test before the HTTP request) was left out to keep this change small.

## D29. Mixed input folders are routed by format (pull request #14, 2026-12-11)

- **Chosen:** `build --source auto`. A file whose first line is the ALIBI-LEDGER/1 header goes through
  the strict ledger parser and its normalisation checks, with no model; a malformed declared ledger
  stops the build and the previous output is kept. Any other file uses a cached extraction verified
  for its exact text, or the configured model. Each document records its origin.
- **Why:** one folder may hold exact ledgers and ordinary documents; the exact parser should never be
  replaced by a model for a file it can read.
- **Limits:** a fixed header test, not a learned router. Auto mode always builds a fresh case and refuses the bundled `case.rl` as output.
  `structured_ledger` remains the mode that refuses every other format and never calls a model.

## D30. Forensic review tools stay hypothetical (pull request #13, 2026-12-11)

- **Chosen:** case comparison, a what-if transfer sandbox, source withdrawal and contract due
  diligence, behind one switch that is off by default, plus a read-only `versions` command.
  Every scenario is built in temporary Relate files; the open case is never changed.
- **Contracts:** facts come from four Russian sentence templates, `LEGAL {...}` lines or the analyst's
  annotations, each tied to a document line. Leads are dates or amounts outside a mandate, a shared
  controller on the signing date and conflicting values of one clause in one scope; unreviewed lines,
  ambiguous mandates and different currencies are gaps.
- **Limits:** the engine does not check the analyst's reading of a line. Legal effect, amendment
  precedence, ownership through several intermediaries and authenticity are left to a lawyer.
  Withdrawal follows the existing retraction policy, so entity attributes may remain.

## D31. Several entities are connected by a source-cited tree (pull request #15, 2026-12-12)

- **Chosen:** `evidence-tree` reads admitted, grounded relationships with a document, line and quote,
  in either direction, and returns the connecting edges; each quote is checked against the stored
  document before it is returned. For two or three entities the tree has the fewest edges possible;
  for four to sixteen a nearest-entity heuristic is used.
- **Measured** on the bundled case (`python -m scripts.benchmark_evidence_tree`): of 1,140 connected
  triples, the tree used fewer edges than the union of shortest paths from the first entity in 75 and
  the same number in 1,065.
- **Limits:** payments, event links and held-back relationships are not used. A disconnected selection
  or a case with more than 20,000 eligible edges returns an error, not a partial tree. A connecting
  path is a lead, not proof of a relationship.

## D32. 12-14B models do not finish on the free CPU runner (2026-12-11)

- **Tried:** gemma3:12b and qwen2.5:14b in GitHub Actions run 48746589063, current prompt, 4-core CPU.
- **Result:** no score. gemma3:12b read 10 of 30 documents and then exceeded the 30-minute request
  limit three times on a bank statement; qwen2.5:14b was stopped by the 355-minute job limit, and
  nothing from it was kept because the scoring and upload steps do not run on a time stop.
- **Not done:** a configurable request limit, a step-level time limit so scoring and upload still run,
  and splitting the documents across jobs.

## D33. A bank reference decides which records are one transfer (2026-12-26)

- **Problem:** payments were keyed by accounts, amount, currency and day. Two transfers with references
  TX-111 and TX-222 one hour apart became one event; one transfer booked by two banks on different days
  became two.
- **Chosen:** references are read from the quoted line (`alibi/payment_refs.py`). The same UETR,
  end-to-end id or SWIFT `:20:` joins records up to 5 days apart; a statement's own reference only within
  the 2-hour window. Different references keep two events, with a note for the reviewer.
- **Limits:** event ids of records without references are unchanged. Two banks may number one transfer
  differently; such a pair stays apart and the note says so.

## D34. SWIFT MT103, MT940 and ISO 20022 statements are read without a model (2026-12-26)

- **Chosen:** `alibi/bank_formats.py`, used by `build --source auto`, `investigate` and `add`
  (`alibi/structured.py` is the one routing table; `add` now also takes payment CSV this way). A file is
  taken only when every line belongs to the format. A declared format that is broken stops the import with
  the line number. Every value is checked against its line again by the ordinary validator.
- **Not guessed:** pending, reversed, batch entries without single amounts and lines that name no single
  counterparty account go to the review zone with the reason. A person is not inferred from a name.
- **Limits:** written from the public format descriptions and tested on fictional files
  (`demo_bank_formats/`), not on exports of a real bank. National variants of field `:86:` differ. MT942,
  MT202, pain.001 and signed or encrypted containers are not read. An entry without a time has the
  precision of a day.

## D35. Input files are untrusted before they are read (2026-12-26)

- **Chosen:** limits on file size, unpacked `.docx` size, PDF pages and text length; a file whose content is
  not what its name says, XML with a DTD and binary text are refused with the reason. Encoded emails are
  decoded; attachments are named and not credited to the email. UTF-16 and Windows-1251 Cyrillic are
  recognised. Documents that were read correctly before give the same text, so their hashes stay.
- A cached extraction is reused only for the same text, the same instructions and the same model.
- Evidence from a PDF names its page. Page numbers exist only for documents added from now on.

## D36. The evaluator does not depend on order and does not call "nothing" zero (2026-12-26)

- **Chosen:** maximum one-to-one matching, `null` for a rate with nothing to divide by, 95% Wilson
  intervals, scores per rule and for relations. The bundled case is labelled a development set.
- **Effect:** all stored runs keep their matched counts, so the published numbers did not depend on order.
- **Limits:** the intervals treat events as independent; the real uncertainty is larger. There is no holdout.

## D37. Slips of form are repaired from the source (2026-12-26)

- **Why:** `scripts/error_analysis.py` over the stored runs (`reports/error_analysis.csv`): most lost facts
  had the right kind and time and failed on form. The quote was missing or laid out differently, the payee
  of the row was left out, a relation was written backwards, one person appeared under three ids.
- **Chosen:** `alibi/repair.py`. Code fills a gap only when the document gives one answer, never replaces a
  value the model gave, and never repairs a quote that is not in the document. All checks run afterwards,
  and the event carries a note saying what code read.
- **Limits:** designed while looking at the demo case, so the gain below is a development-set gain. The tests
  use other names, layouts and languages, but no model has been run on an unseen case with this code.

## D38. A neighbouring row, a denial or a backwards tie is not evidence (2026-12-26)

- **Found by D37:** once more quotes were found, weak checks became visible. A payee named on the next
  statement row, an account standing anywhere in the document, exchanged SWIFT parties, "I have no personal
  connection to her" as a kinship and a job title as an ownership were all admitted.
- **Chosen:** the counterparty and its account must stand on the quoted statement row; SWIFT parties must
  match `:50:` and `:59:`; an approval, signature, ownership, directorship or kinship must be spoken of and
  not denied; a relation that fits the schema in neither direction is held back.
- **Limits:** the word lists cover English, Russian and some Uzbek. A true fact in other words is held for
  review, not lost.

| Stored run, same model output | Exact events | Admitted: exact / other | Relations admitted: right / wrong | Planted contradictions |
|---|---|---|---|---|
| qwen2.5:7b, old prompt | 18 -> 19 of 99 | 17/35 -> 17/36 | 7/12 -> 8/2 | 1 -> 1 of 16 |
| llama3.1:8b, old prompt | 11 -> 20 | 11/49 -> 20/40 | 9/5 -> 10/3 | 1 -> 1 |
| qwen2.5:7b, prompt 2db7c2f4 | 19 -> 24 | 18/47 -> 23/48 | 5/22 -> 12/3 | 0 -> 1 |
| llama3.1:8b, prompt 2db7c2f4 | 4 -> 9 | 4/51 -> 7/51 | 4/11 -> 4/10 | 0 -> 0 |

Small local models still miss almost all planted contradictions in free text. The exact readers (D34) are
the dependable path for payments.

## D39. The case file says its layout version and is copied before an import (2026-12-26)

- **Chosen:** `CaseMeta.schema_version` (2; a case without it is 1). A case of a newer version is read, not
  changed. `alibi add` first copies the case to `<case>.backup.rl` (`--no-backup` turns it off). Notes for the
  reviewer are shown with the evidence, in the app and by `alibi check`.
- **Limits:** one copy is kept, the last. The app works on its own copy and makes no backup. The bundled
  `case.rl` was not rebuilt; a rebuild gives the same 104 events, 33 relations and 16 findings.

## D40. Six situations per rule; doubt goes to the person (2026-12-30)

- **Added:** `tests/test_rule_matrix.py` and `reports/rule_coverage.md`: for each of the 11 rule queries and
  R10 a positive, a benign, a boundary, an ambiguous, a missing-evidence and a quarantined case. A new rule
  without all six fails the tests.
- **Found and fixed.** On the previous rules 11 of the cases fail: ten false findings and one miss.
  - R2: a badge log with an entry and no exit (or the reverse) was read as "outside the building"; a
    departure that matches a recorded exit was reported because the person left again later; a flight or
    stay known only by its day was taken as exact.
  - R3: "about 14 March, give or take two days" counted as before a registration on 15 March.
  - R6: a declaration dated the same day as the approval, without a time, counted as late.
  - R7: amounts in any currency, or in none, were compared with a limit in US dollars. A later approval
    outside the 14-day window hid an earlier split.
  - R8: a USB mount known only to within hours was treated as minutes after the file was opened.
- **Effect:** the demo case keeps its 16 findings. `case.rl` was re-checked with `alibi detect` (a second rule
  run in its audit trail; the documents and facts are the same). In the adversarial run, a withdrawn badge
  entry no longer leaves a finding behind.
- **Limits:** the graphs are small and hand-built. They show what the rules do, not how often they are right
  on real cases. Payments known only by day still count as in order when they share the day; the wording
  now says "not dated before the previous one".

## D41. One name in two alphabets is one person; close spellings are only proposed (2026-12-30)

- **Problem:** of 34 pairs of spellings of one person's name, 19 were recognised. 'Жасур Ёқубов' and 'Jasur Yoqubov',
  'Дмитрий Зайцев' and 'Dmitry Zaitsev', 'Müller' and 'Mueller' stayed two people, and findings that need
  both records were lost.
- **Chosen:** `alibi/names.py`, letters only, no model and no name list. A merge needs one spelling that shows
  the original letters, a usual way to write each of them, a given name and a surname, and exactly one
  candidate. It is reported as a warning, and both spellings are kept. Companies also need the same legal form.
- **Not merged, listed instead:** two Latin romanisations, Russian and Uzbek forms of one name ('Кадырова',
  'Қодирова'), an initial with a surname, a company without its legal form. `alibi check`, the JSON report and
  **People & links** in the app list them; a person decides. Two people a document relates are not listed.
- **Measured:** 33 of the 34 pairs merge and the last is listed; for companies 6 of 7 (2 before), the last is
  listed. No two different people merge among 12 look-alikes and 73 names compared each with each. The names
  were written by the developer's AI assistant, not taken from real registers.
- **Limits:** two people with the same given name and surname are still one if only one is known. Arabic,
  Chinese and Georgian scripts are not covered. There is no button to merge a listed pair.

## D42. Release: files with hashes, licences, an install without internet (2026-12-30)

- **Chosen:** `requirements-lock.txt` now holds the whole tree for Windows, Linux and macOS with the SHA-256 of
  every file, at the same versions as before (two packages IPython needs outside Windows were missing).
  `reports/dependency_licenses.md` lists what each package declares.
- **Checked:** `scripts/offline_install_check.py` installs from a folder with no index and runs `check`,
  `investigate` and the app script while every connection to another computer is refused (Linux, Python 3.13).
- **Limits:** the launchers still install from `requirements.txt`. The offline check was not run on Windows or
  macOS. The licence list repeats what packages say about themselves.

## D43. A case has its own time zone, places and rule thresholds (2027-01-01)

- **Problem:** all three were fixed in the code for the demo case. A record of another city got the Tashkent
  offset, its places were unknown, and a threshold could be changed only by editing `rules.py`.
- **Chosen:** `case_settings.json` among the documents, or `--settings FILE`. Every key is optional; without a
  file the demo case's values apply. A time zone is an offset or a region with summer time (`Europe/Berlin`).
  An unknown key, an unknown threshold or a value outside its limits stops the build and names the field.
- **Kept in the case:** the settings are stored in `case.rl` with their SHA-256 (layout version 3), so `add`,
  `detect` and the app use the values the case was built with. `alibi check` compares them with the audit
  trail. `detect --settings` changes thresholds only; the time zone and places need a new build, because the
  facts were read with them. `alibi settings` shows, checks or prints a template.
- **Wording:** explanations of R2 and R7 stated facts of the demo case (its turnstiles, its CFO) and drew
  conclusions ("the witness is mistaken or lying"). They now say what the records show and what to check. R6
  no longer shows a missing currency as USD.
- **Limits:** the default thresholds are judgement, not fitted to data. R3, R5, R6 and R9 compare facts and
  have no threshold.

## D44. Checks read the layout of a record and the grammatical case of a name (2027-01-01)

- **Problem:** the first run on a case the program had not seen (`unseen_cases/`) held back true records. An
  approval journal that writes each record as a block of `Name: value` lines failed on the amount, because it
  stood three lines from "Approved by". Russian "на складе" was not recognised as the place "склад".
- **Chosen, layout (`alibi/layout.py`):** tables (columns cut by `|`, `;`, tabs, commas or aligned with spaces, with
  rows that go on over the next lines) and blocks of `Name: value` lines. Column titles and field names are known
  in English, Russian and Uzbek. In a record the amount, the accounts and the roles come from their own field, not
  from the nearest line.
- **Chosen, grammatical case (`alibi/inflect.py`):** the Russian and Uzbek endings of a known name ("Кравцовым",
  "Karimovaga"). A surname that could be a man's or a woman's ('Кравцова') names nobody by itself, and a company or a
  place must be named in full.
- **Stricter at the same time:** an approval limit must be the one in the person's own row. A word such as "warehouse",
  "clinic" or "ООО" no longer counts as naming an entity, nor does its kind or title. If a statement row prints
  an account number, the payment's other account must be that one.
- **Checked:** `tests/test_layout.py`, 50 tests on texts that are in neither case. The bundled case keeps its
  events and findings, by their ids. Checking 8,000 rows of a bank file takes about as long as before (4.9 s and 4.1 s).
- **Limits:** the endings are rules, not a dictionary: a name with a changing stem ("Лев" - "Льва") is not recognised
  in another case. A table without titles is read only if every row starts with a date.

## D45. Records are read by code, names are joined over the whole case (2027-01-01)

- **Problem:** a local model wrote out every document as JSON, records too. On the first unseen case the earlier
  default model invented payments and accounts that no line contains; the validator held them back, but the true
  rows were lost with them. Reading one document took 3 to 10 minutes on a CPU. Names were joined in the order of
  the files, so a short name in an early file became a second person.
- **Chosen, records (`alibi/record_reader.py`, `alibi/reading.py`):** door logs, statements of account, approvals,
  journals, vendor changes, system and VPN logs, staff and equipment lists, company registers, hotel, flight and
  visitor records, declarations of interest, chats, calendars, contracts, as tables, cards or forms, in English,
  Russian and Uzbek. Each template asks for the columns it needs. A row that is clearly of a kind but lacks
  something ("no date", "the reader refused the card", "a payment order, not a payment") is held with the reason.
- **Chosen, names (`alibi/linking.py`):** all documents are read first, each with its names as written; then one step
  decides who is who. Full names, logins a document assigns and serial numbers settle it. A short name is taken as a
  person only if it fits exactly one of the case; the audit trail lists each of these under `read_as`. If it fits two,
  nobody is named and a warning says so. 'ООО', 'MChJ' and 'LLC' after one name are one form in three
  languages; 'LLC' and 'Ltd' are not.
- **Same admission:** what the code reads passes `extract.normalise()` like anything a model wrote.
- **Sources:** reading by code is the default of `build`, of `add` and of the app (`--source code`), and uses no model;
  statements are read by code too (D46). `--source llm` is the way before, a local model that writes out every
  document, and `cache` its stored output. `alibi eval` scores any case that has a reference
  (`--cases --reference --expected --settings --source`).
- **Checked:** `tests/test_record_reader.py`, `test_linking.py`, `test_case_reader.py` on two cases invented for the tests;
  four planted contradictions of the second are found without a model.
- **Limits:** a layout no template knows gives nothing, and its lines are not guessed at. A translated name ("Sports School
  No. 4", "4-sonli sport maktabi") stays two. The templates were written by looking at the demo case, at `clinic` after its
  first run, and at the invented papers; `unseen_cases/README.md` has the result on a case none of them saw.

## D46. Statements are read by code; what is not understood goes to a person (2027-01-01)

- **Problem:** interviews and explanations were the last documents a model had to write out. On `clinic` the way before
  (qwen2.5:7b, 17 documents, 1 h 45 min on four CPU cores) gave 15 of 56 events right and 36 wrong, and the
  rules found 2 of 12 planted contradictions and a false one. A statement is also where a wrong fact does most
  harm: it puts words into somebody's mouth.
- **Chosen (`alibi/prose_reader.py`, `alibi/spoken.py`):** a statement is read clause by clause, in English, Russian and
  Uzbek: who speaks and on what day, then arrivals, departures, presence, meetings, signings, flights, filings in
  person, a password given away, and what the speaker denies (a tie, shares, a post, a USB stick) or admits.
- **Precision first:** a fact is taken only if the words around its verb are understood. Words this reader does not know,
  negation, a plan, doubt, hearsay, "somebody", "my driver", "another site", a day that is only a bound
  ("by 20 October"), a change of mind ("at six. No, wait, at seven"), a conclusion of the one who wrote the notes: nothing is taken.
  A bare "Yes" or "No" counts only if the question says plainly who, where and when.
- **Nothing is dropped silently:** every line that names an hour or a day, and every question about one, that gave no fact
  is listed as unread (`unread_lines` of the document, in the log of `build` and `add`, and in the app).
- **No model step was added for the unread lines.** A model's guess would need the same check by a person, and the
  measurement above shows how often it would be wrong.
- **Admission reads the same language:** a declined surname counts as naming a person if the word before it asks for that
  case ("видела Назарова": a man, since a woman would be "Назарову"); "8 часов 50 минут" and "3.15 pm" state an hour; a
  denial is dated by the day it was said.
- **R5 changed:** two arrivals told in one statement are two arrivals, not two versions of one, and a witness who agrees with
  either of them contradicts neither.
- **Checked:** 773 sentences, questions with answers and notes, most of them traps (`tests/statements`), and 22 whole
  interviews for three invented cases (`tests/invented_statements.py`). The answers were written down before the reader
  was tried on the texts; some were too strict or mistaken and were corrected by hand afterwards. On the two
  opened cases, which were read while it was written: `clinic` 56 of 56 events, 12 of 12 findings; demo 95 of 99 events
  and 16 of 16 findings; no false finding in either. That is a floor for the tests, not a measure of quality.
- **Limits:** the word lists are finite: an unusual verb or a long sentence gives an unread line instead of a fact. Uzbek in
  Cyrillic letters is not read in statements. A place counts only by a name or an alias from the case settings ("the
  teahouse" is not "Choyxona Navruz"), a person only if the papers of the case name them.

## D47. A case can be locked with a password; its files are for their owner only (2027-01-01)

- **Problem (audit M13):** `case.rl` is an open file. Whoever gets the laptop, a USB stick or the backup copy reads
  every name and account in it.
- **Chosen:** `python -m alibi lock` and `unlock` (and the same in the app) turn `case.rl` into `case.rl.age` and back, together
  with the copy an import keeps. The format is `age` (age-encryption.org/v1), not one of our own: `age -d` opens the file without
  this program. The cipher comes from `pyrage`, one package with no others behind it, pinned in the lock file.
- **Nothing is lost on the way:** the locked file is read back and compared before the open one is removed; a case that is open
  elsewhere, or that changes meanwhile, is left alone; nothing is ever overwritten. `build`, `add` and `investigate` refuse to
  start a new case where a locked one lies.
- **Rights:** the case, its copy, the extraction cache and uploads are made readable by their owner only (Linux, macOS). A case
  that was shared on purpose stays shared after a rebuild. On Windows the rights come from the folder.
- **Checked:** `tests/test_private.py` (20), one on a file made by the `age` tool 1.3.2; that tool also opened ours, by hand.
- **Limits:** while a case is open, it is open: there are no user accounts and no encryption in use. Relate reads from the
  disk, so an unlocked case lies there in the clear. A removed file can be recovered until the disk writes over it. Source documents,
  `data/extracted`, `uploads` and exported reports are not locked with the case (`lock` takes other files too). A lost
  password cannot be reset.

## D48. What the reader does with papers it has not seen, measured five times (2027-01-01)

- **Question:** the templates of D45 read the cases they were written on. What do they read of other papers?
- **How it was measured:** five batches, 144 invented papers in all (a museum, a transport firm, road building, a botanical garden,
  a school canteen), in English, Russian and Uzbek. The facts of each paper were written down and frozen before the reader
  saw it. After a batch was counted, the reader was improved on it, and the next batch was written.

  | Batch | museum | transport | roads | garden | canteen | all |
  |---|---|---|---|---|---|---|
  | Papers | 34 | 31 | 31 | 24 | 24 | 144 |
  | Facts read at the first try | 28 of 66 | 25 of 67 | 12 of 55 | 24 of 55 | 23 of 54 | 112 of 297 |
  | | 42% | 37% | 22% | 44% | 43% | 38% |
  | Wrong facts at the first try | 0 | 3 | 2 names | 0 | 1 name | 6 |

- **Conclusion:** the rate did not grow from batch to batch. Improving the reader on some papers does not make it read the next
  ones; it reads about four facts in ten of a paper in an unfamiliar layout. Little was wrong. Of what was missed, three quarters
  were listed for a person and **a quarter was lost in silence** (D50; this entry first said that all the rest was listed, which
  nobody had measured). After the fixes it reads nearly all of these five batches, which says nothing
  about a sixth. There was none: the work was stopped here on purpose.
- **Learned from the batches, in general form:** columns without a known title are named by what their cells hold; two accounts in one
  statement; a log that prints only the first entry and the last exit; guards' and visitors' books; approvals in columns, in
  chains and as sheets above which the amount stands; local time of a place, and of both ends of a flight by its airports
  (`alibi/airports.py`); an approval limit in any currency; the currency an account number carries; amounts such as
  "640 000 000-00 сум"; a signature line left blank is not a signature; a logon over the network is not presence.
- **Whole cases** were then built from the batches, which showed what reading paper by paper had hidden: a build that stopped on a
  person known only by a login; true approvals held back, because the amount stands above the list of approvers; one payment counted
  twice, because one bank writes the account as an IBAN and the other without "UZ20"; 'Рахимов С. А.' not joined to Санжар
  Алишерович, because the second initial also fits his father Алишер.
- **R3 changed:** founders sign and file at a notary before the day of registration, so a filing is no dealing with a company that
  does not exist. Payments before the registration are added up per currency; every sum was called dollars.
- **R7 changed:** an amount is compared with a limit in its own currency, whichever that is; the case has no exchange rates.
- **Checked:** `tests/papers/` holds the five batches with what each paper says; `tests/test_invented_papers.py` reads them and builds
  a case of each, where exactly the planted findings appear. They keep what was gained, they no longer measure anything.
- **Limits:** texts, facts and program come from the same author, the developer's AI assistant; no real paper was among them. A staff
  list whose organisation stands only in an oblique case in the title ("Список сотрудников Городского отдела образования") gives
  no employer; since D50 it says so.

## D49. A person enters what the program did not read, and takes back what it read wrongly (2027-01-02)

- **Problem (audit M04, M18; D48):** the reader leaves about six facts in ten of an unfamiliar paper to a person, and lists the lines.
  The person could read them and do nothing: there was no way to put a fact into a case but through a document the reader
  understands, and none to remove a wrong one.
- **Chosen:** `alibi/by_hand.py`. `python -m alibi review` prints the lines a person should read, as a list to fill in; `--enter`
  takes it back; the app has a form beside the documents. An entry is an event, a tie, an approval limit, "nothing in this
  line", or "what was read here is wrong". The rules run again and the new and the vanished findings are named.
- **A person is checked like a model.** Each entry goes through `normalise()` against the document. What the document does not say (a
  name, a time, an amount, a kind) is refused with the reason. The person may then confirm it with a note that says how
  they know; the field gets the status `CONFIRMED`, never `SUPPORTED`, and the note stands beside every finding that uses the
  fact. A line that gives orders to an AI system proves nothing, whoever vouches for it.
- **Signed and recorded:** each fact carries the name of who entered it, the audit trail holds the entries, and `alibi check` fails on a
  fact marked as entered by hand that the trail does not know. Nothing is deleted: a wrong fact goes to the review zone with
  the name and the reason.
- **All or nothing:** one transaction for the whole list. A case built anew leaves the entries in `<case>.by_hand.json` for
  `--enter`; a new version of a document takes its hand facts with it, and the import says so. A limit or a day of
  registration given by a person is not replaced by a later document.
- **Found on the way:** an import could leave a stale on-site interval or cite an exit that no longer ended it, so a case extended
  by a log differed from one built with it. Intervals are now derived anew on every change.
- **Checked:** `tests/test_by_hand.py` (31, one drives the form in the app), `tests/test_admission_invariants.py` (the two invariants of
  the review zone that had no test, with a case where the same fact is admitted; four of the six fail without the guard).
- **Limits:** the name is what the person types: there are no accounts, and nothing proves who sat there. Two people are not
  required for a fact or for its removal. Times, names and amounts are checked against the line, not the meaning: whoever enters
  "arrived" for a line that says "left" is not stopped.

## D50. A line that may hold a fact and gave none is listed; nothing is lost in silence (2027-01-02)

- **Problem:** D48 and the README said that what the reader does not understand is listed for a person. Trying the README's own
  example showed otherwise: a plain "Gate journal" was not taken for a door log, and a line about who owns the shares of a
  company was neither read nor listed. A missed fact that is listed costs a minute; one that is not listed misleads, because
  the list looks complete.
- **Measured:** the readers as they were at the first try of each batch of D48, and the facts of its papers as they are written
  down now (352 events and ties; the 297 of D48 were counted before some were added):

  | | read | read, but otherwise | listed for a person | **silent** | lines to read |
  |---|---|---|---|---|---|
  | The list as it was | 118 | 26 | 156 | **52** | 224 |
  | The list of D50 over the same readers | 118 | 26 | 198 | **10** | 299 |

  Most of the 52 were accounts without a holder (18) and staff without an employer (10).
- **Chosen:** `alibi/unread.py` judges a line by what stands on it, whatever the paper is: a day, an hour, a sum of money, a share, an
  account, the number of a thing, a login, or somebody's name with a word for an owner, a director, a relative, an employee, an
  approval, a signature or a visit. It applies to lines no template took and, for an account, a name or an hour, to what a
  template left of a line it did take. A paper that gave nothing at all is listed by its first line.
- **What is missing in the whole case is said too:** an account of which no document tells the holder is named once, where it is
  printed first, because money that came back to its owner (R4) is found only through the holder. The note goes away when a
  later document or a person names the holder, and comes back if that document is taken out. A staff list or a staff card that does
  not say whose staff it is says so.
- **Read now instead of listed:** who directs a company, from "represented by its director ...", "в лице директора ...", "... nomidan
  direktor ..." (a Russian genitive is turned back into the name's dictionary form; a deputy, a director of sales or of a branch is
  not a director of the company); whom a visitor came to see, kept as mentioned, not as present; an account printed in the
  block of lines under a company's name; gate journals under more names.
- **An error found on the way:** "She is the sister of his wife", said by a witness about somebody else, was taken as an admission of
  the witness's own tie. Only a tie of the speaker's own counts now ("my cousin", "a relative of my wife"). What a witness tells
  of other people's kinship, shares or posts is hearsay: no fact, and the line is listed.
- **Rejected:** listing every line that names somebody. It would have shown 4 more facts for 73 more lines. A list nobody reads to the
  end is silence by other means.
- **Counted from now on:** `alibi eval --source code` says of each reference fact that was not read whether it was read otherwise, held for
  review, listed for a person, or lost in silence. On the bundled case: 4 not read, 2 listed, 2 silent.
- **Checked:** `tests/test_unread.py`, 21 new sentences in `tests/statements/sentences.txt`, and `tests/papers/`, which state for each
  paper the lines that are left.
- **Limits:** these rules were made while looking at the 52 silent facts, so on new papers more than 10 in 208 will be silent; the run on
  `silk` counts it ([`unseen_cases/README.md`](unseen_cases/README.md)). Left out on purpose, and so lost in silence if they hold
  a fact: lines that only mention somebody, totals, and the head and foot of a printout. A fact read wrongly is not on the list:
  its line counts as read.

## D51. What the closed case showed is fixed by general rules, and its first result stays the result (2027-01-02)

- **Problem:** the one run on `silk` gave 17 of 22 events, 7 of 10 ties and 4 of 9 contradictions, and two facts and one value were lost in
  silence. It is published as it came out ([`unseen_cases/README.md`](unseen_cases/README.md)).
- **Chosen:** fix each cause where it is, by a rule about the form and not about the paper, and test it on other papers in three
  languages. Read now:
  - an approval limit under more names ("signing authority", "may approve up to", "предельная сумма согласования", "tasdiqlash chegarasi");
  - every relative on a card, whether on lines of their own or after a comma or a semicolon;
  - a cooperative as an employer, and an employer named after the title ("Employee record - White Cotton Cooperative");
  - "This agreement was signed on 7 May 2026" over the printed names of both sides: a signing of that day, and no hour is made up. Printed
    names alone sign nothing;
  - who acts for a company in another post than the director's ("represented by its chairman ..."): works for it, does not direct it. A
    Russian name whose dictionary form is not certain ("в лице Цоя В. П.") is listed instead;
  - "When and where was the contract signed?" - "On 7 May at 10:00, at the office. Nazarov and I signed it." keeps the hour, the place and
    the contract. English lost them whenever the question was put this way; in Uzbek the month "may" was taken for the English verb;
  - "подписали Назаров и я" names both.
- **Listed now instead of silence:** a sum of money in a form that no template used, a relative the template left out, and a post a witness names as their
  own ("I am the night guard of ...") if no paper of the case ties them to that company.
- **The count was too kind:** `eval` called a fact listed or held if another line of the same form was. Only the fact's own line counts now.
- **Rejected:** taking the only time of a form as the time of whatever the form tells. It would read the weighbridge ticket, and it would
  also give an hour to signatures put later; the check of D44 that a time stands near its quote would have to be loosened for it.
- **Checked:** `tests/test_forms_of_the_closed_case.py` (34 tests, 27 fail on the program as it was), five answers in
  `tests/statements/answers.txt`, ten cases in `tests/test_unread.py`. Nothing changed on `clinic` and on the bundled case.
- **Limits:** `silk` is an opened case now, and there is no closed one left. Statements inside forms, reports in running text and a
  signature whose time stands in another block are listed, not read.

## D52. Scans are read on this computer, and nothing doubtful is taken on trust (2027-01-02)

- **Problem:** papers of an investigation often come as scans. They were refused, and two kinds were lost without a word: a scanned page in a PDF
  that also has pages with text, and files of a format the program does not read.
- **Chosen:** Tesseract, a separate local program, and optional (audit item M15). Its text is a reading of the page, not the page: '3' for '8'
  changes a sum and leaves no trace. So the question is not how well it reads, but whether the program knows where it did not.
  - **Doubtful words.** Each page is read twice, as it is and enlarged by 1.3. A word is doubtful if the readings differ, its confidence is below 60,
    a letter stands among digits, or the day or hour cannot be. With letters below 18 points on the scan, two more readings (blurred,
    and reduced) are asked about the numbers. Below 11 points, or with over 40% of the numbers of a page in doubt, every number is doubtful.
  - **What was left out.** A recogniser drops a word without saying so, and a second reading often drops the same one ('Manager ....' before a name). Ink
    no word covers puts `[?]` into the line. Larger marks (a stamp, a signature) are named as a warning.
  - **What is held.** A fact whose day, hour, sum, account or name came from a doubtful word, a fact on a line with `[?]`, and one on a line with a doubtful
    word that may be a 'not'. A doubtful word that gave the fact nothing does not hold it. Doubtful names and numbers on lines without a fact
    are listed, and a card whose name was misread is listed whole.
  - **The sheet.** `python -m alibi scan FILE --sheet` writes the doubtful lines next to the scan. A person writes each as it is printed, or `ok`, or
    `-`, and signs. The sheet is bound to the SHA-256 of the scan and to the text as it was read; if either changed, it is refused. The document says which lines
    were compared and by whom.
- **Languages:** English and Russian. The model for Latin Uzbek is not used for reading: it writes 'Tulpar' in Cyrillic letters, and is sure of it. It is asked only whether
  a 'g' is a 'q'.
- **Rejected:** taking the confidence of the recogniser alone. On the bad photographs it gave wrong sums 72 to 96 of 100. Correcting words by a dictionary or a
  model: that hides the error instead of showing it. Joining a doubtful name to the nearest known person.
- **Checked:** `tests/test_scans.py`, 101 tests. The 59 papers of the three cases that are plain text were drawn as pages twice: as ordinary scans (200 to 300 dpi, slight tilt, noise), on which
  the limits were chosen, and as bad photographs (150 dpi, blur, shadow, tilt to 3 degrees). With two readings 102 of 1,302 numbers on the
  photographs were wrong without a doubt; now 2 (and 2 of 1,309 on the scans). Contradictions, out of 31, none false in any run: 8 on the scans and 4 on the photographs before a person looks; 31 and 28 after
  the marked lines (240 of 861 and 357 of 868) are replaced by the true ones. The bundled case and `clinic` as text are unchanged.
- **Limits:** the pages were drawn, and the person in the measurement makes no mistakes. The rule for small print was made after the first look at the photographs, so their figures are
  not a blind test. No real scan was available; expect more errors on creased, faint or hand-filled paper, and handwriting is not read. A label misread the same way twice ('Full mame') is not marked:
  two of the three contradictions lost on the photographs are lost by it, and its lines are listed. The third is lost with a line of the smallest print that came out as
  letters without sense, and that the measurement struck out instead of writing it as printed. A letter O printed for a zero is read as a zero. With Russian instead of `uzb_cyrl`, 'Ў' comes out as
  'У'. A page takes 2 to 6 seconds.
