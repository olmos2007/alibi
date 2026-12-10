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
