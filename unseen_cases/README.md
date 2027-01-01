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

## Results

### `clinic`, first run, reference facts, no model (program as of commit `0e0e745`)

The only things changed for this run are the places and the time zone of the case, which the program could only take
from its own code and from `config/gazetteer.json`.

| | Result |
|---|---|
| Reference events admitted | 50 of 56 |
| Reference relations admitted | 34 of 34 |
| Planted contradictions found | **8 of 12** |
| False findings | **1** |

What went wrong, in the program and not in the case:

- **All 6 approvals of the payment journal were held back.** The journal writes each record as a block of
  `Name: value` lines. The check wanted the amount on the line of "Approved by" or next to it; here it stands three
  lines above, in the same record. Without the approvals the kickback (R4), the conflict of interest (R6) and the
  split payments (R7) cannot be found: three of the four misses.
- **A place named in another grammatical case was not recognised** (Russian "на складе" for "склад"), so the place of
  an interview answer was cleared. The fourth miss (R2, alibi interval), and the false finding: the same rule put the
  person in the warehouse on another person's word only, which is not the evidence that was planted.
- An approval limit of 0, written as "none" in the staff list, was reported as not stated. No finding changes.

### `clinic`, after the causes above were fixed (D44): no longer an unseen case

| | First run | After the fixes |
|---|---|---|
| Reference events admitted | 50 of 56 | 56 of 56 |
| Reference relations admitted | 34 of 34 | 34 of 34 |
| Planted contradictions found | 8 of 12 | 12 of 12 |
| False findings | 1 | 0 |

The fixes were written and tested on other texts (`tests/test_layout.py`), but what to fix was learned from this case.
The second column therefore shows that these causes are gone, not how the program does on a new case. `silk` is for that.
