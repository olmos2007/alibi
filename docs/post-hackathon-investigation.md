# Post-hackathon milestone 1 — evidence-first ingestion and evaluation

This work extends the Community repository without changing the original competition
case, its reference data, or the original submitted commit (eb30809c). It addresses
the weakness of relying on a model to interpret all input, not by claiming higher
LLM accuracy, but by making structured financial input model-independent.

## Accepted inputs

A flat directory of source documents. The strict workflow accepts ALIBI-LEDGER/1
or CSV/TSV booked-transfer tables with precisely these six fields. Column order
may vary; delimiters can be comma, semicolon, or tab.

```csv
timestamp,from_account,to_account,amount,currency,status
2026-11-20T09:00:00+05:00,AA01ABCD00012345,BB02EFGH00054321,1234.56,USD,BOOKED
```

English aliases `datetime`, `sender_account`, `recipient_account`; Russian
`дата и время`, `счёт отправителя`, `счёт получателя`, `сумма`, `валюта`, `статус`;
Uzbek `sana va vaqt`, `jo'natuvchi hisobi`, `oluvchi hisobi`, `summa`, `valyuta`,
`holat`. Accepted explicit completion labels are BOOKED, ПРОВЕДЕНО, and
O'TKAZILGAN. Only supported currency codes and positive two-decimal amounts in
the existing ledger range are allowed. Comma decimal requires a semicolon/tab
delimiter or a properly quoted cell. ISO timestamps include an explicit offset;
no timezone, status, currency conversion, ownership, or identity is inferred.
Account syntax is conservative IBAN-like text, not a bank account checksum or
proof of identity. Every admitted CSV event carries its verbatim source row;
the validator checks the individual fields against that exact row.

Unknown fields, duplicates, pending payments, unparseable rows and unsupported
columns are rejected; detected malformed payment exports do not fall back to AI.
This is not support for every bank's export schema or arbitrary statements.

## Full workflow

```bash
python -m alibi investigate --cases path/to/input --out investigation.rl --require-structured --max-quarantined 0
python -m alibi report --case investigation.rl
```

The required structured flag rejects every file that is not a recognised ledger,
payment export or bank message. Without it, other documents are read by code, with
no model; what code does not understand is listed for a person, and a mixed result
reports the origin of each processed document. The command validates
the input set, builds in a temporary sibling directory, runs the existing rules,
and verifies the result. Only then is the case atomically published; a failed
gate or malformed input leaves the previous output intact. The bundled case
cannot be overwritten via this command.

JSON reports normalized candidate counts, not ground-truth recall. A negative
case can correctly yield zero findings, but a case with no admitted events is
refused. Integrity is internal consistency, not proof of authenticity.

## Benchmark

```bash
python -m scripts.benchmark_investigations --seed 20261218 --repetitions 8 --out fresh-benchmark.json
```

Generated fictional R4 scenarios with fresh independently randomized account
IDs and amounts: 8 closed paths, and 8 of each of 4 negative variations (open,
different currency, wrong chronology, and insufficient upstream funding).
Results must match the **multiset of rule ID and exact source document IDs**,
not just a count. A failure to process any case invalidates aggregate precision,
recall and F1. The generated inputs use no stored case cache or LLM.
This is a controlled synthetic regression benchmark, not independent real-world
validation or proof of fraud detection.

An external corpus is supported through a manifest next to its input folders.
The labeling team should not use the same extractor or expected output from the
engine. For example:

```json
{
  "corpus_description": "Origin, licensing and independent annotation procedure",
  "cases": [
    {"id": "positive", "directory": "case01", "expected": [
      {"rule": "R4", "evidence_docs": ["payment_a", "payment_b", "payment_c"]}
    ]},
    {"id": "negative", "directory": "case02", "expected": []}
  ]
}
```

Run `python -m scripts.benchmark_investigations --manifest corpus/manifest.json`.
Document IDs are file stems. Unstructured cases are only evaluated if explicitly
allowed with `--allow-model`; configured model access still obeys local/remote
settings, and each case uses a fresh isolated cache. The runner does not verify
the independence or provenance of external labels. This score measures
finding/source matching; it does not measure field-level extraction precision.

## Open milestones

- P0: improve extraction on previously unseen contracts, prose, real scans (D52),
  bank export variants and access logs; run actual local models and compare with
  the historical neutral-prompt result (0/16). Do not infer better model accuracy
  from this structured benchmark.
- P0: collect consented or suitably licensed labeled real cases with known
  positives and negatives, and compare end-to-end against LLM-only and RAG.
- P0: strengthen identity resolution with stable identifiers; prevent
  name-only merges and reconcile transfers without losing repeated payments.
- P1: secure supervised agent orchestration, native document ingestion in the
  browser, explicit evidence review, and signed external audit checkpoints.
