# ALIBI — a local forensic & audit graph agent on Relate

> Point it at a folder of messy case documents (interview transcripts, bank statements, access-control
> logs, contracts, chat exports). It builds **one `case.rl` file**, a time-anchored graph of facts,
> and then **breaks alibis**: hard Cypher rules find temporal, spatial and financial contradictions
> without any LLM in the loop, and link the findings that corroborate each other. A local agent then
> explains each one, citing the exact source line. New evidence can be dropped in at any time; the graph
> grows and the new anomalies light up.

*"The witness says he signed the contract at 14:00 in the office, but his badge first entered the
building at 14:47."* &nbsp;·&nbsp; *"The company paid a vendor four days before the vendor existed."*
&nbsp;·&nbsp; *"His login copied the file while he was on a plane to Istanbul."*

![Findings](docs/screenshots/01_findings.png)

**Demo video (1:50, narrated):** [`docs/demo_voiceover.mp4`](docs/demo_voiceover.mp4)
&nbsp;·&nbsp; script and timecodes: [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md)

---

## Why this needs an embedded graph database

Forensic material is the data you are **least allowed to upload**: witness statements, payroll,
bank records, personal data. Investigators work on air-gapped laptops. Relate fits that constraint well:

| Need | How Relate covers it |
|---|---|
| No server, no cloud | `pip install relate-db`, embedded in the Python process |
| The case must travel as an exhibit | the whole graph is **one file, `case.rl`**, committed in this repo; hand it to a colleague, diff it, archive it |
| Investigators think in connections | `MATCH (p)<-[:INVOLVES {role:'approver'}]-(a)-[:INVOLVES {role:'payee'}]->(v)<-[:DIRECTOR_OF]-(q)-[:RELATED_TO]-(p)` reads like the question itself |
| Time is the evidence | native `datetime` with offsets, `duration` arithmetic, interval logic in Cypher |
| Evidence arrives in pieces | new documents are merged into the same file and all rules re-run in milliseconds |
| Findings must be reproducible | the rules are Cypher text and the findings (and their corroboration links) are written **back into the same file** |
| The LLM must stay local | extraction and explanation run against Ollama / LM Studio / llama.cpp on `localhost` |

## Quick start (2 minutes, no LLM needed)

```bash
git clone https://github.com/olmos2007/alibi.git && cd alibi
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

streamlit run app.py          # opens the prebuilt case.rl (30 documents, 104 events, 16 findings)
```

Then try live ingestion: in the sidebar under **Add evidence**, upload
`demo_upload/31_bank_statement_rustam_aliev_personal_2026-04.txt` and press **Ingest → re-run rules**.
A 17th finding appears, marked **NEW** in the list and outlined in yellow on the graph: money paid to the shell
vendor came back to the approver's personal account through two routes (R12). R11 shows it is corroborated by 7 earlier findings.

CLI equivalents:

```bash
python -m alibi detect -v                                          # run the rules, write findings into case.rl
python -m alibi add demo_upload/31_*.txt                           # add evidence, report NEW findings
python -m alibi brief                                              # case brief + who the findings point to
python -m alibi path org:caspian_route_logistics person:rustam_aliev   # shortest chain of facts
python -m pytest -q                                                # 14 end-to-end tests
```

## Full pipeline with a local LLM (Ollama)

```powershell
.\scripts\benchmark_ollama.ps1 qwen2.5:14b        # Windows / PowerShell
./scripts/benchmark_ollama.sh llama3.1:8b         # macOS / Linux
```

The script pulls the model, extracts all 30 documents (`build --source llm`, cached per model in
`data/extracted/<model>/`), builds `data/case_<model>.rl`, runs `eval`, and writes a row into the table
below. Manual equivalent:

```bash
export ALIBI_LLM_BASE_URL=http://localhost:11434/v1 ALIBI_LLM_MODEL=qwen2.5:14b
python -m alibi build --source llm --cache data/extracted/qwen --out data/case_qwen.rl
python -m alibi eval  --cache data/extracted/qwen --label "qwen2.5:14b (Ollama)" --write-readme
python -m alibi explain                     # attach cited explanations to every finding
python -m alibi ask "Who approved payments to companies registered after the payment date?"
```

For Ollama, ALIBI uses the native `/api/chat` endpoint with an explicit context window
(`ALIBI_LLM_NUM_CTX`, default 16384). Through the OpenAI-compatible endpoint, Ollama would silently
truncate the extraction prompt to its small default context.

### Extraction quality

`eval` scores the model's extraction against the hand-labelled reference (`data/ground_truth.json`):
**events** match on document + kind + time (±2 min, time zone aware) + a shared participant. Then the
case is rebuilt from the model's extraction alone and the rules run on it, so **contradictions** are scored
too: did the engine still find the 16 planted paradoxes, and nothing else?

<!-- EVAL:START -->
| Extraction | Events precision | Events recall | Events matched | Ungrounded quotes | Contradictions precision | Contradictions recall | Contradictions found | Measured |
|---|---|---|---|---|---|---|---|---|
| reference extraction (sanity check, not a model) | 1.000 | 1.000 | 99/99 | 0 | 1.000 | 1.000 | 16/16 | 2026-12-05 |
<!-- EVAL:END -->

The first row is the reference itself run through the full pipeline, a sanity check of the scorer, not a
model result. Rows for models are added by the benchmark script on the machine that runs the model.

## How it works

```mermaid
flowchart LR
  A[documents] -->|local LLM, JSON mode| B[raw facts per doc]
  B --> C{normalise}
  C -->|entity resolution by alias| D
  C -->|time zones -> ISO with offset, precision ±min| D
  C -->|quote must exist in source -> grounded / ungrounded| D
  D[(case.rl · Relate)] -->|Cypher enrichment: on-site intervals from badge pairs, money-flow projection| D
  D -->|11 deterministic Cypher rules| E[Findings written back into case.rl]
  E -->|R11: shared evidence / people / documents / time| E
  E -->|evidence pack: events + verbatim quotes + line numbers| F[local agent explains, cites sources]
  N[new document uploaded] -->|same pipeline, merged into the existing graph| D
  D --> G[Streamlit: findings · graph · timeline · suspects · sources · ask]
```

**The LLM only reads; the rules judge.** The model converts prose into facts. A fixed set of
Cypher queries decides what is contradictory. The agent explains a finding but cannot create one,
and it must cite `[document:line]` for every sentence.

### Graph schema

```
(:Event {kind, at: datetime, end_at, precision_min, basis: 'record'|'testimony', topic, amount, physical, interval_scope})
   -[:INVOLVES {role}]->(:Person|:Organization)        roles: holder, credential, signer, attendee, approver, payee ...
   -[:AT]->(:Location {lat, lon, city, access_controlled})
   -[:ON_DEVICE]->(:Device)   -[:TOUCHES]->(:File)   -[:CONCERNS]->(:Contract)
   -[:FROM_ACCOUNT|TO_ACCOUNT]->(:Account)
   -[:CLAIMED_BY]->(:Person)                           who said it (testimony only)
   -[:DENIES {relation}]->(entity)                     "I have no connection to her"
   -[:SOURCED_FROM {quote, line, grounded}]->(:Document {path: 'case_files/...', sha256})
(:Account)-[:PAID {amount, at}]->(:Account)            projection for money-flow search
(:Person)-[:RELATED_TO|OWNS|DIRECTOR_OF|EMPLOYED_BY]->(...)   (:Person|:Organization)-[:HOLDS]->(:Account)
(:Device)-[:ISSUED_TO]->(:Person)
(:Finding {rule, severity, title, explanation, first_seen, corroborations})
   -[:EVIDENCE]->(:Event)   -[:IMPLICATES]->(entity)   -[:CORROBORATES {score, shared_events, entities, documents}]-(:Finding)
(:CaseMeta {last_ingest_at, last_ingest_docs, last_new_findings})   which findings the last upload produced
```

Two modelling choices make the rules simple:
* **Testimony is data, not truth.** A claimed signing is a `SIGNATURE` event with `basis:'testimony'`
  and a `CLAIMED_BY` edge. Records and claims live side by side in the graph, so each can be checked against the other.
* **Presence is an interval.** `BADGE_IN`/`BADGE_OUT` pairs are turned into `ON_SITE` intervals by a
  Cypher enrichment step; flights and hotel stays are intervals too, each with a *scope* (`site` or `city`).

### The anomaly engine (`alibi/rules.py`)

| # | Rule | Question it answers | Fires in the demo case on |
|---|---|---|---|
| R1 | Impossible travel | Do two *records* put a person in two places faster than an airliner could fly? | "in-person" filings in Tashkent 10:20 and Dubai 11:00 GST, 2,228 km apart in 100 min |
| R2 | Testimony vs access log | Does someone claim presence (or a departure time) that the turnstiles rule out? | "signed at 14:00 in room 4B", but first badge-in was at 14:47 |
| R3 | Ghost counterparty | Contract, payment or onboarding before the company was registered? | 6 dealings with Kestrel before 16.03 |
| R4 | Circular money flow | Does money leave an account and return through intermediaries, hops in time order? | AFG → Kestrel → Ostrava → Bluewater → AFG in 19 days, booked as revenue |
| R5 | Alibi conflict | Is a person placed somewhere while a record (flight, hotel stay, on-site interval) puts them elsewhere? | Timur's login copies the file while he is on flight SL371 |
| R6 | Contradictory accounts | Do statements about the same event disagree on time or place? | three versions of the contract signing |
| R7 | Undeclared conflict of interest | Did the approver pay a company run by a relative? | approver's sister-in-law is Kestrel's director |
| R8 | Split payments | Several payments to one payee, each 90–100% of the approver's limit? | 49,800 / 49,500 / 49,900 against a 50,000 limit |
| R9 | Exfiltration sequence | Confidential file opened, then USB storage mounted on the same machine within 15 min? | Timur's login, Rustam's USB stick |
| R10 | Denial vs record | Did someone deny a relationship, ownership or possession that records show? | "I don't use USB drives", but the asset register shows one issued to him |
| **R11** | **Corroboration graph** (meta-rule) | Do two findings rest on the same evidence, or on the same people **and** the same documents or day? | 25 `CORROBORATES` links; strongest R7↔R8 (same three approvals), R5↔R9 (the login during the flight is the exfiltration session) |
| **R12** | **Kickback path** | Does money paid to a vendor flow back, hop after hop in time order, to the person who approved it? | only after uploading doc 31: Kestrel → Ostrava → Rustam, and Kestrel → Ostrava → Bluewater → Rustam, USD 16,800 |

R11 deliberately needs **two** independent overlaps unless the findings share evidence: the main suspect
appears in most findings, and that alone proves nothing. Each link stores its score and its reasons, and the UI shows them.

### Decoys (things a naive engine would flag)

* **UTC vs local time.** The VPN log is in UTC. Read as Tashkent time, Timur's legitimate VPN login
  from his Istanbul hotel would fall *inside* his flight. `test_utc_trap_would_fool_a_naive_engine`
  proves the trap is real by rebuilding with naive times.
* **Hotel ≠ the only place in a city.** The CFO attends a meeting at the Almaty branch during her Almaty
  hotel stay. Stays have `city` scope, flights and badge intervals have `site` scope.
* **One payment just under the limit is not splitting** (Tashkent Pallet Works, 48,000).
* **Vague but honest testimony.** "Left at about four" vs badge-out 16:20, "came in around nine" vs 09:01.
* **A salary is not a kickback.** Doc 31 also contains the approver's normal salary from AFG; R12 only
  follows money that starts at the vendor he approved.

### Adding evidence (`alibi/pipeline.py: ingest_new`)

The uploaded file is extracted (local LLM, or a cached/reference extraction when no model is running). Its
entities are resolved against everything already in the graph and merged into the same `case.rl`. Then
enrichment and all rules re-run, and the findings that did not exist before are stored in a `CaseMeta` node,
so the NEW markers survive a reload. LLM explanations of earlier findings are kept. Re-adding an
unchanged file is a no-op (SHA-256).

### The agent (`alibi/agent.py`)

* **Evidence pack:** for each finding, the graph returns every evidence event with its time zone, place,
  basis, claimant, and the verbatim source quote with its line number.
* **Explain:** the local LLM writes 3–5 sentences: what collides, why it matters, the most likely innocent
  explanation and how to test it, and the next investigative step. Every sentence carries a `[doc:line]` tag.
* **Case brief + suspect board:** a severity-weighted list of who the findings point to. It is a lead list, not a verdict.
* **Connect the dots:** `SHORTEST` path over fact relationships only. For example: *Caspian Route paid
  USD 40,000 to Ostrava Trading FZE → Malika Yusupova owns Ostrava → Rustam Aliev is related to Malika*.
* **Ask the case:** natural language → read-only Cypher. Write clauses are refused and the file is opened `read_only=True`.

### Safety nets in extraction

* **Grounding:** every event or relation quote is searched for in the source document. If it is not found,
  the fact is marked `grounded:false` (a test plants a hallucinated quote and checks it is caught).
* **Entity resolution:** "R. Aliev", "r.aliev", "ALIEV R." and "Aliev Rustam Bakhtiyorovich" resolve to one node.
* **Time zones:** every timestamp is stored with its offset. Date-only facts get ±12 h precision.
* **Portable case file:** documents are stored with repo-relative paths (`case_files/...`) and a SHA-256.
* **Gazetteer:** `config/gazetteer.json` holds coordinates for the investigator's known places, so travel
  feasibility is computed offline.

## The demo case: "The Kestrel Ledger"

A fictional logistics company in Tashkent, Aurelis Freight Group, discovers its confidential tariff
file in a competitor's bid. The leak investigation leads into the procurement department.
30 documents plus one for the upload demo: interviews, a written statement, turnstile exports,
workstation and VPN logs, an IT asset register, a chat export, bank statements, SWIFT copies, ERP audit
trails, state and free-zone register extracts, a hotel folio, an airline record, a calendar export.
All people, companies, accounts and places are fictional.

Spoilers: [`docs/CASE_DESIGN.md`](docs/CASE_DESIGN.md) lists every planted paradox and decoy.

| | |
|---|---|
| ![Evidence](docs/screenshots/02_finding_evidence.png) | ![Timeline](docs/screenshots/03_timeline.png) |
| ![Upload](docs/screenshots/07_upload_new_finding.png) | ![Corroboration](docs/screenshots/08_new_finding_corroborated.png) |
| ![Graph with NEW finding](docs/screenshots/09_graph_new_highlight.png) | ![Sources](docs/screenshots/05_sources.png) |

## Repository layout

```
case.rl                     the built case graph (Relate single-file store), findings + R11 links included
case_files/                 30 source documents
demo_upload/                document 31, for the live-ingestion demo
config/gazetteer.json       known locations with coordinates
data/ground_truth.json      hand-labelled extraction (LLM output format): reproducible builds + eval
data/ground_truth_extra.json   reference extraction for demo_upload/ (used only without an LLM)
alibi/extract.py            extraction prompt, normalisation, entity resolution, quote grounding
alibi/llm.py                local LLM client: Ollama native API or any OpenAI-compatible server
alibi/graph.py              writes to Relate + Cypher enrichment (on-site intervals, PAID projection)
alibi/rules.py              R1-R12 (R11 = corroboration) + Finding write-back
alibi/pipeline.py           build from scratch, or ingest_new() into an existing case
alibi/agent.py              evidence packs, explanations, case brief, suspect board, paths, ask
alibi/evaluate.py           event + contradiction precision/recall; writes the README table
alibi/expected.py           the planted paradoxes, matched by rule + title pattern
scripts/benchmark_ollama.*  one-command model benchmark (PowerShell / bash)
app.py                      Streamlit UI (binds to 127.0.0.1 only); uploads land in uploads/
tests/                      14 end-to-end tests + a mock server (OpenAI-compatible and Ollama-native)
```

## Prompts

As the hackathon asks: the extraction prompt is `SYSTEM_PROMPT` in `alibi/extract.py`; the explanation,
brief and text-to-Cypher prompts are `EXPLAIN_SYSTEM`, `BRIEF_SYSTEM` and `ASK_SYSTEM` in `alibi/agent.py`.

## Limitations

* The reference extraction was labelled by hand. The rules only see what extraction gives them, so a
  model's quality shows up directly in the contradiction recall in the table above.
* Travel feasibility needs coordinates. Places missing from the gazetteer are skipped by R1.
* Findings are leads for a human investigator, not conclusions about guilt.

## Credits

* Graph storage and query: [Relate by Neo4j](https://github.com/relatedb/relate).
* Demo narration: synthetic voice generated offline with [Piper TTS](https://github.com/rhasspy/piper),
  voice `en_US-ljspeech-high`, trained on the public-domain LJ Speech dataset.
* All people, companies, accounts and places in the demo case are fictional.

Built for the Relate by Neo4j Hackathon 2026.
