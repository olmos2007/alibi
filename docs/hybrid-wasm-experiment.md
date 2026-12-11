# Experimental balanced hybrid retrieval and browser R4 parity

This branch leaves the existing R1–R10 pipeline authoritative. The hybrid
retriever reads admitted, grounded source records; it never writes a finding,
modifies the source case, or converts relevance into probability of guilt.

## Balance policy (initial parameters, not calibrated)

* At most 2,000 admitted events and 6,000 source records; larger cases are
  explicitly unsupported rather than silently sampled.
* Literal token overlap and cosine similarity of a transparent 12-topic
  English/Russian/limited Uzbek domain vocabulary. This is a concept vector,
  not a learned multilingual embedding. Native Relate fulltext/vector ranking
  supplies small ranking bonuses; local token/concept ranking is a fallback.
* Direct candidates require lexical overlap or concept cosine >= 0.55, and
  combined score >= 0.20. Scores are relevance, not confidence.
* Expand only the five best direct hits, at most two additional hits per seed.
  A shared entity must link 2–12 indexed events. One shared entity requires
  topical similarity; two shared non-hub entities can suffice. No recursion.
  This is one event-to-event expansion via an entity (two physical graph edges).
  Graph-context score is multiplied by 0.60. At most ten results overall.
* Cross-reference stored findings, but do not claim independent confirmation.
  Missing results do not refute a rule. Missing graph/index components are
  explicitly reported; retrieval can fall back to local ranking. A missing or
  unreadable shared case is not covered by this fallback.
* No new dependencies for desktop. Search is opt-in and the experimental
  search failure cannot change the original rules.

## Browser

The browser worker uses the pinned @relate/relate-wasm 1.5.0 package, a temporary
in-memory graph and a generated fixture containing the existing R4_LOOP Cypher
and its parameters. Three fictional amounts, open and closed each, are compared
to the native query and the complete native challenge pipeline. This is six
small R4 parity scenarios, not general R1–R10 or .rl format parity. No upload or
Ollama. The workflow publishes the static demo and screenshots as a CI artifact.
The R4 lab now lives at `web-demo/r4.html`; `web-demo/index.html` is the case explorer, which
`.github/workflows/pages.yml` publishes to GitHub Pages after the same browser checks.

See the [Relate search reference](https://relatedb.ai/docs/reference/cypher/search/)
and [WASM API](https://relatedb.ai/docs/reference/api/wasm/).

## Evidence limits

Thresholds are initial engineering defaults; no claim of improved investigative
accuracy, multilingual recall, or independent fault tolerance is made without
a labeled evaluation. Next evaluate precision@k, recall@k, irrelevant neighbors,
and retrieval under component faults, versus direct token retrieval, on frozen
queries and independently judged relevant events. Search is not a substitute
for running or repairing the deterministic rules.

## Extended rule bridge and performance experiments

The R4-only page remains unchanged. A second page, `web-demo/full.html`, uses
a typed JSON projection generated **only from the bundled fictional case**.
The exporter verifies source integrity and rejects facts flagged by the native
guard. It preserves event IDs and date/datetime types, rebuilds the graph in
a disposable worker and executes the existing 11 rule subqueries for R1–R9.
The parity gate compares row counts and per-row event-ID sets. R10 is recomputed
on the exported native findings and compared by relationship properties.
This does not port native finding rendering, ingestion, the full audit trail,
quarantine mutation, arbitrary case upload or local LLM execution. No real-case
data is published. A worker timeout terminates the experiment, never reports
partial success. Rule hashes are included.

Hybrid index construction now uses parameter batches of 128 rather than a
statement per record and reuses concept vectors in ranking. The benchmark
compares batch sizes 1 and 128 on identical 100/500/2,000-event synthetic inputs,
three repetitions each, verifies native retrieval and identical final ranking.
It measures index construction plus ranking, not ingestion or full case analysis.
Native extraction also reuses the already computed per-document digit string
instead of scanning the entire document per event; field checks are unchanged.
All speed claims require actual CI measurements.

## Bounded acceleration (opt-in)

- `python -m alibi build --source structured_ledger --cases demo_ledger --out local-test.rl --workers 4`
  reads independent files concurrently in bounded ordered windows. The registry,
  evidence validation, enrichment and writes remain sequential. The add command
  accepts the same optional workers flag. Default behavior is unchanged.
- `AccelerationContext` can be passed to repeated Python builds for a bounded
  process-local exact-content structured parser cache. The raw parser result
  is copied on hit and normalized and validated anew. Failed parses are never
  cached. No persistence, no cache of final findings; 16 entries/8 MB serialized
  payload budget by default, not an RSS guarantee.
- `run_rules(db, acceleration=context)` optionally reuses raw R4 round-trip
  query rows only on the same connection if the complete ordered Account/PAID/
  HOLDS projection and rule hash are unchanged and the result is unambiguous.
  It is an experimental repeated-evaluation API, not automatic cross-import
  incremental R1–R10. Other subqueries and source lookup still run normally;
  R10 is recomputed at normal publication. Clear the context when done.
- `python -m alibi preview --case case.rl --workers 4` copies and hashes a
  bounded persistent case, verifies integrity and the native guard, then runs
  R1–R9 on separate read-only connections. Failed worker execution discards
  partial results and reruns all queries sequentially. Results are snapshot
  previews, not stored findings; use ordinary detect for authoritative
  publication and R10. Snapshot limit is 256 MiB, maximum four workers.
- CI compares sequential and parallel findings, invalidates the R4 cache after
  financial changes, checks source hashes and simulates a failed worker.
  Benchmarks report actual elapsed times even if acceleration is slower.

## Verified pre-merge results (2026-12-11)

At head `9d6c3b2`, all 11 CI jobs passed. The component gate passed 12 focused tests,
all 11 native/WASM rule-query comparisons, R10 link comparison on exported native findings,
and all six separate R4 scenarios. Controlled benchmarks: batch indexing/ranking 4.22×–5.31×,
raw parser warm/cold 3.00×, read-only preview one/four workers 1.93×. See
[performance report](performance.md), [CI](https://github.com/olmos2007/alibi/actions/runs/48689498458)
and [built browser demo](https://github.com/olmos2007/alibi/actions/runs/48689498458/artifacts/16475951855).
The merged main branch requires its own CI confirmation. These results do not broaden the scope of the experiments.
