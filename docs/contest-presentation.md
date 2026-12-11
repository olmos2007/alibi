# CONTRANEXIS — contest presentation

CONTRANEXIS was previously called ALIBI. The repository, Python package and CLI still use `alibi` for compatibility.
**Olmos Turaev · Relate by Neo4j Hackathon 2026 · Community edition**
[Repository](https://github.com/olmos2007/alibi) · [Demo video](demo_voiceover.mp4)

## 1 — Evidence, not guesses
Corporate investigations involve disconnected records. Keyword or semantic similarity alone cannot calculate impossible travel, a timed presence conflict or a closed payment chain. CONTRANEXIS joins documents into a portable local graph and produces source-linked investigative leads.

## 2 — What the judge can try
30 fictional source documents in the bundled case, plus a separate upload example. Guided and Professional workspaces, offline explanations, Evidence Lab and verification center. Change the final recipient in a synthetic payment chain: the R4 loop should disappear. No LLM is needed for this demonstration. Behind **Open forensic review tools**: compare two saved cases, rerun the rules on edited transfers or without a withdrawn source, and check contract facts tied to source lines. `python -m alibi evidence-tree` connects several entities through quoted, source-checked relationships.

## 3 — Relate is the analytical core
Local Python extraction → source validation and quarantine → Relate case.rl → 11 Cypher subqueries for R1–R9 → R10 related/independent links. Findings retain exact source quotes, lines, hashes and rule-run metadata. No server is required. A finding is a lead, not proof of wrongdoing.

## 4 — Two complementary analytical paths
Native deterministic rules remain authoritative. Hybrid retrieval combines native Relate full-text and concept-vector indexes, then expands one event-to-event step via an entity. Up to two neighbors per seed, five seeds, ten results; common hubs suppressed. Retrieval and rule overlap are not independent corroboration. The concept vocabulary is fixed, not a learned embedding.

## 5 — Browser evidence lab
Relate WASM 1.5.0 rebuilds the bundled fictional graph from a typed projection and runs the original queries. All 11 R1–R9 query row counts and event-ID sets matched the native baseline; R10 links matched when recalculated on exported native findings. Six separate open/closed R4 scenarios agreed. [Built demo and test artifact](https://github.com/olmos2007/alibi/actions/runs/48689498458/artifacts/16475951855). No full browser ingestion or arbitrary .rl upload claim.

## 6 — Measured acceleration
Same-input component comparisons, three repetitions each: 5.31× hybrid index and rank at 2,000 events; 3.00× repeated raw parsing; 1.93× four-worker read-only preview. On sparse synthetic 100k transfers, total time changed from 157.368 s to 82.743 s across separate CI runs; peak RSS 1.79 GB. Different runs are not a controlled attribution of the overall improvement.

## 7 — Verification
11/11 pre-merge CI jobs passed at 9d6c3b2, 500 tests in Linux Python 3.14. Windows and Linux, clean installation, Chromium and load tests at 1k/10k/100k. Read-only parallel preview uses a verified snapshot and sequential fallback. Exact-content raw cache revalidates on reuse; incremental query reuse is limited to R4.

## 8 — Real data: a deliberately limited experiment
40,000 public Stellar mainnet operations downloaded. 54 compatible native XLM payments admitted and stored, integrity passed. Independent oracle and R4 both found no round-trip events: TP=FP=FN=0, TN=54. Precision, recall and F1 undefined; not a fraud benchmark. Exact-cent restriction and negative-only sample are major limits. Since then the replay carries every native XLM transfer in exact stroops and reports what it leaves out: on the same snapshot 30,559 transfers were stored, integrity passed, and R4 and the oracle agreed on all of them (TN=30,559). Almost all are 1-stroop dust payments, so the sample is still negative-only.

## 9 — Next steps
Representative labeled real-world investigations, exact-precision asset formats, learned multilingual retrieval evaluation, complete browser ingestion, production-grade audit and security assessment. No production certification or commercial readiness claim.

## 10 — Reproduce
```bash
bash start.sh   # Windows: powershell -ExecutionPolicy Bypass -File .\start.ps1
# or by hand, in a Python 3.12-3.14 virtual environment:
python -m pip install -r requirements.txt
streamlit run app.py
python -m alibi check --case case.rl
python -m alibi preview --case case.rl --workers 4
python -m pytest -q
```
[Regression](https://github.com/olmos2007/alibi/actions/runs/48689498493) · [Load](https://github.com/olmos2007/alibi/actions/runs/48689498549) · [WASM](https://github.com/olmos2007/alibi/actions/runs/48689498458) · [Real data](https://github.com/olmos2007/alibi/actions/runs/48685452700).

Community MIT license and attribution unchanged. Claude and ChatGPT assisted development; see [AI usage](../AI_USAGE.md).
