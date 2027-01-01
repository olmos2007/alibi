# Two cases the program had not seen

Both are fictional. They were written on 2027-01-01, at commit `0e0e745`, to measure the program on documents it
was not developed on. Until then every number in this project came from one case, the bundled one.

| Case | Documents | Languages | Facts in the reference | Planted contradictions |
|---|---|---|---|---|
| `clinic` | 17: e-mail, CSV, contract, journals, two bank statements, logs, interviews, chat | English, Russian | 56 events, 34 relations | 12 |
| `silk` | 12: claim form, card log, register, weighbridge ticket, interviews | English, Uzbek, Russian | 22 events, 13 relations | 9 |

Each folder holds `documents/`, `case_settings.json` (time zone and places), `reference.json` (the facts a reader
should find) and `expected.json` (the contradictions planted, and innocent look-alikes that must stay silent).

## Rules of the measurement, fixed before the first run

1. The documents, the reference and the expected contradictions are frozen: `frozen.json` holds their SHA-256, and a
   test fails if a file changes. An error found in them later is listed here, not silently corrected.
2. `clinic` is opened first. The first result is recorded as it is. After that, errors it shows may be fixed, so
   later results on `clinic` are **not** results on an unseen case.
3. `silk` stays closed while anything is changed: no validator, rule or model is run on it. It is run once, when the
   work is finished, and the result is published as it comes out.
4. Two things are measured separately: the reference facts through the validator and the rules (no model), and a
   local model reading the documents.

## What these cases do not show

The documents, the reference and the program have the same author, the developer's AI assistant. The cases are short
and clean compared with real files, and the reference was not checked by an independent person. A good result here
means "works on other documents of this kind", not "works on real investigations".
