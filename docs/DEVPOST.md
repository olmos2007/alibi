# Devpost submission text

**Name:** ALIBI — local forensic & audit graph agent

**Tagline (≤ 200 chars):** Turns messy case documents into one local Relate graph and breaks alibis with hard Cypher
rules: impossible travel, testimony vs. turnstiles, ghost vendors, money loops, kickbacks.

**Built with:** relate, cypher, python, ollama, streamlit, pyvis, plotly

---

## Inspiration
Fraud and leak investigations are mostly timeline work: who was where, when, and who paid whom.
The evidence is also the data you are least allowed to send to a cloud service: interview transcripts,
bank records, badge logs, personal data. Investigators end up with spreadsheets and sticky notes.
We wanted the graph an investigator draws on a whiteboard, built automatically, checkable line by line,
and running on an air-gapped laptop. An embedded graph database that is a single file is exactly that.

## What it does
* **Reads** 30 messy documents (interviews, statements, turnstile exports, workstation and VPN logs, bank
  statements, SWIFT copies, ERP audit trails, company registers, a hotel folio, a flight record, a chat) with a
  **local** LLM and extracts people, organisations, accounts, devices and time-anchored events. Each fact keeps its
  verbatim quote, and the quote is verified against the source.
* **Stores** everything in **one Relate file, `case.rl`**: testimony and records side by side, presence as intervals
  (derived from badge pairs by a Cypher step), money as a `PAID` projection.
* **Detects**, with **11 deterministic Cypher rules** and no LLM: impossible travel, testimony vs. access log,
  ghost counterparties, circular money flows, alibi conflicts, contradictory accounts, undeclared conflicts of
  interest, split payments, exfiltration sequences, denials contradicted by records, and kickback paths back
  to the approver. Findings are written **back into the same file**.
* **Corroborates:** a meta-rule (R11) links findings that share evidence, or share people together with documents
  or a day, as `(:Finding)-[:CORROBORATES]->(:Finding)`, so separate anomalies read as one story.
* **Grows:** drop a new document into the UI. It is extracted locally, merged into the existing graph, all
  rules re-run in milliseconds, and the new anomalies are marked NEW on the list, graph and timeline.
* **Explains:** a local agent receives an evidence pack (events + quotes + line numbers) and writes a short cited
  explanation, including the most likely innocent explanation and the next step. It also produces a case brief,
  a suspect board and shortest "connect the dots" paths, and answers questions via read-only text-to-Cypher.
* **Shows** it all in a minimal UI: findings, graph, per-day timeline, suspects, highlighted sources.

On the demo case it finds all **16 planted paradoxes** with **0 false positives** (17 after the live upload), including staying quiet on traps
like a VPN log written in UTC that a naive engine would misread.

## How we built it
* **Relate** (`relate-db` 1.5) embedded in Python; one `.rl` file per case, opened `read_only` everywhere except build/detect.
* Cypher features doing the heavy lifting: `datetime` with offsets and `duration` arithmetic for intervals and
  precision windows, `point.distance` for travel speed, variable-length `PAID*3..6` cycles with an
  `all(... rs[i].at <= rs[i+1].at)` chronology filter, `EXISTS {}` / `CALL () { … UNION … }` subqueries,
  pattern comprehensions, and `SHORTEST 1` for connect-the-dots.
* Extraction through any OpenAI-compatible endpoint (default Ollama on localhost), JSON mode, alias-based entity
  resolution, time-zone normalisation, and quote grounding.
* A hand-labelled reference extraction makes the build reproducible without a model and lets `alibi eval`
  score any model's extraction.
* 14 end-to-end tests, including a mock LLM server (OpenAI-compatible and Ollama-native) that injects a hallucinated
  quote and a duplicate entity id, and an incremental-upload test.
* `alibi eval` rebuilds the case from a model's extraction and scores both the events and the contradictions,
  then writes the numbers into the README.

## Challenges we ran into
* **Time zones.** One log is in UTC, one is local, a flight lands in another zone. Every timestamp keeps its
  offset all the way into Relate; a test rebuilds the case with naive times to prove the trap matters.
* **Vague testimony.** "Around six" is not 18:00:00. Every claim carries a precision window, and the rules compare windows, not points.
* **Not every hotel stay is an alibi.** Intervals carry a scope: a flight or a badge interval rules out every
  other site; a hotel stay only rules out other cities.
* **Keeping the LLM honest.** The model never decides what is suspicious, and every fact it extracts must be
  found verbatim in the source.

## Accomplishments that we're proud of
* All 16 paradoxes found and 0 decoys flagged; the rules run in tens of milliseconds on this case, with no model in the detection loop.
* The whole case (documents, graph, findings) is one 420 KB file you can commit, diff and hand over.
* Every finding traces back to a document and line number.

## What we learned
Relate makes "a graph per case" as cheap as "a spreadsheet per case". Cypher turned out to be a good
language for forensic rules: each rule reads like the question an investigator would ask.

## What's next
* More rules: duplicate invoices, Benford checks on ledgers, shared-device and shared-IP identity links.
* Watch a folder instead of uploading by hand.
* Vector search over the source quotes in the same `.rl` file, so findings can point to similar passages.
* Export of a court-ready evidence table (finding → event → document → line → SHA-256 of the document).
