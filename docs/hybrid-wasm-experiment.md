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
Ollama. The workflow publishes the static demo and screenshots as a CI artifact;
it does not deploy GitHub Pages automatically.

See the [Relate search reference](https://relatedb.ai/docs/reference/cypher/search/)
and [WASM API](https://relatedb.ai/docs/reference/api/wasm/).

## Evidence limits

Thresholds are initial engineering defaults; no claim of improved investigative
accuracy, multilingual recall, or independent fault tolerance is made without
a labeled evaluation. Next evaluate precision@k, recall@k, irrelevant neighbors,
and retrieval under component faults, versus direct token retrieval, on frozen
queries and independently judged relevant events. Search is not a substitute
for running or repairing the deterministic rules.
