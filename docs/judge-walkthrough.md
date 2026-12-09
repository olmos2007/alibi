# Judge walkthrough — ALIBI Community

## What to judge

ALIBI's core value is connected evidence: a row alone is not a contradiction;
a chronological cycle across accounts and documents is. Relate performs the traversal.
The UI and CLI display findings, source lines, timelines, relationships and audit history.

## Two separate demonstrations

1. **Rich, reproducible reference case:** use the main README quick start. The included
   case has 30 synthetic documents, 104 events, and 16 reference-derived findings.
   Uploading the exact supplied document 31 uses its stored reference when no model
   or cache is available. This is not live AI extraction.
2. **Fresh, narrower structured mode:** run the three README commands for demo_ledger.
   No LLM, cache or reference is consulted. The parser reads the raw rows, then calls
   the original normalizer, graph writer, enrichment and audit; detect runs the
   original R1–R10. Examine R4 and its three document sources. Change the last
   account in a copy to break the ring and compare. Output is a separate persistent
   Relate file. Never replace the included case.rl.

## Supported public format (not a bank standard)

Plain UTF-8 text, exact first two lines:

```text
ALIBI-LEDGER/1
timestamp|from_account|to_account|amount|currency|status
2026-11-20T09:00:00+05:00|ZZ0000000101|ZZ0000000102|1000.00|USD|BOOKED
```

Use a full ISO timestamp with seconds and numeric UTC offset, year 2000–2099.
Account identifiers: exactly two uppercase letters followed by 8–20 digits, globally
unique within the case; they must not be person names or document numbers. Amount:
positive decimal, exactly two fractional digits, up to 9 integer digits. Supported
currency codes are listed in the adapter. BOOKED only; no instructions, pending
payments, guesses about a person, or free text. Repeated payment signatures (same
accounts, amount, currency, case-local day) are rejected as ambiguous; reconciliation
of such records is out of scope. Files are capped at 10,000 rows / 2 million characters.
Identical content copies are deduplicated by the existing pipeline.
This mode builds a new case only; it does not add a new upload path or automatically
activate for arbitrary files. It demonstrates live extraction of a documented structured
format, not validation of bank authenticity or general bank statement parsing.

## Why this is honest

A source can be false. R4 is an analytical signal of a timed, funded same-currency
round trip, not an assertion of intent or ownership. The rich demo uses a stored
reference; the live structured mode does not cure weak free-text LLM extraction
or existing namesake/intent gaps. The independently labelled benchmark and commercial
extensions are not part of the contest submission.

## Submission checklist

- Public repo tagged relate; MIT notice and AI assistance disclosure retained.
- Persistent inspectable case, installation instructions, short demo video.
- Show one graph traversal and its evidence, not merely generated text.
- Run clean-start and regression workflows. Do not claim success before CI results.
- Submit on Devpost before Dec 11 18:00 PST (Dec 12 07:00 Tashkent).
- Keep the exact submitted public snapshot available through judging.
