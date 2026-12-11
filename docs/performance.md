<!-- CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment variables and file formats keep the old name for compatibility. -->

# Performance diagnosis and verification

Baseline commit 3ff570c, CI run [48502779833](https://github.com/olmos2007/alibi/actions/runs/48502779833).
Sparse synthetic booked transfers, one planted 3-hop cycle, Ubuntu/Python 3.12/Relate 1.5.0.

| Events | Build | Rules | Integrity | Total | Verdict |
|---:|---:|---:|---:|---:|---|
| 1,000 | 5.706 s | 0.040 s | 1.718 s | 7.781 s | PASS |
| 10,000 | 49.437 s | 0.281 s | 176.071 s | 226.604 s | PASS |
| 100,000 | 700.494 s | 2.574 s | unfinished | 900.134 s | TIMEOUT |

The correlated PAID-to-PAYMENT existential query is a plausible source of quadratic
work; the previous run did not profile individual integrity checks, so this is a
hypothesis pending controlled measurement. The new check reads payment IDs once
and verifies every account-to-account PAID edge against that set. NULL and each
invalid edge are still violations. No rule or check is removed. In quote verification
an exact occurrence on the recorded line is sufficient under the original preference
semantics; all other cases retain the original multiline/fuzzy search. Normalization
reuses per-document whitespace-normalized lines. The fresh structured build uses
one transaction before the existing atomic publication. Other import modes are unchanged.

Tests compare old/new results, including wrong lines, repeated and fuzzy quotations,
missing payment IDs, non-payment events, NULL and failure rollback. Existing tests
remain in the matrix. The benchmark now records individual check and build phases
and compares the original and optimized PAID check on the same 1k graph. Wall time
at 1k includes the legacy comparison; compare the named build/integrity phases.
Timeouts remain failures. No change to the timeout budgets.

The optimization has O(number of payment events + PAID edges) expected membership
work and O(number of payment IDs) auxiliary memory, rather than a correlated scan.
Actual database read costs and memory must be measured. Performance claims are
limited to completed benchmarks, not dense real-world cases or LLM ingestion.

## Recheck and second optimization (2026-12-10)

Run [48520039859](https://github.com/olmos2007/alibi/actions/runs/48520039859) on 99e3eeb:
1k: 2.206 s build, 0.027 s integrity; 10k: 37.076 s build, 0.312 s integrity,
38.452 s total. 100k: timeout in graph writing, after 71.037 s normalization.
The 1k comparison of the legacy and indexed PAID check on the same graph was
1.220 s vs 0.006 s with identical results. All 465 regression tests passed.
The single large structured transaction increased 10k RSS from 238825472 to
399474688 bytes, and database size from 17018880 to 39084032 bytes. This is a
real tradeoff, not a successful 100k test.

The second revision bounds structured write transactions to one document and
uses batches of 256 simple account and payment rows. Source properties are
generated from the same event parameter mapping and Cypher statement as the row
writer. Normalization, validation, quote checks, quarantine, enrichment and
R1–R10 are unchanged. Other document sources and incremental imports retain the
existing writer. Temporary fresh files remain unpublished until successful
completion; a failed build discards the temporary file. No timeout increase.
New parity test compares domain nodes, edge properties, counts, findings,
provenance and integrity across the actual row and batch writers.
Build instrumentation separately records entity writing, document writing
and enrichment. The benchmark remains sparse and synthetic.

### Result

Run [48545388956](https://github.com/olmos2007/alibi/actions/runs/48545388956) on 3d3cdc5.
Same workload and timeouts as the baseline; all three sizes completed and passed the
correctness gate (every event stored, one R4 finding, nothing held back, integrity ok).

| Events | Build | Rules | Integrity | Total | Peak RSS | Case file | Verdict |
|---:|---:|---:|---:|---:|---:|---:|---|
| 1,000 | 0.919 s | 0.029 s | 0.027 s | 2.269 s | 81 MB | 3.9 MB | PASS |
| 10,000 | 13.524 s | 0.238 s | 0.362 s | 15.102 s | 245 MB | 39.1 MB | PASS |
| 100,000 | 144.708 s | 2.829 s | 3.522 s | 157.368 s | 1,735 MB | 147.1 MB | PASS |

The 1k total includes the legacy comparison (1.056 s). At 100k, reading and normalising
the rows takes 91.8 s of the build, writing the graph 52.6 s. Memory is the cost: about
1.7 GB at 100k. The 10k case file is still larger than at the baseline (17.0 MB).
One run per size on shared CI runners, so small differences between runs mean nothing.

## Hybrid, WASM and bounded acceleration (2026-12-11)

Verified pre-merge head `9d6c3b2`: [load run](https://github.com/olmos2007/alibi/actions/runs/48689498549), [component and WASM gate](https://github.com/olmos2007/alibi/actions/runs/48689498458), [regression](https://github.com/olmos2007/alibi/actions/runs/48689498493).

| Sparse synthetic transfers | Total (previous) | Total (current) | Peak RSS current |
|---:|---:|---:|---:|
| 1,000 | 2.269 s | 2.170 s | 85,614,592 B |
| 10,000 | 15.102 s | 11.939 s | 239,800,320 B |
| 100,000 | 157.368 s | 82.743 s | 1,790,779,392 B |

All three passed. At 100k: normalization 35.238 s; graph write/publish 38.024 s.
Total decreased 47.4% between runs, but runner variation and simultaneous changes preclude causal attribution; peak memory increased versus the earlier 100k run.

Controlled component comparisons (median of three repetitions per configuration, same inputs):
| Component | Baseline | Optimized | Speedup |
|---|---:|---:|---:|
| Hybrid index + rank, 100 events | 33.495 ms | 7.941 ms | 4.22× |
| Hybrid index + rank, 500 events | 161.072 ms | 32.467 ms | 4.96× |
| Hybrid index + rank, 2,000 events | 656.348 ms | 123.517 ms | 5.31× |
| Read-only preview, 1 vs 4 workers | 125.660 ms | 65.187 ms | 1.93× |
| Raw structured parser, cold vs warm | — | — | 3.00× |

The component benchmark checked identical ranking/findings/parser output. The
preview does not publish findings or recompute R10. The raw parser cache is
not an LLM or full-ingestion cache. The WASM bridge tested 11 R1–R9 query row
counts and event-ID sets on a bundled fictional graph and recalculated R10
on exported native findings; six separate R4 cases agreed. It is not complete
browser ingestion, arbitrary case portability or full output equivalence.

The CI gate reported 12 focused tests passed and the Linux Python 3.14 matrix
job reported 500 tests passed. All 11 pre-merge CI jobs passed. Raw benchmark JSON,
browser screenshots and built demo are in the [artifact](https://github.com/olmos2007/alibi/actions/runs/48689498458/artifacts/16475951855).
