<!-- CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment variables and file formats keep the old name for compatibility. -->

# Judge walkthrough — CONTRANEXIS Community (formerly ALIBI)

The repository and CLI retain the `alibi` name, so run the commands below as written.

## What to judge

CONTRANEXIS's core value is connected evidence: a row alone is not a contradiction;
a chronological cycle across accounts and documents is. Relate performs the traversal.
The UI and CLI display findings, source lines, timelines, relationships and audit history.

## Two separate demonstrations

1. **Rich, reproducible reference case:** start the app with `bash start.sh` (on Windows,
   `powershell -ExecutionPolicy Bypass -File .\start.ps1`) or the main README quick start. The included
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
of such records is out of scope. Save without a byte order mark and without empty lines;
the error message names the file and the line. Files are capped at 10,000 rows / 2 million characters.
Identical content copies are deduplicated by the existing pipeline.
This mode builds a new case only; it does not add a new upload path or automatically
activate for arbitrary files. It demonstrates live extraction of a documented structured
format, not validation of bank authenticity or general bank statement parsing.

## Why this is honest

A source can be false. R4 is an analytical signal of a timed, funded same-currency
round trip, not an assertion of intent or ownership. The rich demo uses a stored
reference; the live structured mode does not cure weak free-text LLM extraction.
Notes addressed to an AI system and other spellings of a known name are held back
since 2026-12-11, but a namesake spelled exactly like the suspect, or a reworded note
that addresses no AI, still passes. The independently labelled benchmark and commercial
extensions are not part of the contest submission.

## Submission checklist

- Public repo tagged relate; MIT notice and AI assistance disclosure retained.
- Persistent inspectable case, installation instructions, short demo video.
- Show one graph traversal and its evidence, not merely generated text.
- Run clean-start and regression workflows. Do not claim success before CI results.
- Submit on Devpost before Dec 11 18:00 PST (Dec 12 07:00 Tashkent).
- Keep the exact submitted public snapshot available through judging.

## Interactive challenge and report

In Streamlit, open Judge challenge — live, no AI. Set the initial amount and close the loop; build. Inspect the R4 finding, graph, financial chronology and source lines. Uncheck the loop and build again: a new separate case should have zero findings. Optionally choose your own ALIBI-LEDGER/1 text files (1–10, 300 total transfers, 256000 bytes). No model is used to build or summarize a structured-only case. This workflow is not arbitrary file extraction. The temporary workspace is local and may contain sensitive material; use fictional data for judging. Return to bundled case restores the original view, not a destructive reset.

Export evidence report is explicit and read-only. It includes integrity checks, stored rule-run provenance, source hashes, evidence quotes and rule explanations; no new LLM inference. An integrity pass is not evidence of source authenticity. The exported JSON may contain confidential content.

Load CI is a separate experiment at 1k/10k/100k synthetic sparse transfers. It measures generation, build, rule writeback, integrity, total wall time, database bytes and Linux peak process RSS on completed runs. Timeouts retain completed-phase measurements; no performance claims for unfinished tiers. It uses a deliberately simple graph with one three-hop cycle, not a representative real investigation.

Performance work is documented in [performance.md](performance.md). No integrity check is bypassed for benchmark results.

## Guided and Professional workspaces

The app opens in Guided mode: choose a case, select a finding, read its original source lines, and optionally export the report. No AI connection or graph-wide visualization is needed. Use the sidebar mode selector (or Open professional workspace) to access the existing six investigation tabs and document ingestion. The selected case is preserved; neither mode switch nor read-only report changes its bytes. Guided mode displays stored findings, not a new analysis. In either mode, **Open forensic review tools** (off by default) adds case comparison, a what-if transfer sandbox, source withdrawal and contract checks; each runs on temporary copies and leaves the open case unchanged ([details](forensic-review.md)). The earlier screenshots show the Professional layout before these changes.
