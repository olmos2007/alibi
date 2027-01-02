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

### `clinic`, the documents read instead of the reference facts

| | A local model, as before 2027 | Code (D45, D46), the default now |
|---|---|---|
| What read the 17 documents | qwen2.5:7b, program as of `0e0e745` | no model, commit `cdc3c17` |
| Time, 4 CPU cores | 1 h 45 min | under 2 s |
| Events read right, of 56 | 15 | 56 |
| Events the reference does not have | 36 | 0 |
| Planted contradictions found | 2 of 12 | 12 of 12 |
| False findings | 1 | 0 |

The first column is an unseen case for the model and its prompt. The second is **not**: the code reader was written with
these documents open. Only `silk` and the five batches of D48 show how the code reader does on papers it has not seen.

### `silk`, the one run, 2027-01-02, commit `cdc3c17`

Nothing of this case had been opened by the program before. A change of the plan: rule 4 above speaks of a local model
reading the documents. Since D45 and D46 code reads them by default, so code was measured, and no model was run on `silk`.

| | Reference facts through the checks and the rules | Documents read by code |
|---|---|---|
| Events right, of 22 | 21 admitted, 1 held back | **17** |
| Events the reference does not have | - | 1 |
| Ties (distinct), of 10 | all admitted | **7** |
| Planted contradictions found | 8 of 9 | **4 of 9** |
| False findings | 0 | 1 |

The full result is in [`reports/unseen_silk_first_run.json`](../reports/unseen_silk_first_run.json). The 8 facts code did not read:
5 were listed for a person, 1 was read, but otherwise, and **2 were lost in silence**. (The file says 1 held for review and 1 silent:
the count took another line of the same card for this one. It does not any more.) The score counts events and ties only;
**a third silent loss** was a value: the chairman's approval limit, 20 000 USD, on his personnel card.

What went wrong:

- **Words the templates did not know.** "To'lovni tasdiqlash chegarasi" (limit for approving payments) on the personnel card: the card was
  taken as read and the limit was not mentioned (R7 missed). "This agreement was signed on 25 May 2026" at the foot of a contract:
  listed, not read (R3 missed). A cooperative is no legal form for the reader, so nobody is its employee.
- **A statement inside a form.** The insured tells in the first person, on a claim form, when he left the store. The reader
  takes a form for a form; the line was listed (R2, alibi interval, missed).
- **An answer that does not repeat the question.** "When and where was AT-3 signed?" - "On 25 May at 10:00, here." The next sentence says
  who signed. Code joined the signing with the day, but not with the hour and the contract: the event the reference does
  not have (R5 missed).
- **A signature at a weighbridge.** "Ticket signed by the driver in person": listed, not read. In the first column the same fact was
  held back, because its time stands in another block of the form (R1 missed both times).
- **The false finding** says that the chairman was placed in the store while he stayed in Tashkent. That is the planted
  contradiction, but shown by the guard's word instead of his own; by the rules of this measurement it is false.

One small case: 17 of 22 is between 57% and 90% (95% interval), 4 of 9 between 19% and 73%.

### `silk`, after these causes were fixed (D51): no longer an unseen case

| | The one run | After the fixes |
|---|---|---|
| Events read right, of 22 | 17 | 19 |
| Events the reference does not have | 1 | 0 |
| Ties (distinct), of 10 | 7 | 9 |
| Planted contradictions found | 4 of 9 | 7 of 9 |
| False findings | 1 | 1, the same one |
| Facts lost in silence | 2, and one value | 0 |

The fixes are general rules, tested on other papers (`tests/test_forms_of_the_closed_case.py`), but what to fix was learned here.
The second column shows that these causes are gone; **the first one is the result**. There is no closed case left: the next honest
number needs new papers, best of all real ones.

Still not read, and listed for a person: the statement inside the claim form (R2), the driver's signature on the weighbridge ticket (R1),
the arrival of the fire brigade told in running text, and the post the guard names as his own.
