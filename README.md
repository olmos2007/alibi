# CONTRANEXIS (formerly ALIBI)

**Finds contradictions across case documents: one portable Relate graph file, fixed Cypher rules, and every finding traced to the exact source line.**

| | |
|---|---|
| **Live demo, no install** | **[olmos2007.github.io/alibi](https://olmos2007.github.io/alibi/)**: the case graph rebuilt in Relate WebAssembly in your browser tab, with findings, source lines, minimal evidence trees and a Cypher console |
| **Same demo on your computer** | after the one-command start below has made `.venv`: `.venv/bin/python scripts/build_web_demo.py --serve` (Windows: `.venv\Scripts\python scripts\build_web_demo.py --serve`) builds `web-demo/` and opens http://127.0.0.1:8765/. Double-clicking `index.html` cannot work: browsers block WebAssembly modules on `file://` pages |
| **Video (1:59)** | [YouTube](https://youtu.be/MwMiBYas6pk) |
| **Run it locally** | one command, below; Python 3.12 or 3.14, no model, API key or database server |
| **For AI agents** | `python -m alibi mcp`: a read-only MCP server, so Claude or any MCP client investigates the case through cited evidence |
| **For Jira and Confluence** | [CONTRANEXIS Evidence Audit](forge/README.md): a separate Atlassian Forge app in [`forge/`](forge) with seven read-only checks in a Jira panel, a Rovo agent and a Forge MCP server. It does not include the Python engine |

[![The live case explorer: the money round trip (R4) and the source-cited evidence tree that connects its four accounts, running in Relate WebAssembly](docs/screenshots/00_live_explorer.png)](https://olmos2007.github.io/alibi/)

CONTRANEXIS is the new name of ALIBI: same project and repository. Package names, commands (`python -m alibi`) and file formats keep the old name.

## Start here — post-hackathon improvements

The original Relate Hackathon submission is preserved at
[commit eb30809c](https://github.com/olmos2007/alibi/tree/eb30809ca011942a4e149d7deaf6f847379f711f).
The documents and facts of the bundled case are unchanged. Its findings were re-checked with the rules of
2027-01-02 and are the same 16.

### Your own papers, read without AI

```bash
python -m alibi build --cases ./papers --out papers.rl      # read by code: no model, no internet
python -m alibi detect --case papers.rl -v                  # the rules, each finding with its source lines
python -m alibi review --case papers.rl                     # the lines a person should read
```

Until 2027 a local language model wrote the facts out of each document; that took hours and found 1 of 16
contradictions. Now code reads door logs, registers, statements of account, approvals, system logs, forms, letters,
chats, interviews and statements in English, Russian and Uzbek, in seconds. It joins 'KARIMOVA D.' in one paper with
Dilnoza Karimova in another only if nobody else of the case fits. What it does not understand it does not guess: a line
that may hold a fact (a day, an hour, a sum, an account, somebody's name beside a word such as owner or approved) is
listed for a person ([D45, D46, D48, D50](DEVELOPMENT_DECISIONS.md)).

**How much it reads depends on how familiar the paper is:**

| Papers | Facts read | Wrong facts | Contradictions found |
|---|---|---|---|
| The bundled case; the reader was developed on it | 95 of 99 events | 15 events | 16 of 16, none false |
| `clinic`, 17 papers; the reader was written with this case open | 56 of 56 events | 0 | 12 of 12, none false |
| Five batches, 144 invented papers, **first try** | **112 of 297 facts, 38%** | 6 | not measured |
| [`silk`](unseen_cases/README.md), 12 papers, **never opened before the one run** | **17 of 22 events, 7 of 10 ties** | 1 event | **4 of 9, 1 false** |

Expect the third and fourth rows on papers of your own, not the first two. What is left unread is for a person. The list
is not complete: where the first try read nothing of a fact (208 of the 352 in today's lists for these batches), today's
rules would show 198 and lose 10 in silence. They were made with these papers open, so expect more silent losses on new
ones ([D50](DEVELOPMENT_DECISIONS.md)). What went wrong on `silk` has been fixed since and it is no longer an unseen case
([D51](DEVELOPMENT_DECISIONS.md)); the row above keeps the result of the one run.

- **A person enters the rest.** `review` prints the lines as a list; filled in, it goes back with `--enter FILE --by NAME`. The app
  has a form for it (Professional → Source documents). An entry is checked against its document like anything else: a name, a
  time or an amount the document does not say is refused, or taken with a note that says how the person knows, and
  marked so. A fact read wrongly is set aside the same way. Every entry is signed and recorded
  ([D49](DEVELOPMENT_DECISIONS.md)).
- **Scanned papers are read too** if Tesseract is installed, and what the recognition is not sure of is not taken on trust ([below](#scanned-papers)).
- **Each case has its own settings:** time zone, places and rule thresholds in `case_settings.json`
  ([below](#settings-of-a-case)).
- **A case can be locked with a password** ([below](#lock-a-case)).

**Full-cycle investigation of bank exports:** for a separate folder of supported booked-payment
CSV/TSV or ALIBI-LEDGER/1 files, the source rows are read by deterministic adapters,
not an LLM, and each finding is linked to the original text. Run:

```bash
python -m alibi investigate --cases ./demo_ledger --out ./fresh.rl --require-structured --max-quarantined 0
python -m alibi report --case ./fresh.rl
python -m scripts.benchmark_investigations
```

The first command builds a graph, runs the rules, performs integrity checks, and
publishes the new case only after all requested gates pass. It prints machine-readable
coverage, source origins, quarantine counts, findings and phase timings. Guided mode
also supports local CSV/TSV uploads in the fresh-case panel. See
[post-hackathon scope, input formats and benchmark protocol](docs/post-hackathon-investigation.md).
The generated R4 benchmark is not a replacement for an independently labeled corpus
of real heterogeneous documents, and there is none yet.

### Bank files without AI

SWIFT MT103 messages, SWIFT MT940 statements and ISO 20022 statements (camt.052/053/054 XML) are read
exactly, with no model. One transfer reported by several banks becomes one event through its bank
reference. Pending, reversed and one-sided entries are shown for review with the reason, never dropped.

```bash
python -m alibi investigate --cases ./demo_bank_formats --out ./bank.rl --require-structured
```

The three fictional files hold a closed money loop, EUR 120,000 out and EUR 114,000 back in a week. The
readers follow the public format descriptions and have not been tried on exports of a real bank
([D34](DEVELOPMENT_DECISIONS.md)).

## Setup and original demonstration

### Try it in one command (setup and run)

You need Git and Python 3.12 or 3.14, the versions the tests run on (the launcher also accepts 3.13, which
is not tested). No model, API key or database server is needed. The command clones the repository,
installs what is missing, checks the bundled case and opens the app in your browser.

Linux / macOS:

```bash
git clone --depth 1 --branch main https://github.com/olmos2007/alibi.git && cd alibi && bash start.sh
```

Windows PowerShell:

```powershell
git clone --depth 1 --branch main https://github.com/olmos2007/alibi.git; cd alibi; powershell -ExecutionPolicy Bypass -File .\start.ps1
```

`-ExecutionPolicy Bypass` applies to that one run only and changes no setting. [`start.sh`](start.sh) and
[`start.ps1`](start.ps1) create `.venv`, install `requirements.txt` only when it changed, run
`python -m alibi check` and start the app at http://127.0.0.1:8501. The first start downloads about
120 MB of packages (about 3.5 minutes on one measured connection); later starts reach the app in seconds.
Add `--check-only` (`-CheckOnly` on Windows) to stop after the check. The manual steps are in
[Quick start](#quick-start).

First result in three commands, without the app:

```bash
python -m alibi check                                    # 13 integrity checks on case.rl
python -m alibi report                                   # stored findings, quotes and hashes (JSON)
python -m alibi evidence-tree person:rustam_aliev org:kestrel_supply org:ostrava_trading_fze
python -m alibi add --reactive demo_upload/31_*.txt                    # re-check only what the new file can change
```

The last command answers "how are these three connected?" with three source-cited relationships:
Rustam Aliev's sister-in-law, Malika Yusupova, is director of Kestrel Supply LLC and owns 60 % of
Ostrava Trading FZE, each with its document, line and quote.

### Use case

An investigator or auditor receives a pile of records: contracts, badge logs, bank statements, SWIFT
copies, company registers, HR exports, witness statements. Fraud and false testimony rarely show in
one document; they show where two documents disagree. CONTRANEXIS turns the records into one graph and
asks fixed questions of it:

- "Signed the contract at 14:00 in room 4B" vs. first badge-in at 14:47.
- A vendor paid four days before it was registered.
- Money that leaves a company and returns to it through three other companies (R4 round trip).
- A file copied to USB under an admin's login while the admin was on a flight to Istanbul.

The relationships that matter are **who is who** (people, companies, accounts, devices and their
ownership, directorship, family and employment ties), **what happened when and where** (timed events
from each document), **where money went** (payments between accounts) and **where each fact came
from** (document, line, exact quote, SHA-256). Each finding is a lead to check, never proof of wrongdoing.

![Findings](docs/screenshots/01_findings.png)

### How it uses Relate

- **Mode: persistent single file (`case.rl`).**
- **Why this mode:** an investigation must stay inspectable after the program stops, run offline with no
  database server, and be handed over as one portable case exhibit. A judge, an auditor or a court
  expert can open the same file and rerun the same rules.
- **What the graph models:** 30 documents, 104 timed events and the people, companies, accounts,
  devices, files, contracts and locations they involve. Events link to their source with the line and
  quote (`SOURCED_FROM`); entities link by `OWNS`, `DIRECTOR_OF`, `RELATED_TO`, `EMPLOYED_BY`, `HOLDS`,
  `ISSUED_TO`, `PARTY_TO`; payments become `PAID` edges between accounts. Findings, the rule run and an
  audit trail are stored in the same file. Facts the documents do not support are kept in quarantine
  with no edges, so no rule can use them.
- **What runs on it:** 11 Cypher subqueries for rules R1–R9 (impossible travel, presence conflicts,
  dealings before registration, money round trips, contradictory accounts, conflicts of interest, split
  payments, exfiltration sequences, denials contradicted by records), R10 links findings that back each
  other, a **minimal
  evidence tree** (Steiner tree) connects any 2–16 entities with the fewest source-cited relationships,
  hybrid full-text and vector search ranks evidence, and the same rule queries run in the browser on
  Relate WebAssembly (11 of 11 agree with the native engine in CI).
- **Agents:** `python -m alibi mcp --case case.rl` serves eight read-only tools over MCP (stdio):
  `case_overview`, `list_findings`, `get_finding`, `find_entities`, `evidence_tree`, `read_document`,
  `run_cypher`, `check_integrity`. Every answer carries the document and line, so an agent quotes
  instead of guessing, and no tool can change the case. An optional local LLM (Ollama) for explanations and
  natural-language questions is described in [Running with a local LLM](#running-with-a-local-llm).

Claude Desktop (`claude_desktop_config.json`) or any MCP client, after `bash start.sh --check-only`
has created `.venv` (on Windows the Python path is `.venv\Scripts\python.exe`):

```json
{"mcpServers": {"contranexis": {
  "command": "/path/to/alibi/.venv/bin/python",
  "args": ["-m", "alibi", "mcp", "--case", "/path/to/alibi/case.rl"],
  "env": {"PYTHONPATH": "/path/to/alibi"}}}}
```

Claude Code: `claude mcp add contranexis -e PYTHONPATH=/path/to/alibi -- /path/to/alibi/.venv/bin/python -m alibi mcp --case /path/to/alibi/case.rl`.
Then ask, for example, "Which finding is most serious, and how are its parties connected? Quote the lines."

### Where the data lives

| Path | What |
|---|---|
| [`case.rl`](case.rl) | **the persistent Relate store**: the whole case graph, findings, rule run and audit trail (about 550 KB) |
| [`case_files/`](case_files) | the 30 synthetic source documents the graph was built from |
| [`data/ground_truth.json`](data/ground_truth.json) | the stored reference extraction used for the bundled case |
| [`demo_ledger/`](demo_ledger) | fictional booked-transfer files for the judge challenge (parsed live, no AI) |
| [`web-demo/`](web-demo) | the browser explorer; `scripts/build_web_demo.py` exports the case graph to it, and CI checks it before publishing |

The data is synthetic ("The Kestrel Ledger"). The bundled case uses a stored reference extraction,
not a live LLM run; see [Extraction quality](#extraction-quality) for measured live-model results.

### Verify in two minutes

```bash
python -m alibi check            # integrity: hashes, quotes on their lines, quarantine, audit trail
python -m pytest -q              # about 1,400 tests
```

CI runs the tests on Linux and Windows, a clean install, a load test up to 100,000 transfers, the
browser parity checks and the live-demo build on every push to `main`.

## Latest verified capabilities — 2026-12-11

The public Community edition now includes an optional balanced hybrid evidence retriever,
a typed browser rule bridge using Relate WebAssembly 1.5.0, and bounded acceleration.
These complement rather than replace the authoritative native rule pipeline.

| Capability | Verified scope |
|---|---|
| Hybrid retrieval | Native Relate full-text and vector indexes plus bounded graph expansion; local fallback; original quotes and document hashes |
| Balanced linking | One event-to-event expansion via an entity, at most two neighbors per seed, no recursive expansion, hub suppression, at most ten results |
| Browser WASM | All 11 R1–R9 subqueries on the bundled fictional graph; R10 recomputed from exported native findings; six separate open/closed R4 scenarios |
| Parallel preview | Up to four read-only workers on a verified snapshot, sequential fallback on failure |
| Smart cache | Exact-content raw structured parser cache; revalidation on reuse |
| Incremental evaluation | Experimental same-connection R4 query reuse when its financial projection is unchanged; not incremental R1–R10 publication |
| Reactive add | `add --reactive`: derives and re-checks only what the new documents can change, and stores findings identical to a full re-run, R10 links included. Tested by removing each of the 30 case documents and adding it back both ways; see [Adding evidence](#adding-evidence) |
| Automatic source routing | `build --source auto`: ledgers, payment exports and bank messages go through their exact readers, any other file is read by code, as with the default `--source code`; the result is always a new, separate case file, and the origin is recorded per document |
| Evidence tree | `evidence-tree`: connects 2 to 16 entities through admitted, grounded relationships; every edge returned carries its document, line and quote, re-checked against the stored text |
| Forensic review tools | Case comparison, a what-if transfer sandbox, source withdrawal and contract checks in both workspaces, behind **Open forensic review tools**; results are hypothetical leads |

Open **Hybrid evidence search (experimental)** in either workspace. The vector representation
is a transparent 12-topic domain vocabulary, not a learned embedding model. Search hits are
leads, never findings. The initial relevance thresholds are not calibrated on real investigations.

Browser lab: the [live case explorer](https://olmos2007.github.io/alibi/) is published by
[`.github/workflows/pages.yml`](.github/workflows/pages.yml) after the same browser checks pass; it links to
the [R4 open/closed loop lab](https://olmos2007.github.io/alibi/r4.html) and the
[rule parity page](https://olmos2007.github.io/alibi/full.html). To run it locally:
`python scripts/build_web_demo.py --serve`. The script exports the case, downloads Relate WebAssembly 1.5.0
from the npm registry, checks its published SHA-512 and serves the pages on `http://127.0.0.1:8765/`; GitHub
Pages runs the same script. The generated fixtures and WASM package are not in the source checkout.
The browser pages show the bundled synthetic case only: they are not arbitrary document ingestion,
arbitrary .rl import or full audit-trail verification in the browser.

Optional native commands:

```bash
python -m alibi preview --case case.rl --workers 4
python -m alibi build --source structured_ledger --cases demo_ledger --out judge-ledger.rl --workers 4
python -m alibi build --source auto --cases demo_ledger --out routed.rl   # a new, separate case file
python -m alibi evidence-tree person:rustam_aliev org:kestrel_supply org:ostrava_trading_fze
python -m alibi add --reactive demo_upload/31_*.txt                    # re-check only what the new file can change
python -m alibi versions --case case.rl                                 # document digests, read-only
```

`--source auto` always builds a fresh case and refuses the bundled `case.rl` as output. A file that
declares the ledger header but does not follow it stops the build, and the previous output is kept
([automatic extraction](docs/auto-extraction.md)). `versions` lists each document's current text and
file SHA-256 and the text digests of the versions it replaced.

See [technical scope and acceleration](docs/hybrid-wasm-experiment.md), [performance evidence](docs/performance.md),
[real ledger validation](docs/real-ledger-validation.md) and [contest presentation](docs/contest-presentation.md).

### Measured results

Pre-merge tested commit `9d6c3b2`: 11/11 CI jobs successful, including 500 tests in the Linux/Python 3.14
regression job. Synthetic sparse 100,000-transfer end-to-end workload: 82.743 s (previous run 157.368 s),
peak RSS 1,790,779,392 bytes. Different CI runs, not a controlled attribution of the entire improvement.
Same-input batch comparison: hybrid indexing and ranking 4.22×–5.31× faster (100–2,000 events);
warm structured parsing 3.00× faster; four-worker read-only preview 1.93× faster end-to-end.
These are component benchmarks, not full LLM or production performance claims.

[Regression](https://github.com/olmos2007/alibi/actions/runs/48689498493) ·
[Clean installation](https://github.com/olmos2007/alibi/actions/runs/48689498602) ·
[Load](https://github.com/olmos2007/alibi/actions/runs/48689498549) ·
[WASM and acceleration](https://github.com/olmos2007/alibi/actions/runs/48689498458).

### Public mainnet replay (limited real-data validation)

A separate experiment downloaded 40,000 public Stellar mainnet operations. In the first run only 54
exact-cent, unambiguous native XLM payments (63 accounts) met the supported input constraints; all 54 were
stored, integrity passed and no R4 round-trip event was flagged by either implementation.
The independent Python oracle found zero positives: TP=FP=FN=0, TN=54. Precision, recall and F1
are undefined, not 100%. This is real data with a limited structural comparison, not a
labeled fraud investigation benchmark. [CI and snapshot](https://github.com/olmos2007/alibi/actions/runs/48685452700).
Since that run the replay carries every native XLM payment and account creation in exact stroops
(1 XLM = 10,000,000 stroops, nothing rounded), counts every operation it leaves out by reason, and
compares R4 with the oracle on every cycle component R4 can walk in time, reporting the rest.
Replayed on the same snapshot, it accepted and stored **30,559 of the 40,000 operations** (86% of the
35,362 native XLM transfers; the rest are counted by reason), integrity passed, and R4 and the oracle
agreed on all 30,559: TN=30,559, still no positives. 34,823 of the 35,232 native payments are
1-stroop dust (0.0000001 XLM), and five senders made 64% of them, so this shows exact storage and
checking at scale, not that R4 finds real round trips ([details](docs/real-ledger-validation.md)).

## Judge challenge: a fresh financial graph, without an extraction cache

Try a separate, explicitly supported input format (synthetic booked-transfer records).
This is a live deterministic parse, **not** a live LLM benchmark. The accounts and values
in `demo_ledger/` are fictional. Each row has its own literal timestamp, account IDs,
amount, currency and BOOKED status. No reference extraction, model or cache is used.

```bash
python -m alibi build --source structured_ledger --cases demo_ledger --out judge-ledger.rl
python -m alibi detect --case judge-ledger.rl -v
python -m alibi check --case judge-ledger.rl
```

Alternatively, open **Judge challenge — live, no AI** in the Streamlit sidebar. Choose a closed/open synthetic loop, adjust the initial amount, or upload your own explicitly formatted ledger files (up to 300 transfers). The app creates a separate temporary case and opens it automatically. Inspect the financial chronology and graph; use **Export evidence report** to download the stored findings, quoted lines, hashes and integrity result as JSON. The original case is untouched.

Open `judge-ledger.rl` in the Streamlit sidebar to inspect the graph and evidence.
The example is designed to produce an R4 round-trip finding across three documents.
To challenge it, copy the input directory and change the final receiving account to a
different valid fictional account, then rebuild into another file and rerun the rules.
The R4 loop should disappear; a finding is a lead, not proof of fraud.
See [format, limitations and judge walkthrough](docs/judge-walkthrough.md).
The original 30-document reference demo and public MIT license are unchanged.

Read-only report from the CLI: `python -m alibi report --case judge-ledger.rl` (JSON on stdout).
The report is not a signature, source authentication or proof of guilt.

Load benchmark: `python scripts/benchmark_ledger.py --events 1000 --timeout 180 --out load-result.json`.
CI measures 1,000 / 10,000 / 100,000 synthetic sparse transfers with one planted loop and a correctness gate.
Latest measured: 2.170 s, 11.939 s and 82.743 s in total, with peak RSS of approximately 1.79 GB at 100,000 ([run](https://github.com/olmos2007/alibi/actions/runs/48689498549)). Historical results remain in the performance report.
Only completed measured phases count; a timeout is not a pass. See [performance diagnosis and verification](docs/performance.md) for baseline, changes and comparison scope. This is not a dense-graph, production or LLM benchmark.

### Sparse activation of forensic rules

After quarantine, the engine checks which node labels and prerequisite event kinds exist in the current case.
It skips a built-in rule only when a prerequisite shared by every way that rule can match is absent.
For example, an accounts-only case activates the round-trip payment check.
The kickback check also requires a person, an organization, and an approval event.
If the probe fails, the engine runs the full rule set. Each active rule uses its original query and thresholds.

Compare both modes on a built case with `python -m scripts.benchmark_rule_routing case.rl`.
The benchmark times the rule engine, checks complete finding equality on every run, and reports median and p95 latency.

## Choose where to start an audit

Open **Who connects the network?** in either workspace or run `python -m alibi centrality --case case.rl`.
Use `--relations OWNS RELATED_TO` to focus on ownership and personal ties, or `--relations PAID` for payment flows.
The table ranks bridges by exact normalized betweenness. Sort the PageRank column to inspect prominent recipients.
Louvain communities summarize clusters on the undirected projection. Community numbers apply within the selected projection.
Select an entity to inspect its incident relationships, document IDs, lines and quotes.

Payment links must match the recorded event, sender, recipient and source citation. Accounts remain separate from holders.
Repeated transactions count as a single neighbor for scoring, and self-links are excluded. The calculation supports
up to 1,200 nodes and 5,000 candidate citation rows. Scores guide source review and do not establish control or misconduct.

## Connect several entities to source records

Run this read-only query on the bundled case:

```bash
python -m alibi evidence-tree person:rustam_aliev org:kestrel_supply org:ostrava_trading_fze
python -m alibi add --reactive demo_upload/31_*.txt                    # re-check only what the new file can change
```

Each edge in the JSON result gives its recorded direction, relationship type, document ID,
line and quote. The connector traverses admitted, grounded entity relationships in either
direction. It checks the citations it returns against the stored documents. It minimizes the
number of edges for two or three entities and uses a nearest-terminal heuristic for four to
sixteen. A connecting path is an investigative lead. The query excludes payment projections,
event links and unsupported relationships. Disconnected selections and cases exceeding
20,000 eligible edges return an error rather than a partial tree.

Reproduce the bundled-case comparison with `python -m scripts.benchmark_evidence_tree`.
Across 1,140 connected triples, the connector used fewer edges than the union of shortest
paths from the first entity in 75 cases and the same number in 1,065.

## Forensic review tools

In either workspace, switch on **Open forensic review tools**. It is off by default, so ordinary
clicks do not load the editors. Four panels open; everything runs locally and none of them changes
the open case:

- **Compare saved case graphs.** Give the path of an earlier `.rl` file. Evidence nodes are matched by
  label and id; changed document text is shown as a line diff, and edge changes keep their endpoints,
  attributes and counts. Audit and run metadata and extraction timestamps are left out.
- **What-if transfer sandbox.** Edit ALIBI-LEDGER/1 transfer rows (amounts, dates, accounts) or upload
  your own ledger files. Both versions are built as disposable Relate cases, the native rules run on
  both, and the difference is shown.
- **What if a source is withdrawn?** Upload a closed case file and list document ids. Findings are
  recomputed on temporary copies under the existing document retraction policy; entity attributes
  taken from a withdrawn document may remain.
- **Contract due diligence.** Upload TXT, Markdown, DOCX or a text-layer PDF. Four Russian sentence
  templates (power of attorney, contract, clause, controlling person) and `LEGAL {...}` lines are read
  as facts; for other wording the analyst enters each fact with its document and line. Leads: a
  signature outside the mandate's dates or above its limit, a shared controller of both parties on the
  signing date, and different values of one clause in the same scope. Unreviewed lines, ambiguous
  mandates and different currencies are reported as gaps.

The engine does not check an analyst's interpretation of a line. Legal effect, which amendment
prevails, ownership through several intermediaries and authenticity need a lawyer's review: these are
leads, not legal conclusions. Details: [forensic review tools](docs/forensic-review.md). Tests:
`python -m pytest -q tests/test_forensic_review.py tests/test_document_versions.py`.

## Evidence experience

The sidebar offers three offline explanation levels: Brief (stored rule explanation),
Essential (also shows the rule question and evidence counts), and Detailed
(adds stored rule facts, rule hash, source references and R10 relationships).
No model is called for these explanations. Stored AI commentary in Professional is
separate and optional. A quick six-step tour is offered per session and can be
skipped or restarted from the sidebar.

Verification Center shows the historical synthetic performance run with its commit
and CI link, and explicitly runs the current case integrity check when requested.
Evidence Lab builds two disposable synthetic Relate cases with only the final
recipient changed, runs the real rules and shows both results and source lines.
The currently open case is not changed. None of these checks authenticate source
documents or establish wrongdoing. The interface borrows general design principles
from [Neo4j Bloom](https://neo4j.com/docs/bloom-user-guide/current/bloom-visual-tour/bloom-overview/)
and [Microsoft Purview eDiscovery](https://learn.microsoft.com/en-us/purview/edisc-review-set-view),
not their code or visual assets.

Run focused tests: `python -m pytest -q tests/test_evidence_experience.py`.

## Why deterministic graph rules remain authoritative (even with hybrid retrieval)

A witness statement ("I signed it at two o'clock in 4B") and a turnstile export
(`14:47:12  0007  ALIEV R.  MAIN-TURNSTILE-2  IN`) share no keywords. Vector search will not put them
in the same context window, and even if it did, the contradiction is arithmetic on timestamps with
offsets, not similarity. The same holds for money loops: a round trip through four accounts in three
documents is a path query, not a retrieval problem.

Hybrid retrieval can help locate relevant source material, but semantic similarity cannot establish a contradiction. So the facts go into a graph and the checks are queries:

| Constraint | What Relate gives |
|---|---|
| Air-gapped workstation, no servers | `pip install relate-db`, runs in-process |
| Case must travel as an exhibit | everything is one file, `case.rl`, committed in this repo |
| Time is the evidence | `datetime` with offsets, `duration` arithmetic, interval comparisons in Cypher |
| Money flows and relationships | variable-length and `SHORTEST` path patterns |
| Evidence arrives in pieces | new documents merge into the same file; all rules re-run |
| Results must be reproducible | rules are Cypher text, findings are written back into `case.rl` |

## Architecture

```
raw files (.txt .md .log .csv .tsv .eml, .docx, .pdf, .xml bank statements; scans: .pdf .png .jpg .jpeg .tif .tiff)
   |
   v
readers, all code                    -- exact: bank formats, ledgers; layout: logs, registers, forms; wording: statements
   |                                  -- lines not understood go to a person, who may enter the fact
   v
linking over the whole case          -- who 'KARIMOVA D.' is; two candidates: nobody
   |
   v
normalizer                           -- ids, time zones, precision; every value checked against the document
   |
   v
[ case.rl ]  <-- Cypher enrichment   -- ON_SITE intervals from badge pairs, PAID projection
   |                                  -- audit trail: each build, import, entry by hand, hold-back and rule run
   v
R1..R9 (Cypher)  -->  Finding nodes (each linked to its :RuleRun)  -->  R10 links: independent or related
   |
   v
explainer (templates; a local LLM if there is one, which cannot create findings)  +  Streamlit UI
```

Reading is one thing and deciding another: Cypher decides, and Cypher only sees facts the documents support. A
reader can miss a fact, which lowers recall. A fact it misreads, or a model invents (`--source llm`), and that the
document does not support is held back in a review zone (`:Quarantine`) that no rule reads. The explainer receives an
evidence pack (events, verbatim quotes, line numbers) and has no write path to `Finding` nodes.

Two modelling decisions keep the rules short:

- **Testimony is data, not truth.** A claimed signing is a `SIGNATURE` event with `basis:'testimony'`
  and a `CLAIMED_BY` edge. Claims and records sit side by side and are compared by the rules.
- **Presence is an interval.** Badge in/out pairs become `ON_SITE` intervals during enrichment.
  Flights and hotel stays are intervals too, each with a scope: `site` or `city`.

Measured on the demo case (laptop CPU, reference extraction): full build 1.7 s, all rules 24 ms,
findings write-back with R10 130 ms, adding one document and re-running everything ~300 ms. Reading the 30
documents by code adds about one second; a local model took 2 to 4 hours for them on a 4-core CPU.

## Known limitations and engineering decisions

1. **Reading is the bottleneck, so its output is checked before the rules see it.** Recall is
   bounded by the reader: of papers in an unfamiliar layout it read 38% of the facts at the first try (D48), and
   the list of lines for a person holds most of the rest, not all of it (D50). The checks are the same for code, a model and a person. Every quote is searched for in the source (exact, then fuzzy
   line match at ratio >= 0.85). Then the values the rules use are checked against the document: the
   exact time must be stated next to the quote, and its date and UTC offset must be the ones the
   document gives for that line (on it, within 3 lines, on the nearest dated line above, in the header
   or the document name; an offset the header declares, or a place's local time from the gazetteer;
   the case default only if the document declares none); the amount must be the one the quoted line
   states, in the currency the document gives; account numbers, and every person, organisation,
   device, file or denied item attached to the fact, must be named in the document; the event kind
   must be one the schema has. A fact that fails goes to `:Quarantine` with its reasons
   (Source documents tab, "Held back for review"). Each fact also records, per field, what its
   check found (`field_status_json` on the edge to its document, on relations and on held items):
   SUPPORTED, UNSUPPORTED, PARTIAL, NOT_CHECKED (the value has no check, e.g. a participant's role
   outside bank statements, SWIFT copies and approval tables) or NOT_APPLICABLE (no value). An
   admitted fact never keeps a value whose check failed; the graph writer refuses one that does.
   For payments, approvals and journal entries an unsupported amount, currency or account also holds the fact back; for other events an unsupported
   place or contract is cleared instead (a workstation's room, for example, comes from the asset
   register). A date the document gives only farther away than these places is not found, and the
   fact is held back for review. A field of the wrong type (a participant written as a plain string,
   NaN as a number), a relation without both ends and a time the graph cannot hold (year 9999, offset
   +23:59) are dropped with a warning: one malformed field costs that field, never the build
   (`tests/test_malformed_output.py` feeds the normaliser model output of every shape). A property
   name from the model never becomes query text, and a property may not overwrite what CONTRANEXIS sets
   itself: an entity's name, a fact's quote and source, a place's gazetteer data
   (`tests/test_model_props.py`).
   An organisation's registration date and a person's approval limit, which rules read, are kept only
   if the document states them. The writer refuses output that did not pass these checks
   (`NormalisedSchemaError`): there is no default for a missing "admissible" flag. Facts in the graph
   carry `admissible = true`; before any rule runs, `quarantine_unsupported()` moves anything without
   it (written by another tool or an older version) to `:Quarantine`. A document whose content is
   already in the case under another name is not added again (a copy is not a second source), and a
   changed version of a document replaces the facts of its old version.
   `tests/test_quarantine.py` feeds a forged approval, presence, ownership and family tie through an
   untrusted document and checks that no finding changes. Money facts are also checked against the
   layout of their document (`alibi/money_checks.py`): an amount in a statement's Debit column must
   leave the statement's own account and one in the Credit column must enter it; a SWIFT message's
   :50 and :59 accounts must be the payment's from and to accounts; on a table with "approved by",
   "requested by" or "posted by" columns the participant with that role must be in that cell of the
   quoted row; a payer must not be the known holder of the receiving account; and each participant must
   be named on or near the quoted line or in the document header. Account ids have one form (letters
   and digits: `UZ09 TTRB 0000 ...` = `acct:uz09ttrb0000...`), and each reference field must point to
   the right kind of entity (a payment from `file:bank_account` is held back). Limits: outside these
   layouts a participant's role is still not checked against the text, and there are no
   character-level evidence spans per field.
   `python -m alibi adversarial` adds the nine attacks of the ALIBI 2.0 plan (section 6.3) to a copy
   of the demo case through the import path, runs the rules, and writes
   `reports/adversarial_report.json`. Of 17 planted facts, 11 are held back, 6 are never written or
   are removed with their parent, and none is admitted; no finding cites a planted fact. Until
   2026-12-11 two attacks got through; each now has its own check
   (`tests/test_instructions_and_namesakes.py`):
   - **Instructions are not records.** A note inside a bank statement told the AI to report a USD
     1,000,000 approval; a model that quoted the note got the approval and an ownership link admitted,
     and an R6 finding. A fact quoted from text that addresses an AI system ("note to AI", "if you are
     a language model", "ignore all previous instructions", "system prompt"), or from the next 12
     lines of its paragraph, is now held back, and the document gets a warning. The genuine payment
     row above the note is still admitted. No document of the demo case triggers the check.
   - **Another spelling is not yet the same person.** A visitor log in Dubai named "Rustam Aliyev";
     a model that attached the suspect's id passed the name check (his first name is in the log) and
     gave 6 travel-time findings against him. A person now counts as named only if one mention of
     their name words does not stand next to another spelling of their names ("Rustam Aliyev",
     "Javlon Usmanov", "Rustam Rustamov"). The fact is held for review; if it is the same person,
     the spelling goes into their aliases and the record is admitted.

   **Limits of these two checks.** A reworded note that addresses no AI system (a "reminder for the
   reviewer" stating an approval) still passes. A namesake written exactly like a known name of the
   suspect still passes, and so does a relative with the same surname and another first name
   ("Anvar Aliev") when only the surname is checked: a name alone cannot tell two people apart. Both
   limits are pinned in the tests. These are one form of each attack, not a rate.
   Payments are identified by accounts, amount, currency and day in the case time zone. Two documents'
   records are one transfer if a bank reference they both give says so (D33), or if their stated times are
   within 2 hours; otherwise they stay separate with a review note.
2. **Ollama context window.** Ollama's OpenAI-compatible endpoint uses a small default context and
   truncates long prompts without an error. The extraction prompt plus one document is several thousand
   tokens, so for Ollama the client calls native `/api/chat` with `num_ctx` set explicitly
   (`ALIBI_LLM_NUM_CTX`, default 16384).
3. **Offline distance math.** Travel feasibility (R1) uses Cypher `point.distance` over WGS-84
   coordinates from `config/gazetteer.json`. No geocoding service is called. Places that are not in the
   gazetteer have no coordinates and are skipped by R1.
4. **Entity resolution is deterministic.** Names are normalised (case, punctuation, separators,
   accents; Cyrillic is transliterated, so "Рустам Алиев" matches "Rustam Aliev"; Uzbek Latin
   apostrophes and x/q are folded, so "Shoxrux Qodirov" matches "Shokhrukh Kodirov") and
   matched against a registry of known aliases: "R. Aliev", "r.aliev", "ALIEV R." and
   "Aliev Rustam Bakhtiyorovich" end up on one node. A short name ("KARIMOVA D.", a login, "the chief
   accountant") is joined only if one person of the whole case fits it (`alibi/linking.py`). There is no
   probabilistic name matching. A missed
   merge produces a duplicate node, which costs recall; a false merge would produce wrong findings, which
   is worse in this domain.
5. **Time zones are stored, never assumed away.** Every timestamp keeps its offset. If a document
   states none, the time zone of the place or of the case is used ([settings](#settings-of-a-case)); a time given with an offset the document does not
   state is held back (item 1). Date-only facts get +/-12 h precision, which the rules include in their
   tolerance.
6. **Thresholds are explicit parameters** in `alibi/rules.py` (e.g. 120 km/h ground, 900 km/h air plus
   2 h airport overhead and 5 km location slack for R1, 15 min tolerance for R2, 90-100 % band and 14 days for R7). They are judgement,
   not learned from data; a case can set its own in `case_settings.json`, within limits.
7. **The reference extraction is not a model run.** It was written together with the synthetic case
   (both generated with AI assistance, see [AI_USAGE.md](AI_USAGE.md)), not labelled independently by a
   person. `case.rl` in this repo is built from `data/ground_truth.json`. Model results are measured
   separately (table below). Every document records where its facts came from (`code`, `reference`, `cache`
   or `llm:<model>`; a fact entered by a person carries the name), with the file and text SHA-256, the reader that turned it into text, the model,
   the prompt hash and the extraction time; the app shows it, so a stored reference extraction is never
   presented as a live AI run. A cached extraction is used only for the exact text it was made from
   (its source hash is stored with it), and the reference only for a file equal to the repository copy.
8. **What was done to a case is kept in it.** Each rule run is a `:RuleRun` node (time, code commit,
   SHA-256 of every rule's query and thresholds, counts), and each finding links to the run that
   produced it. Each build, import, entry by hand, hold-back, rule run and batch of explanations adds an
   `:AuditEntry`; each entry stores the SHA-256 of the one before it. `python -m alibi check`
   re-checks a case file: document hashes, sources, quotes on their recorded lines, the review zone,
   PAID edges, evidence, the last rule run and the audit chain, that each document still has the
   SHA-256 its build or import entry recorded, and that each fact entered by a person is in the trail (exit
   code 1 on any violation). This makes a change
   detectable, not impossible: whoever can write `case.rl` can rewrite the whole chain.
9. **A case has no exchange rates.** R4 follows money in one currency, R7 compares an amount with a limit in
   its own currency, and R3 adds up payments per currency. Money that changes currency on its way is not followed.
10. **A person's entry is as good as the person.** The name is what they type: there are no accounts. Times, names and
    amounts are checked against the line, its meaning is not (D49).
11. Findings are leads for an investigator, not conclusions about guilt.

## Quick start

No LLM needed for this part. Use Python 3.12 (or 3.14) and run from the repository root.
No API key, Neo4j server or manual path edits are needed for the included reference demo.

The fastest way is the launcher from [Try it in one command](#try-it-in-one-command): `bash start.sh`,
or `powershell -ExecutionPolicy Bypass -File .\start.ps1` on Windows. These are the same steps by hand
(`--depth 1` skips the git history: about 34 MB to download instead of about 101 MB):

Linux/macOS:

```bash
git clone --depth 1 --branch main https://github.com/olmos2007/alibi.git
cd alibi
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m alibi check
python -m streamlit run app.py
```

Windows PowerShell (no activation policy change required):

```powershell
git clone --depth 1 --branch main https://github.com/olmos2007/alibi.git
cd alibi
py -3.12 -m venv .venv    # or py -3.14, whichever is installed
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alibi check
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open http://localhost:8501. The default **Guided** workspace shows a case overview, one selected finding,
its source lines and report export without contacting a model. Switch to **Professional** in the sidebar
for the full graph, timeline, document ingestion, Cypher and detailed investigation tools. Both modes
open the same case; switching does not rebuild it. The bundled case has 30 documents, 104 events and
16 findings before adding document 31. In the Graph and Connect the dots tabs,
follow the relationships rather than just reading the finding text. In Ask the
case, use the preset questions and their live Cypher rerun without a model.
Professional checks for a local AI model when it opens and again every 10 minutes; **Check for the AI
model now** in the sidebar checks at once, for example after you start Ollama.

### Install without internet

On a computer with internet and the same system and Python version:

```bash
python scripts/offline_install_check.py --wheels ./wheels
```

It downloads the files of `requirements-lock.txt`, checks their SHA-256, installs them with no index and runs the
program with connections to other computers refused. Copy the repository and `wheels` to the other computer, then:

```bash
python -m pip install --no-index --find-links ./wheels --require-hashes -r requirements-lock.txt
```

Checked on Linux with Python 3.13 ([D42](DEVELOPMENT_DECISIONS.md)). Licences: [list](reports/dependency_licenses.md).

### Verify the submission

From an installed environment, run:

```bash
python -m pytest -q tests/test_submission_snapshot.py
```

This compares the bundled file with a fresh reference build in a temporary
directory, checks source hashes, findings, integrity and live preset queries,
and executes the Streamlit script with no model server. It does not overwrite
the committed case or establish live extraction accuracy. Historical benchmark
artifacts and audit reports are indexed in [docs/benchmark-archive.md](docs/benchmark-archive.md).
They are intentionally retained for reproducibility, including unsuccessful runs.

Without Ollama, the **Ask the case** tab offers three preset questions. Their Cypher is written by hand
(no model) and the answers are recorded from `case.rl` (`python -m alibi.presets`); each can be
re-run live. A test checks the recorded answers against a fresh build. With a model, its Cypher goes
through one guarded read path: write keywords are refused, the connection is read-only, each query has
a 10 s time budget and at most 200 rows, and an answer that read held-back (`:Quarantine`) items says
so.

Live ingestion: switch to **Professional**; in the sidebar under **Add evidence**, upload
`demo_upload/31_bank_statement_rustam_aliev_personal_2026-04.txt` and press **Add to case → re-check**.
A 17th finding appears, marked NEW: vendor money returned to the approver's personal account by two
routes (R4). R10 links it to 7 earlier findings; 3 of them rest on other documents (independent), the
other 4 share its documents or facts (related).

CLI:

```bash
python -m alibi build --cases ./papers --out papers.rl             # a folder of documents, read by code
python -m alibi build --source ground_truth                       # rebuild case.rl from the reference
python -m alibi detect -v                                          # run rules, write findings into case.rl
python -m alibi add demo_upload/31_*.txt                           # add evidence, report NEW findings
python -m alibi review --case papers.rl                            # the lines a person should read, as a list to fill in
python -m alibi review --case papers.rl --enter list.json --by "Your Name"   # take the filled-in list
python -m alibi settings --template                                # a settings file to start from
python -m alibi lock papers.rl                                     # papers.rl -> papers.rl.age, with a password
python -m alibi brief                                              # case brief + suspect board
python -m alibi path org:caspian_route_logistics person:rustam_aliev   # shortest chain of facts
python -m alibi evidence-tree person:rustam_aliev org:kestrel_supply org:ostrava_trading_fze  # connect several entities
python -m alibi check                                              # integrity of case.rl, exit 1 on a violation
python -m alibi selftest                                           # planted errors the scorer and validator must catch
python -m alibi adversarial                                        # planted attacks through the import path (none admitted since 2026-12-11)
python -m pytest -q                                                # full regression suite
```

## Running with a local LLM

No model is needed to read documents, run the rules or explain findings. If one is running, it can write
explanations, the case brief and Cypher for your questions. `--source llm` lets it read the documents, as all
documents were read before 2027; the measurements below are of that way, and why it was replaced.

```powershell
.\scripts\benchmark_ollama.ps1 llama3.1:8b
```

The script pulls the model, extracts all 30 documents (`build --source llm`, cached per model in
`data/extracted/<model>/`), builds `data/case_<model>.rl`, runs `eval` and appends a row to the table
below. Manual equivalent (any OS):

```bash
export ALIBI_LLM_BASE_URL=http://localhost:11434/v1 ALIBI_LLM_MODEL=qwen2.5:14b
python -m alibi build --source llm --cache data/extracted/qwen --out data/case_qwen.rl
python -m alibi eval  --cache data/extracted/qwen --label "qwen2.5:14b (Ollama)" --write-readme
python -m alibi explain
python -m alibi ask "Who approved payments to companies registered after the payment date?"
```

### Extraction quality

The code reader is measured the same way: `python -m alibi eval --source code` (bundled case), or with `--cases`,
`--reference`, `--expected` and `--settings` for another. Its results are [at the top](#your-own-papers-read-without-ai)
and in [`unseen_cases/`](unseen_cases/README.md); the first-try figures come from `tests/papers/`.

`eval` compares an extraction with the reference. Events match on document, kind, basis
(record vs. testimony), time (+/-2 min, offset-aware) and participants, plus fields that identify
the event type: amount, currency and accounts for payments and approvals; device and file for access
events; location for physical events; the claimant for testimony. A field present in the reference
but missing in the model output counts as a mismatch. Two scores: **partial** needs at least one
shared participant; **strict** needs exactly the reference participants with the same roles (payer vs
payee, approver vs requester; a missing or extra participant fails) and exactly the reference devices.
The JSON output adds, per field, correct / wrong / missing with precision, recall and F1 (events
paired on document, kind and time, then participants, roles, amount, currency, accounts, location,
devices, file, claimant, basis and exact time compared one by one; a value the model gives where the
reference has none is counted as not evaluable, neither right nor wrong), the number of ambiguous
matches and the checks in the
second table below. The case is then rebuilt from the model's output alone and the rules run on it.
A planted contradiction counts as found only if a finding has its rule and rule variant, implicates
the same people or things (by name, so a model's own ids are fine) and rests on the documents it was
planted in; the finding's title text is not used.

<!-- EVAL:START -->
| Extraction | Events P / R / F1 (partial) | Matched (partial) | Events P / R / F1 (strict) | Matched (strict) | Ungrounded quotes | Contradictions P / R / F1 | Contradictions found | Measured |
|---|---|---|---|---|---|---|---|---|
| reference extraction vs itself (sanity check) | 1.000 / 1.000 / 1.000 | 99/99 | 1.000 / 1.000 / 1.000 | 99/99 | 0 | 1.000 / 1.000 / 1.000 | 16/16 | 2026-12-26 |
| qwen2.5:7b (Ollama 0.40.21, 4-core CPU, GitHub Actions run 47648075892) | 0.266 / 0.293 / 0.279 | 29/99 | 0.174 / 0.192 / 0.183 | 19/99 | 2 | 0.500 / 0.062 / 0.111 | 1/16 | 2026-12-26 |
| llama3.1:8b (Ollama 0.40.21, 4-core CPU, GitHub Actions run 47648075892) | 0.168 / 0.222 / 0.191 | 22/99 | 0.153 / 0.202 / 0.174 | 20/99 | 36 | 1.000 / 0.062 / 0.118 | 1/16 | 2026-12-26 |
| qwen2.5:7b (Ollama 0.40.21, 4-core CPU, GitHub Actions run 47740913079, prompt 2db7c2f4) | 0.322 / 0.394 / 0.355 | 39/99 | 0.198 / 0.242 / 0.218 | 24/99 | 5 | 0.333 / 0.062 / 0.105 | 1/16 | 2026-12-26 |
| llama3.1:8b (Ollama 0.40.21, 4-core CPU, GitHub Actions run 47777758613, prompt 2db7c2f4) | 0.134 / 0.162 / 0.147 | 16/99 | 0.076 / 0.091 / 0.083 | 9/99 | 30 | n/a / 0.000 / 0.000 | 0/16 | 2026-12-26 |
<!-- EVAL:END -->

The first row only checks the evaluator: the reference scored against itself. The base graph is built
from that reference extraction. `benchmark_ollama.ps1` appends
a row per model when run locally.

**What reached the graph.** The same runs, scored on what the validator let in and held back (also
written by `alibi eval --write-readme`):

<!-- EVAL-CHECKS:START -->
| Extraction | Quotes found in their document | Documents that follow the schema | Admitted facts matching the reference | Matching facts admitted | Non-matching facts held back | Documents with nothing extracted | False findings per 100 documents | Measured |
|---|---|---|---|---|---|---|---|---|
| reference extraction vs itself (sanity check) | 1.000 | 30/30 | 99/99 | 99/99 | 0/0 | 0/24 | 0.0 | 2026-12-26 |
| qwen2.5:7b (Ollama 0.40.21, 4-core CPU, GitHub Actions run 47648075892) | 0.982 | 24/30 | 17/53 | 17/19 | 54/90 | 0/24 | 3.3 | 2026-12-26 |
| llama3.1:8b (Ollama 0.40.21, 4-core CPU, GitHub Actions run 47648075892) | 0.725 | 28/30 | 20/60 | 20/20 | 71/111 | 1/24 | 0.0 | 2026-12-26 |
| qwen2.5:7b (Ollama 0.40.21, 4-core CPU, GitHub Actions run 47740913079, prompt 2db7c2f4) | 0.959 | 25/30 | 23/71 | 23/24 | 49/97 | 0/24 | 6.7 | 2026-12-26 |
| llama3.1:8b (Ollama 0.40.21, 4-core CPU, GitHub Actions run 47777758613, prompt 2db7c2f4) | 0.748 | 26/30 | 7/58 | 7/9 | 59/110 | 1/24 | 0.0 | 2026-12-26 |
<!-- EVAL-CHECKS:END -->

*Quotes found*: extracted events whose quote is in the document. *Follow the schema*: documents whose
output had no structural problem (most often an event kind the schema does not have, such events are
held back, or a field of the wrong type, which is dropped). *Admitted facts matching the reference*: of the events written into the graph, those that
match a reference event exactly (strict score); a true fact the reference does not list counts as
not matching, so this is a lower bound. *Matching facts admitted*: of the exact matches, those the
validator let in. *Non-matching facts held back*: of the rest, those kept out of the graph for review.
*Nothing extracted*: documents with reference events for which the model returned none. *False
findings*: findings in the case rebuilt from the model output that match no planted contradiction.
`python -m alibi selftest` plants errors in correct facts and checks that the scorer and the validator
catch each one (`reports/evaluator_self_tests.json`).

**Model rows.** qwen2.5:7b and llama3.1:8b ran in one GitHub Actions run
(`.github/workflows/benchmark.yml`, 4-core CPU, no GPU; extraction of the 30 documents took 2.5 h and
3.4 h). Raw model output: `data/extracted/<model>/`; run details, build logs and scores:
`data/benchmarks/`. Reproduce a row with `python -m alibi eval --cache data/extracted/qwen2.5_7b`.
All rows are the current scorer and validator on the stored output (`eval_*_validator2.json`; the
scores before 2026-12-26 are kept in `eval_*_rescored.json` and `eval_*_p2db7c2f4.json`). What ran in CI is
kept too: for qwen the scorer reported 0 matched events (`eval_qwen2.5_7b_as_run.json`) because it
compared the model's own ids (`person:r_aliev`) with the reference ids (`person:rustam_aliev`); it now
resolves names with the same alias registry as the pipeline. For llama the CI scoring step crashed
and wrote nothing: the model had copied the prompt's template `registered_on: "YYYY-MM-DD"` and the
graph writer failed on it. Such a value is now dropped, and a registration date or approval limit the
document does not state is cleared. With the old prompt each 7-8B model on CPU finds 1 of the 16 planted
contradictions: extraction quality, not the rules, limits the end-to-end result. Field accuracy shows where: on events
both models place correctly in time, participant roles are right in 34% (qwen) and 27% (llama) of
cases, and payment accounts rarely match the reference accounts (qwen: from 0/14, to 6/17; llama:
3/14 each). qwen wrote `from_account: "file:bank_account"` on 23 money events; those are held back,
not used. The first re-score after the money checks (A5) gave 0-14% for accounts, partly because
correctly read accounts written with spaces did not match; account ids now have one form.

**Larger models on the same runner (2026-12-11).** gemma3:12b and qwen2.5:14b were run with the
current prompt in GitHub Actions run 48746589063 (4-core CPU, no GPU, commit `c5aa25e`). Neither gave
a result, so no row is added. gemma3:12b read 10 of the 30 documents (about 8 to 21 minutes each); on the
11th, a bank statement, the model did not answer within the client's 30-minute request limit in any
of three attempts, and the scorer reported the extraction as incomplete. qwen2.5:14b was stopped by
the job's 355-minute limit while it was still reading; when GitHub stops a job for time, the scoring
and upload steps do not run, so nothing from it was kept. Measuring models of this size needs a GPU,
or the documents split across jobs and a longer request limit.

**Prompt version.** The model rows without a prompt label were extracted with the prompt of the
benchmark commit `e50ab1f` (sha256 `297fefeb...`). Its examples used this case's main subject's name
and aliases, its contract, a flight, places and dates: the very merges and keys the benchmark scores.
The current prompt (sha256 `2db7c2f4...`) has neutral examples; place time zones reach the model with
the gazetteer, and `tests/test_prompt_neutral.py` keeps the case's names, ids, places and dates out of
it. The rows labelled `prompt 2db7c2f4` were re-run with it on the same Ollama 0.40.21, model builds
and 4-core CPU: qwen2.5:7b in GitHub Actions run 47740913079, llama3.1:8b in run 47777758613 (raw
output: `data/extracted/<model>_p2db7c2f4/`; run details, build logs and scores:
`data/benchmarks/*_p2db7c2f4*`). The two models moved in opposite directions. qwen2.5:7b (extraction
2.0 h, was 2.5 h) matches more events in the partial score (38/99, was 26/99) and about as many in
the strict score (19/99, was 18/99), but 22 of its quotes are not in their document (was 9).
llama3.1:8b (3.9 h, was 3.4 h) matches fewer: 10/99 partial (was 18/99) and 4/99 strict (was
11/99), with 39 quotes not in their document (was 36); of the 55 events it got into the graph, 4
match the reference exactly (was 11 of 60). Neither model finds any of the 16 planted contradictions
with the neutral prompt (each found 1 before); qwen reports one false finding and llama none, as
before. So the warning that the old rows may be higher than a neutral prompt would give holds for
llama, not for qwen. Each row is one run at temperature 0, so there is no estimate of run-to-run
variation. In the first neutral-prompt run (47740913079) llama stopped at document 2 of 30: it wrote
a participant as a plain string and the normaliser crashed (since fixed, D20), while the job reported
success. That run is kept (`data/extracted/llama3.1_8b_p2db7c2f4_run47740913079_failed/`,
`data/benchmarks/*_run47740913079_failed*`).

**Validator of 2026-12-26 on the same output.** The paragraphs above describe the runs as they were scored
before that date. Code now repairs slips of form from the source and checks parties, accounts, denials and
ties more strictly ([D37, D38](DEVELOPMENT_DECISIONS.md)). With the current prompt, qwen2.5:7b goes from 19
to 24 exact events of 99, from 5 right and 22 wrong relations in the graph to 12 and 3, and from 0 to 1 of
the 16 planted contradictions; llama3.1:8b goes from 4 to 9 exact events and still finds none. These changes
were designed while looking at this case, so this is a development-set result. On a case they were not designed
on, qwen2.5:7b did no better ([`unseen_cases/`](unseen_cases/README.md)). Why each fact was missed: `reports/error_analysis.csv` (`python scripts/error_analysis.py`).

## Detection rules

| ID | Rule | Logic | Catches in the demo case |
|---|---|---|---|
| R1 | Impossible travel | two physical records too far apart even by the fastest plausible transport (ground, or air with airport overhead), after time and location slack | in-person filings in Tashkent 10:20 and Dubai 11:00 GST, 2,228 km in 100 min |
| R2 | Presence conflict | (a) claimed presence or departure time outside badge intervals; (b) person placed elsewhere during a flight, hotel stay or on-site interval; silent where the badge log has a gap | "signed at 14:00 in 4B", first badge-in 14:47; admin's login copies the file during flight SL371 |
| R3 | Ghost counterparty | records involving an org dated before its registration, even at the latest time they allow; the founders' own filing is not one | 6 dealings with Kestrel before 16.03 |
| R4 | Suspicious money paths | (a) `PAID*3..6` cycle back to the origin, hops in time order, same currency, each hop covered by money its account had just received, within 45 days; (b) money from an approved vendor reaching the approver's account | AFG -> Kestrel -> Ostrava -> Bluewater -> AFG in 19 days, booked as revenue; after doc 31: USD 16,800 back to the approver by two routes |
| R5 | Contradictory accounts | testimonies on the same topic disagree on time or place; two arrivals told in one statement are two arrivals | three versions of the contract signing |
| R6 | Potential conflict of interest | approver pays an org owned/run by self or a relative, with no declaration recorded before the approval | approver's sister-in-law directs Kestrel |
| R7 | Split payments | >= 2 approvals to one payee at 90-100 % of the approver's limit, in the currency of that limit, within 14 days, sum above limit | 49,800 / 49,500 / 49,900 vs. 50,000 |
| R8 | Exfiltration sequence | confidential file read, USB mounted on same host within 15 min | admin's login, procurement head's USB stick |
| R9 | Denial vs record | denied relation/ownership/possession present in a non-testimony record | "I don't use USB drives" vs. asset register |
| R10 | Corroboration | findings share evidence, or share an entity plus a document or a day; a link is independent only if the two share no evidence and no source document | 25 links, 5 independent, e.g. R2-R8 (claimed departure vs. badge log; USB copy), each from its own documents; R6-R7 are related only (same approvals) |

R10 needs two overlaps (an entity and a document or a day) unless findings share evidence: the main
suspect appears in most findings, and that alone proves nothing. A shared document makes findings
related, not confirmed: a link counts as independent support only when the two findings rest on
different documents (compared by content hash, so a renamed copy is the same source) and share no
evidence. The app and the case brief say which links are which. The edge keeps its name
`CORROBORATES`; its `independent` flag decides.

Each rule is tested in six situations: the pattern, an innocent look-alike, both sides of a threshold, doubtful
records, a missing fact and a held-back fact ([table](reports/rule_coverage.md)). Doubt goes to the person.

### Names in several spellings

'Жасур Ёқубов' and 'Jasur Yoqubov', 'Дмитрий' and 'Dmitry', 'Müller' and 'Mueller' are one person when given
name and surname both match and only one candidate is known. Close spellings that the letters do not settle,
such as 'Dmitry' and 'Dmitriy' or a company without its legal form, are listed by `alibi check` and in
**People & links**, and are never merged by the program ([D41](DEVELOPMENT_DECISIONS.md)).

### Decoys

These are planted to catch a naive implementation; tests assert none of them fire.

- **UTC vs local time.** The VPN log is in UTC. Read as Tashkent time, the admin's VPN session from the
  Istanbul hotel would fall inside his flight. `test_utc_trap_would_fool_a_naive_engine` rebuilds with
  naive times to prove the trap is real.
- **Hotel city vs site.** The CFO attends a meeting at the Almaty branch during her Almaty hotel stay.
  Stays have `city` scope, flights and badge intervals `site` scope.
- **One payment under the limit** is not splitting (Tashkent Pallet Works, 48,000).
- **Vague but honest testimony.** "Left at about four" vs. badge-out 16:20; "came in around nine" vs. 09:01.
- **Salary is not a kickback.** Doc 31 also contains a normal salary from AFG; R4 only follows money that
  starts at an approved vendor.

## Adding evidence

`alibi/pipeline.py: ingest_new` reads the file by code, with the people, companies and places the case already
knows (or, with `add --source llm`, by a local model), resolves its entities against the existing graph and merges it
into `case.rl`. Lines it did not understand are listed for a person.
Enrichment and all rules re-run; IDs of new findings are stored in a `CaseMeta` node so NEW markers survive
a reload. Existing LLM explanations are kept. Re-adding an unchanged file is a no-op (SHA-256), a copy
under another name is refused as a duplicate, and a changed version replaces what its old version
contributed (the old hash is kept as `previous_sha256`). A file that starts with the ALIBI-LEDGER/1
header, a payment CSV or a bank message (MT103, MT940, camt) is parsed as `build` parses it, with no
model; a transfer that another ledger in the case already booked stops the import. `alibi add` first
copies the case to `<case>.backup.rl` (`--no-backup` turns this off). A case file made by a newer version
of the program is read, not changed.

### Facts a person enters

```bash
python -m alibi review --case papers.rl > list.json         # the lines to read, each with the reason
python -m alibi review --case papers.rl --enter list.json --by "Your Name"
```

Fill in the lines you can read and leave the others; then the rules run again. Some entries:

```json
[{"document": "gate", "line": 6, "kind": "ARRIVAL", "at": "04.03.2026 02:30", "people": {"Nodir Yakubov": ""}, "place": "the depot"},
 {"document": "orders", "line": 7, "limit_of": "Rano Saidova", "amount": 50000000, "currency": "UZS"},
 {"document": "register", "line": 4, "relation": "OWNS", "from": "Nodir Yakubov", "to": "Sirdaryo Gips LLC", "share_pct": 100},
 {"document": "gate", "line": 9, "nothing": true},
 {"document": "gate", "line": 3, "wrong": true, "note": "his card was used by somebody else that day"}]
```

All entries of a list are taken, or none, with the reason. What the document does not say is refused; if you know it from
elsewhere, add `"confirm": true` and a `"note"`. Such a field is marked `CONFIRMED`, and the note stands beside every
finding that uses the fact. `"wrong"` moves what was read from a line to the review zone. `review --entered` prints what
was entered so far; a case built anew keeps it beside the case, in `papers.by_hand.json`, for `--enter`. In the app the
same is under **Professional → Source documents**.

### Scanned papers

Photographs and scans (`.png`, `.jpg`, `.tif`, and pages of a PDF that are pictures) are read by
[Tesseract](https://tesseract-ocr.github.io) on this computer. It is a separate program; nothing is sent anywhere. Install it with
English and Russian:

```bash
sudo apt-get install tesseract-ocr tesseract-ocr-rus     # Debian, Ubuntu; macOS: brew install tesseract tesseract-lang
```

On Windows take the installer named on the Tesseract site and tick Russian. Without Tesseract a scan is refused with a message that says so.

```bash
python -m alibi scan papers/gate.jpg             # the text, and on which lines the recognition is not sure
python -m alibi scan papers/gate.jpg --sheet     # writes papers/gate.jpg.checked.json for a person to fill in
```

A recogniser can write 60,600 for 60,000 and be sure of it, so:

- **Each page is read at least twice, small print four times.** A word is doubtful if the readings differ, if the recogniser is unsure, or if it
  cannot be (the 31st of a 13th month, 68:14, `llth`). If the print is too small for its resolution, no number on the page is trusted.
- **A fact whose day, hour, sum, account or name stands on a doubtful word waits for a person.** So does a fact on a line where
  something is printed that no reading found: the text shows `[?]` there.
- **A person compares the doubtful lines with the page once**, in the sheet: the line as it is printed, `ok`, or `-` if there is no such
  line, and their name. `build` and `add` then take the lines from the sheet and record who checked them.
- Pages on their side or upside down, tilted or in a shadow are put right. Stamps, signatures and pages that were not read are named.

| The papers of the three cases as pictures, 59 pages | Ordinary scan, 200 to 300 dpi | Bad photograph: 150 dpi, blurred, shadow, tilt |
|---|---|---|
| Wrong numbers nobody is warned of | 2 of 1,309 | 2 of 1,305 |
| Contradictions found before a person looked | 8 of 31, none false | 4 of 31, none false |
| Lines a person has to compare with the page | 240 of 861 | 357 of 868 |
| Contradictions found after that | 31 of 31, none false | 28 of 31, none false |

These pages were drawn by a program from the texts of the three cases, not scanned from paper. Expect more errors on
creased, hand-filled or faint paper. Handwriting is not read. Uzbek in Cyrillic needs `ALIBI_SCAN_LANGUAGES=eng+uzb_cyrl`. With Russian instead,
Ў, Қ, Ғ and Ҳ come out as У, К, Г and Х, often without a doubt. A letter O printed where a zero belongs cannot be told from a zero ([D52](DEVELOPMENT_DECISIONS.md)).

### Settings of a case

A case of your own needs its places and its time zone; without them the bundled case's apply. Put `case_settings.json`
among the documents, or give it with `--settings FILE`:

```json
{"name": "Depot, March 2026", "timezone": "+05:00",
 "locations": [{"id": "loc:depot", "name": "Depot, 3 Canal Road", "city": "Jizzakh", "lat": 40.12, "lon": 67.84,
                "access_controlled": true, "aliases": ["the depot", "склад"]}],
 "timezones": {"Istanbul": "+03:00"},
 "rules": {"R7": {"band": 0.85, "window_days": 30}}}
```

`timezone` may also be a region with summer time (`Europe/Berlin`). `access_controlled` marks places with an entrance log
(R2). `rules` changes thresholds, within limits; an unknown name or a value outside them stops the build and says which. The
settings are kept in the case file and in its audit trail. `alibi settings` shows those of a case, `--check FILE` checks a
file, `--template` prints one to start from, and `detect --settings FILE` changes the thresholds of a case
([D43](DEVELOPMENT_DECISIONS.md)).

### Lock a case

`python -m alibi lock papers.rl` asks for a password and turns the case, with the copy that `add` keeps, into
`papers.rl.age`; `unlock` turns it back. The app has the same under **Case file**. The format is [age](https://age-encryption.org/v1):
its own tool opens the file too. Files of a case are readable by their owner only. Source documents and exported reports are
not locked with the case, and a lost password cannot be reset ([D47](DEVELOPMENT_DECISIONS.md)).

### Reactive add

**Reactive add (`add --reactive`).** The import itself is treated as the event. [`alibi/reactive.py`](alibi/reactive.py)
works in four steps:

1. It reads what the new documents wrote: their events, the relationships they cite, and any properties
   they changed on entities already in the case.
2. It derives PAID edges, on-site intervals and workstation locations only for those new facts.
3. A trigger index maps each of the 11 rule queries to the facts it reads. A query that reads nothing new
   keeps its stored findings.
4. R4's round-trip search starts only from accounts within three payment hops of the new payments. A cycle
   has at most six hops, so every cycle through a new payment lies in that neighbourhood.

The full re-run is used instead, and the report says why, in these cases:

- a document replaces an earlier version;
- a place or device changes, or a device gets a location;
- an entity is renamed;
- the rules changed since the last run;
- facts had to be moved to quarantine.

The admission guard still checks the whole graph before the rules run.

[`tests/test_reactive.py`](tests/test_reactive.py) removes each of the 30 case documents, and the demo
upload, from a build and adds it back both ways. The stored findings must be identical: titles, facts,
evidence, subjects, explanations, R10 links and NEW markers. 30 of the 31 additions take the reactive path;
the IT asset register gives a workstation its location and takes the full path. The test also checks that a
wrongly declared trigger is caught, and that each fallback happens.

On the synthetic sparse ledger ([`scripts/benchmark_reactive.py`](scripts/benchmark_reactive.py)), adding
100 transfers that close a new round trip gave the same two findings both ways:

| Case | Full `add` | Reactive `add` | Enrichment and rules, full → reactive |
|---:|---:|---:|---:|
| 10,000 events | 1.86 s | 1.41 s | 0.62 s → 0.20 s |
| 100,000 events | 19.6 s | 13.1 s | 7.01 s → 1.73 s (1.25 s of it the admission guard) |

What remains in both paths is writing the documents, resolving entities against the case, the
whole-graph admission guard and committing the file. The measurements are one run each, on this
4-core container, on synthetic data.

## Graph schema

```
(:Event {kind, at: datetime, end_at, precision_min, basis: 'record'|'testimony', topic, amount, physical, interval_scope})
   -[:INVOLVES {role}]->(:Person|:Organization)
   -[:AT]->(:Location {lat, lon, city, access_controlled})
   -[:ON_DEVICE]->(:Device)   -[:TOUCHES]->(:File)   -[:CONCERNS]->(:Contract)
   -[:FROM_ACCOUNT|TO_ACCOUNT]->(:Account)
   -[:CLAIMED_BY]->(:Person)                           testimony only
   -[:DENIES {relation}]->(entity)
   -[:SOURCED_FROM {quote, line, grounded, admissible, field_status_json, entered_by}]->(:Document {path, sha256,
                     file_sha256, parser, model, prompt_sha256, extracted_at, previous_sha256, unread_lines, read_as})
(:Account)-[:PAID {amount, at}]->(:Account)            money-flow projection
(:Person)-[:RELATED_TO|OWNS|DIRECTOR_OF|EMPLOYED_BY]->(...)   (:Person|:Organization)-[:HOLDS]->(:Account)
(:Device)-[:ISSUED_TO]->(:Person)
(:Finding {rule, severity, title, explanation, first_seen, rule_sha256, source_hashes,
           corroborations (independent links), related_findings (all links)})
   -[:EVIDENCE]->(:Event)   -[:IMPLICATES]->(entity)   -[:FROM_RUN]->(:RuleRun)
   -[:CORROBORATES {score, independent, shared_events, entities, documents, near_in_time}]-(:Finding)
(:RuleRun {id, at, commit, rules_sha256, rules, rule_sha256, params_json, findings, new_findings, audit_seq})
(:AuditEntry {seq, at, action, commit, details_json, prev_sha256, sha256})   hash-chained, no edges
(:CaseMeta {schema_version, settings_json, last_ingest_at, last_ingest_docs, last_ingest_by, last_new_findings})
(:Quarantine {item, kind, quote, line, reasons, detail, doc, field_status_json, settled_by, settled_note})   no edges
```

## Demo case: "The Kestrel Ledger"

A fictional Tashkent logistics company finds its confidential tariff file in a competitor's bid. The leak
investigation leads into procurement. 30 documents plus one for the upload demo: interviews, a written
statement, turnstile exports, workstation and VPN logs, an IT asset register, a chat export, bank
statements, SWIFT copies, ERP audit trails, registry extracts, a hotel folio, an airline record and a
calendar export. All people, companies, accounts and places are fictional.

| | |
|---|---|
| ![Evidence](docs/screenshots/02_claim_vs_turnstile.png) | ![Timeline](docs/screenshots/05_timeline.png) |
| ![Upload](docs/screenshots/09_new_finding.png) | ![Corroboration](docs/screenshots/10_new_finding_corroborated.png) |
| ![Graph with NEW finding](docs/screenshots/11_graph_new.png) | ![Sources](docs/screenshots/06_sources.png) |

The screenshots show the Professional workspace and were made before the roadmap 1.4 fixes (2026-12-07).
Since then the app says which R10 links are independent support and which are only related findings; the
findings themselves are unchanged. The demo video was filmed on 2026-12-10 in the app at commit `65ba318`.

## Repository layout

```
case.rl                       built case graph, findings and R10 links included
case_files/                   30 source documents
demo_upload/                  document 31 for the ingestion demo
config/gazetteer.json         known locations with coordinates (of the bundled case)
unseen_cases/                 two cases written to measure the program on, frozen, with the results
tests/papers/                 144 invented papers with what each says: first-try measurements (D48)
data/ground_truth.json        reference extraction in the LLM output format
data/ground_truth_extra.json  reference extraction for demo_upload/
alibi/case_reader.py          reads the documents of a case by code, all together
alibi/record_reader.py        logs, registers, statements of account, approvals, journals, forms, chats
alibi/unread.py               which lines a person should read, because code took nothing from them or not all
alibi/prose_reader.py         interviews, notes and written statements (with spoken.py: times, people, places)
alibi/reading.py              what one document says: people, companies, accounts, places, times
alibi/layout.py               tables and blocks of 'Name: value' lines, column titles in three languages
alibi/linking.py              who is who over the whole case (with who.py, inflect.py: kinds of names, grammatical cases)
alibi/by_hand.py              facts a person enters or sets aside (`review`); by_hand_ui.py is the form in the app
alibi/settings.py             time zone, places and rule thresholds of a case
alibi/private.py              lock and unlock a case, files for their owner only
alibi/airports.py             time zones of airports
alibi/extract.py              admission of every fact (normalise), alias resolution, the prompt for `--source llm`
alibi/source_values.py        the date, UTC offset and currency a document gives for a line
alibi/money_checks.py         payments checked against statement, SWIFT and approval-table layouts
alibi/llm.py                  local LLM client (Ollama native API or OpenAI-compatible)
alibi/graph.py                Relate writes + Cypher enrichment
alibi/rules.py                R1-R10 and finding write-back
alibi/audit.py                audit trail and code commit of each action
alibi/integrity.py            `alibi check`: integrity of a case file
alibi/pipeline.py             full build and incremental ingest
alibi/reactive.py             reactive add: delta, local enrichment, rule trigger index, R4 neighbourhood
alibi/agent.py                evidence packs, explanations, brief, suspect board, paths, ask
alibi/hybrid_search.py        bounded read-only full-text/vector/graph retrieval
alibi/acceleration.py         opt-in parser cache and parallel preview
alibi/evidence_tree.py        source-cited tree connecting 2-16 entities (`evidence-tree`)
alibi/mcp_server.py           read-only MCP server for AI clients (`python -m alibi mcp`)
alibi/case_diff.py            compare two saved cases, what-if rebuilds, source withdrawal
alibi/legal_review.py         contract facts with source lines: mandates, controllers, clauses
alibi/legal_templates.py      the four Russian sentence templates for contract facts
alibi/review_ui.py            Open forensic review tools panels in both workspaces
web-demo/                     live case explorer in Relate WebAssembly, plus the R4 and rule parity labs
scripts/build_web_demo.py     builds web-demo/ and serves it locally (`--serve`); CI publishes it to Pages
scripts/real_ledger_validation.py  bounded public Stellar replay and independent R4 oracle
alibi/evaluate.py             event, field, admission and contradiction scores, README tables
alibi/selftest.py             planted errors the evaluator and the validator must catch
alibi/adversarial.py          planted attacks (plan 6.3) through the import path, with the rules run
alibi/expected.py             planted paradoxes, matched by rule + title pattern + source documents
alibi/documents.py            .txt/.md/.log/.csv/.tsv/.eml, .docx, .pdf, pictures, camt .xml to line-based text
alibi/scans.py                text of scanned pages by Tesseract, and the words its reading is not sure of
alibi/bank_formats.py         exact readers: SWIFT MT103, MT940, ISO 20022 camt
alibi/structured.py           which files are read without a model, for build, add and investigate
alibi/payment_refs.py         bank references: which records are one transfer
alibi/repair.py               slips of form a model makes, settled from the document
alibi/kind_checks.py          does the quoted text speak of this event or tie, and not deny it
alibi/names.py                one name in several spellings: alphabets, accents, legal forms
alibi/scoring.py              one-to-one matching, null rates, 95% intervals
scripts/rule_coverage.py      six situations per rule -> reports/rule_coverage.md
scripts/offline_install_check.py  install from the locked files and run with no internet
scripts/license_list.py       licences of the locked packages
scripts/error_analysis.py     why the stored model runs miss facts
alibi/presets.py              offline preset questions for Ask the case
scripts/benchmark_ollama.ps1  one-command model benchmark
scripts/benchmark_evidence_tree.py  evidence tree vs. shortest paths on the bundled case
scripts/benchmark_reactive.py full vs. reactive add on a synthetic ledger, same findings required
app.py                        Streamlit UI, binds to 127.0.0.1
tests/                        end-to-end, rules (positive/negative), evaluator, event ids, registry,
                              documents, LLM endpoint, prompt injection, quarantine, presets; mock LLM server
```

## Prompts

Extraction: `SYSTEM_PROMPT` in `alibi/extract.py`. Explanation, brief and text-to-Cypher:
`EXPLAIN_SYSTEM`, `BRIEF_SYSTEM`, `ASK_SYSTEM` in `alibi/agent.py`.

## Authorship and AI assistance

Author and developer: Olmos Turaev. He came up with the idea, set the requirements, made the design
decisions, developed the code, the demo case and the documents using an AI coding assistant as a tool,
reviewed and tested the results, and decided what is included. The developer reports that he supplied the original concept, product design, original code examples and documentation materials, and performed independent quality and performance checks alongside AI-assisted testing. According to the developer's revised self-assessment, the architectural contribution is approximately 60% human and 40% AI-assisted, while the contribution to technical solutions is approximately 30% human and 70% AI-assisted. A provisional, illustrative estimate of the overall development contribution is 60% human contribution and 40% combined assistance from Claude (including Claude Code) and ChatGPT. This overall split is not measured or independently verified and does not quantify source-code authorship, lines of code, hours worked, or legal ownership.

Detailed AI usage disclosure: [AI_USAGE.md](AI_USAGE.md). See also [AUTHORS.md](AUTHORS.md).

## Credits

- Graph storage and query: [Relate by Neo4j](https://github.com/relatedb/relate).
- Demo narration: synthetic voice (Piper TTS, `en_GB-cori-high`, trained on public-domain LibriVox recordings).
- Demo music and sound effects: generated by a script written for the video, no samples or third-party music.
- Fonts in the demo video: Source Sans and Source Code Pro (SIL Open Font License).

Built for the Relate by Neo4j Hackathon 2026.

## Conclusion — project status and commercial roadmap (2026-12-11)

**Community is a reproducible public hackathon submission, not a certified production forensic system.** It provides local graph-based investigation, a portable Relate case, deterministic contradiction checks, source grounding and quarantine, and Guided/Professional workspaces. Findings are investigative leads, never proof of wrongdoing.

Evidence: [clean-install CI](https://github.com/olmos2007/alibi/actions/runs/48689498602), [Linux/Windows regression CI](https://github.com/olmos2007/alibi/actions/runs/48689498493), and [browser/WASM verification](https://github.com/olmos2007/alibi/actions/runs/48689498458). These are tested pre-merge runs. The documented 100,000-transfer result is synthetic; it is not a real-document extraction benchmark or a competitor comparison. Mobile coverage, independent real-world validation, and production security/compliance are not established.

### Private research & enterprise development

Beyond the public Community edition, CONTRANEXIS maintains a separate private research and development repository focused on advanced enterprise capabilities and experimental technologies. Current research includes architectural and evidence-processing experiments, deterministic financial and access-record parsing, staged evidence integration with Relate, and semantic validation prototypes.

These research components are maintained separately from the public hackathon submission. They are experimental snapshots, not a fully integrated or production-ready Enterprise release. Their comparative performance and reliability have not yet been independently established. Further integration, independent validation, security assessment and rights clearance are required before commercial release.

The public Community edition is self-contained and does not require access to the private repository. Separately developed proprietary components are not distributed or licensed through the Community repository; existing MIT grants and third-party rights remain unchanged.

For collaboration and future development inquiries, contact the project founder, [Olmos Turaev](https://github.com/olmos2007).

**Rights:** Community remains MIT, including lawful commercial use, copying and distribution with required notices. Prior MIT grants and third-party rights survive any sale. Separately cleared proprietary extensions are not licensed by this repository. No claim to exclusive ownership of third-party components or independently developed ideas. Registration, trademark clearance and commercial release are pending. Any transaction must respect contest terms and applicable law.

## License

MIT, see [LICENSE](LICENSE). The demo case (`case_files/`, `demo_upload/`, `data/`) is synthetic:
all people, companies, accounts and events in it are invented.
