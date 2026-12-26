# Automatic extraction for mixed input folders

Use a new output path:

    python -m alibi build --source auto --cases demo_ledger --out routed.rl
    python -m alibi detect --case routed.rl -v
    python -m alibi check --case routed.rl

Each ALIBI-LEDGER/1 document goes through the existing strict parser and normalisation checks.
A malformed declared ledger stops the build. Other documents use an extraction cached for
the exact source text or the configured language model. The case records the origin per
document. This is deterministic sparse dispatch, with no trained gating model. Use the
explicit structured_ledger mode to reject all other formats and guarantee offline parsing.

Post-hackathon: recognized CSV/TSV booked-payment exports route to a second exact
adapter. See [supported formats and full workflow](post-hackathon-investigation.md).
For strict no-model processing use `python -m alibi investigate --cases ... --out ... --require-structured`.
