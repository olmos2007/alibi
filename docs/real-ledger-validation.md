# Public Stellar mainnet replay — 2026-12-11

**Scope:** structural R4 round-trip event participation, not fraud classification, financial advice, or live LLM extraction. Source: [Stellar Horizon payments](https://horizon.stellar.org/payments). Account aliases in the adapted input preserve equality, not identity. No accusation is made about any account.

The first 4,000-operation attempt failed the minimum compatible input gate (6 accepted). The second, fixed 40,000-operation snapshot passed the import and oracle comparison at pre-merge commit `76d44a8`. The exact executed merge-ref commit reported in the log was `aa07924d301141622dc80654757a94b8bfd8cbc2`.

| Metric | Observed |
|---|---:|
| Raw operations downloaded | 40,000 |
| Not successful native payment | 4,768 |
| Outside exact-cent format | 35,039 |
| Unsupported/self-account | 122 |
| Ambiguous same-day signature | 17 |
| Accepted/stored | 54 |
| Distinct accounts | 63 |
| Quarantined | 0 |
| Integrity | PASS |
| Oracle positives | 0 |
| TP / FP / FN / TN | 0 / 0 / 0 / 54 |
| Precision / recall / F1 | undefined / undefined / undefined |
| Build / rules | 0.1273 s / 0.0162 s |

Accepted interval: 2026-12-11 00:44:11–00:53:31 UTC. Snapshot SHA-256:
`c8ed9b4cd76386b073d293053b713bcf844f0f5e067284d2fad432a72e6668aa`.

The acceptance rate is 0.135%. Exact-cent restrictions exclude most XLM records; no rounding is performed. The oracle and native rule agree on the admitted negative-only sample, so positive detection and real fraud accuracy are not established. The full snapshot and result are preserved in the [CI artifact](https://github.com/olmos2007/alibi/actions/runs/48685452700/artifacts/16473103217). [Run logs](https://github.com/olmos2007/alibi/actions/runs/48685452700).

Reproduce using the extracted snapshot, from a clean checkout with dependencies installed:
```bash
python scripts/real_ledger_validation.py --snapshot snapshot.json --out replay-results
```
A run without --snapshot fetches a new time-dependent sample. The live fetch is not a stable regression gate; retain the original artifact for replay. A next evaluation needs a representative supported dataset with independently adjudicated positive and negative examples and a broader exact-precision asset adapter.

## Every native XLM transfer, in exact stroops (2026-12-11, after the run above)

The run above accepted 54 of 40,000 operations because the adapter only took amounts with at most two
decimals. XLM amounts have seven: on the ledger every amount is a whole number of **stroops**
(1 XLM = 10,000,000 stroops). The replay now:

- reads every successful native XLM payment and every account creation (the funder sends the starting
  balance) and writes the amount in whole stroops (`STROOP` in ALIBI-LEDGER/1), so nothing is rounded.
  The ledger format refuses an amount of more than 15 significant digits, which a float in the graph
  could not give back unchanged;
- counts every operation it leaves out by reason: issued-asset payments, path payments (the amount sent
  and the amount received are different numbers), account merges (the record states no amount), other
  operation types, transfers to the same account, out-of-range amounts, and transfers with the same
  accounts, amount and day (all copies left out, not reconciled);
- reports the funnel: operations, native XLM transfers, accepted, stored, and the accepted share of each;
- searches for round trips only inside **cycle components** (strongly connected components): a closed
  walk never leaves its component, so this finds the same round trips as a search of every transfer
  (`tests/test_real_ledger_validation.py` compares both on 60 random graphs);
- leaves a whole cycle component out of the comparison, largest first, only while R4's
  variable-length match would have more than 300 million walks of up to 6 payments to go through. Such
  a component is typically an exchange-like account that many users both pay and are paid by. Every
  transfer left out is counted in the result (`not_compared`, `left_out_cycle_components`); the whole
  case is still built and its integrity checked;
- runs in a child process with a time budget (`--timeout`, 2,400 s in CI); a run that runs out of time
  ends as `timeout` with the phase it reached.

**Synthetic stress test, not real data.** On a generated 40,000-operation snapshot shaped like busy
traffic (dust spam to thousands of accounts, two exchange-like hubs that 3,000 users both pay and are
paid by, a cluster of bots paying each other), 33,075 transfers were accepted and stored (89% of the
37,007 native XLM transfers), integrity passed, and nothing was quarantined. The exchange hubs and their
users formed one cycle component of 8,679 transfers; on it alone, the product's R4 query did not finish
within 7 minutes in Relate, and the oracle exceeded its search budget. That component was left out and
reported; on the other 24,396 transfers R4 and the oracle agreed (all negatives, as the generator
planted no round trip there). The whole run took about 2 minutes on a laptop. This shows the replay
finishes and says what it could not compare; it says nothing about the shape of real traffic.

The figures in the table at the top are from the run before this change. The same snapshot has not
been replayed with the new adapter yet; until it is, there is no new real-data result.
