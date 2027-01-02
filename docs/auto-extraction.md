# Automatic extraction for mixed input folders

Use a new output path:

    python -m alibi build --source auto --cases demo_ledger --out routed.rl
    python -m alibi detect --case routed.rl -v
    python -m alibi check --case routed.rl

Each ALIBI-LEDGER/1 document goes through the existing strict parser and normalisation checks.
A malformed declared ledger stops the build. Other documents are read by code
(`alibi/case_reader.py`, decisions D45 to D50), as with the default `--source code`: no
language model is asked and no cached output of one is used. Lines code did not understand
are listed for a person (`python -m alibi review`). The case records the origin per
document. This is deterministic dispatch, with no trained gating model. A model reads
documents only with `--source llm`. Use the
explicit structured_ledger mode to reject all other formats and guarantee offline parsing.

Post-hackathon: recognized CSV/TSV booked-payment exports route to a second exact
adapter. See [supported formats and full workflow](post-hackathon-investigation.md).
For strict no-model processing use `python -m alibi investigate --cases ... --out ... --require-structured`.
