# Forensic review tools

Switch on **Open forensic review tools** in either workspace to show four expandable controls above
the case overview. The switch is off by default. All analysis runs locally.

## Compare two saved cases

Open the later case and supply the earlier saved .rl file in **Compare saved case graphs**.
The comparison matches evidence nodes by label and application ID. Document text changes include
a unified line diff. Edge changes preserve endpoints, attributes and multiplicity. The diagram
displays up to 100 changed edges. Expand the full result for all nodes and edges.
A removed row means that it is absent from the later graph. Establishing intent, or aligning a
renamed entity to its earlier ID, requires analyst review. Keep the earlier case file: text cannot
be recovered from a predecessor digest alone. The comparison covers evidence, entities, events
and findings. It omits audit/run metadata and extraction and first-seen timestamps.

## What-if

Edit the supplied ALIBI-LEDGER/1 inputs or upload a baseline ledger. Change the account, amount,
timestamp or transfer rows. Empty a document to omit it. Run the scenario to build, check and
compare two disposable Relate graphs using the native rules. Both sides require a valid supported
ledger. To try a different experiment with an existing investigation, upload a closed case file
and select source document IDs to withdraw. The engine recomputes findings in temporary copies.
This uses the existing document retraction policy. Entity attributes accumulated in the registry
may remain after withdrawal. The result is conditional on that policy.

## Contract due diligence

Upload text, Markdown, DOCX or a text-layer PDF. The following synthetic source lines demonstrate
the four Russian templates, including explicit IDs, ISO dates, currencies and validity periods.

    Доверенность P1: A уполномочивает S с 2025-01-01 по 2026-01-01, лимит 99,99 USD.
    Договор D: A и B, подписал S по доверенности P1 от имени первой стороны 2026-01-02, сумма 100 USD.
    Договор D, пункт 3, период Q1: 15 дней.
    Договор D, пункт 3, период Q1: 30 дней.
    Контролирующее лицо A: X, с 2025-01-01 по 2027-01-01.
    Контролирующее лицо B: X, с 2025-01-01 по 2027-01-01.

For free-form contracts, inspect the numbered lines and annotate facts in the JSON field. Each
annotation contains document, line and fact. The interface lists the required fields for each
fact kind. Source files can also contain lines beginning with LEGAL followed by a fact JSON object.
Each lead includes verbatim source lines. Line references ground the analyst's interpretation;
the engine does not independently validate a manual interpretation. Unreviewed lines, ambiguous
mandates and currency mismatches appear as coverage gaps. A clause value comparison requires the
same deal, clause and effective scope. An affiliation lead requires the same explicit controller
ID on the signing date. Legal effect, amendment precedence, beneficial ownership through multiple
intermediaries and authenticity require further review.
