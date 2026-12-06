# Devpost submission text

**Name:** ALIBI

**Tagline (<= 200 chars):** Local forensic engine on Relate: raw case records in, one `case.rl` file out, deterministic Cypher
rules flag impossible travel, false alibis, ghost vendors and money loops.

**Built with:** relate, cypher, python, ollama, streamlit, pyvis, plotly

---

## Inspiration

Fraud and leak investigations are timeline work: who was where, when, and who paid whom. The usual LLM
approach, retrieval plus a summary, does not fit. A witness claim ("signed it at two in room 4B") and the
turnstile line that disproves it (`14:47:12 ALIEV R. MAIN-TURNSTILE-2 IN`) have no words in common, so
retrieval does not pair them, and the contradiction is a comparison of timestamps with offsets, not
something a summary should be trusted with. Money loops are worse: the cycle is spread across three
documents and four accounts.

The material is also the kind that must not leave the machine: interviews, bank records, badge logs.
An embedded graph database that lives in one file matches both constraints.

## What it does

- Parses each document with a local LLM into entities and time-anchored events. Every fact carries a
  verbatim quote that is checked against the source; facts whose quote is not found are flagged
  `grounded:false`.
- Stores everything in one Relate file, `case.rl`. Testimony and records are separate event types side
  by side; badge pairs become presence intervals; payments get a `PAID` projection between accounts.
- Runs 11 deterministic Cypher rules (no LLM): impossible travel, testimony vs. access log, ghost
  counterparties, circular money flows, alibi conflicts, contradictory accounts, conflicts of interest,
  split payments, exfiltration sequences, denials contradicted by records, kickback paths.
- Writes findings back into `case.rl`, then links them with `(:Finding)-[:CORROBORATES]->(:Finding)`
  when they share evidence, or share an entity plus a document or a day (R11).
- Accepts new documents at any time: extracted, merged into the existing graph, all rules re-run
  (~300 ms per document without LLM time), new findings marked NEW.
- Explains each finding with a local LLM that gets an evidence pack and must cite `[doc:line]`. It
  cannot create findings.

On the demo case it finds all 16 planted contradictions with no false positives (17 after the live
upload) and stays quiet on the planted decoys.

## How we built it

- Python, `relate-db` 1.5 embedded in-process; one `.rl` file per case, opened `read_only` outside
  build/detect.
- openCypher does the analysis: `datetime` with offsets and `duration` for intervals and precision
  windows, `point.distance` over gazetteer coordinates for travel speed, `PAID*3..6` cycles with a
  chronology filter on consecutive hops, `EXISTS {}` and `CALL () { ... UNION ... }` subqueries,
  `SHORTEST 1` for connect-the-dots.
- Ollama through its native `/api/chat` with explicit `num_ctx`; any OpenAI-compatible server also works.
- Streamlit UI with pyvis graph and plotly timeline.
- A hand-labelled reference extraction makes the build reproducible without a model and lets
  `alibi eval` score a model on both extracted events and resulting contradictions.
- 14 end-to-end tests, including a mock LLM server that injects a hallucinated quote and a duplicate
  entity id.

## Challenges we ran into

- **Mixed time zones.** The VPN appliance logs in UTC, the badge system in UTC+5, a flight lands in
  UTC+3. Offsets are preserved from extraction to storage. Read naively, the admin's VPN session from
  his Istanbul hotel lands inside his flight; a test rebuilds the case with naive times to show the
  false positive appears.
- **Hotel stays vs. alibis.** A hotel stay should not rule out a meeting across town. Intervals carry a
  scope: flights and on-site intervals exclude every other site, hotel stays only other cities.
- **Vague testimony.** "Around six" is a window, not 18:00:00. Claims carry `precision_min`, and the
  rules compare windows.
- **Grounding.** Mapping model output to exact source lines: exact match first, then 2-3 line windows,
  then a fuzzy line match with a fixed threshold. Anything below it is flagged, not silently accepted.
- **Ollama truncation.** The OpenAI-compatible endpoint silently cuts long prompts to the default
  context; switching to the native API with `num_ctx` fixed it.

## Accomplishments

- 16/16 planted contradictions, 0 decoys flagged; 11 rules run in ~26 ms on this case.
- The whole case (documents, graph, findings) is one ~420 KB file that can be committed, diffed and
  handed over.
- Every finding traces to a document and a line.

## What we learned

A graph per case is as cheap with Relate as a spreadsheet per case. Cypher works well for forensic
rules: each rule reads close to the question an investigator would ask.

## What's next

- Cross-referencing several cases (shared people, accounts and devices across `.rl` files).
- PDF/OCR ingestion with table parsing for scanned bank statements and registry extracts.
- More rules: duplicate invoices, Benford checks on ledgers, shared-device and shared-IP identity links.
- Court-ready evidence export: finding -> event -> document -> line -> SHA-256.
