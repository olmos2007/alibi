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
