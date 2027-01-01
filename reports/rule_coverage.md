# Rule coverage matrix

Written by `python scripts/rule_coverage.py` from `tests/test_rule_matrix.py`, where each row is a test.
90 cases, 11 rule queries and R10. These are small hand-built graphs: they show what the rules do,
not how often they are right on real cases.

| Rule | positive | benign | boundary | ambiguous | missing | quarantined |
|---|---|---|---|---|---|---|
| R1 | 1 | 1 | 2 | 1 | 1 | 1 |
| R2 badge log | 1 | 1 | 2 | 4 | 1 | 1 |
| R2 interval | 1 | 1 | 2 | 2 | 1 | 1 |
| R3 | 1 | 2 | 2 | 1 | 1 | 1 |
| R4 round trip | 1 | 1 | 2 | 1 | 1 | 1 |
| R4 kickback | 1 | 1 | 2 | 1 | 1 | 1 |
| R5 | 1 | 1 | 2 | 1 | 1 | 1 |
| R6 | 1 | 1 | 2 | 1 | 1 | 1 |
| R7 | 2 | 1 | 2 | 2 | 1 | 1 |
| R8 | 1 | 1 | 2 | 1 | 1 | 1 |
| R9 | 1 | 1 | 1 | 1 | 1 | 1 |
| R10 | 1 | 1 | 2 | 1 | 1 | 1 |

| Rule | Case | Situation | Result |
|---|---|---|---|
| R1 | positive | Tashkent, then Dubai 100 minutes later | fires |
| R1 | benign | seven hours between the records: a flight fits | silent |
| R1 | boundary | 4 h 20 min: 7 minutes less than the fastest trip | fires |
| R1 | boundary | 4 h 30 min: the fastest trip fits | silent |
| R1 | ambiguous | both times are only approximate (+/-2 h) | silent |
| R1 | missing | the second place has no coordinates | silent |
| R1 | quarantined | the Dubai record was held back | silent |
| R2 badge log | positive | placed in the building 90 minutes after the last exit | fires |
| R2 badge log | benign | placed there between entry and exit | silent |
| R2 badge log | boundary | leaving at 17:44 claimed, exit at 18:00: 16 minutes | fires |
| R2 badge log | boundary | leaving at 17:45 claimed: 15 minutes, within tolerance | silent |
| R2 badge log | ambiguous | an entry with no exit recorded after it: the person may still be inside | silent |
| R2 badge log | ambiguous | an exit with no entry recorded before it, placed there earlier | silent |
| R2 badge log | ambiguous | left at 12:00 as claimed, came back, left again at 18:00 | silent |
| R2 badge log | ambiguous | came back after the last recorded exit, no later exit recorded | silent |
| R2 badge log | missing | no badge records that day | silent |
| R2 badge log | quarantined | the statement was held back | silent |
| R2 interval | positive | login at the office during the owner's flight | fires |
| R2 interval | benign | login after landing | silent |
| R2 interval | boundary | login in the minute of landing | fires |
| R2 interval | boundary | login one minute after landing | silent |
| R2 interval | ambiguous | the login time is approximate and reaches past landing | silent |
| R2 interval | ambiguous | the flight record gives a day, not a time | silent |
| R2 interval | missing | the flight has no landing time | silent |
| R2 interval | quarantined | the flight record was held back | silent |
| R3 | positive | paid five days before the company was registered | fires |
| R3 | benign | paid after the registration | silent |
| R3 | benign | the founders file at a notary before the day of registration | silent |
| R3 | boundary | a record of the day before, no time given | fires |
| R3 | boundary | the registration day itself | silent |
| R3 | ambiguous | 'about 14 March', +/-2 days: may be after the registration | silent |
| R3 | missing | the registration date is not known | silent |
| R3 | quarantined | the payment was held back | silent |
| R4 round trip | positive | A pays B, B pays C, C pays A within five days | fires |
| R4 round trip | benign | B sends far more than it received: other money | silent |
| R4 round trip | boundary | the last hop 45 days after the first | fires |
| R4 round trip | boundary | the last hop 46 days after the first | silent |
| R4 round trip | ambiguous | one hop in another currency, no exchange rate in the case | silent |
| R4 round trip | missing | the payment that closes the loop is absent | silent |
| R4 round trip | quarantined | one of the payments was held back | silent |
| R4 kickback | positive | a paid vendor sends money to the approver's own account | fires |
| R4 kickback | benign | the vendor's transfer came before the first approval | silent |
| R4 kickback | boundary | 90 days after the first approval | fires |
| R4 kickback | boundary | 91 days after it | silent |
| R4 kickback | ambiguous | the vendor had received nothing yet: its own money | silent |
| R4 kickback | missing | the holder of the receiving account is not known | silent |
| R4 kickback | quarantined | the record of who holds the account was held back | silent |
| R5 | positive | two people give times two hours apart | fires |
| R5 | benign | they speak of two different meetings | silent |
| R5 | boundary | 11 minutes apart | fires |
| R5 | boundary | 10 minutes apart, within tolerance | silent |
| R5 | ambiguous | both said 'around' (+/-60 min) | silent |
| R5 | missing | nothing says they mean the same meeting | silent |
| R5 | quarantined | one statement was held back | silent |
| R6 | positive | approved a payment to a relative's company, nothing declared | fires |
| R6 | benign | the interest was declared before | silent |
| R6 | boundary | declared a minute after the approval | fires |
| R6 | boundary | declared in the same minute | silent |
| R6 | ambiguous | declared on the same day, no time given | silent |
| R6 | missing | no record that the two people are related | silent |
| R6 | quarantined | the record of the relationship was held back | silent |
| R7 | positive | 49,000 and 48,500 in four days, limit 50,000 | fires |
| R7 | positive | a later approval outside the window does not hide the split | fires |
| R7 | benign | the second payment is far below the limit | silent |
| R7 | boundary | 14 days apart | fires |
| R7 | boundary | 15 days apart | silent |
| R7 | ambiguous | amounts in UZS against a limit in USD | silent |
| R7 | ambiguous | the currency of one approval is not stated | silent |
| R7 | missing | the approver's limit is not known | silent |
| R7 | quarantined | one approval was held back | silent |
| R8 | positive | confidential file opened, stick mounted 5 minutes later | fires |
| R8 | benign | the file is public | silent |
| R8 | boundary | mounted 15 minutes later | fires |
| R8 | boundary | mounted 16 minutes later | silent |
| R8 | ambiguous | the time of the mount is approximate (+/-2 h) | silent |
| R8 | missing | the file has no classification | silent |
| R8 | quarantined | the mount record was held back | silent |
| R9 | positive | denies owning shares, a register lists them | fires |
| R9 | benign | the register lists shares in another company | silent |
| R9 | boundary | denies directing the company, is recorded as its owner | silent |
| R9 | ambiguous | only another interview says so: one word against another | silent |
| R9 | missing | the kind of the source document is not known | silent |
| R9 | quarantined | the ownership record was held back | silent |
| R10 | positive | same person, same day, two documents | 1 link(s), 1 independent |
| R10 | benign | same person, weeks apart | 0 link(s), 0 independent |
| R10 | boundary | 24 hours apart | 1 link(s), 1 independent |
| R10 | boundary | 24 hours and a minute apart | 0 link(s), 0 independent |
| R10 | ambiguous | the second document is a copy of the first: related, not independent | 1 link(s), 0 independent |
| R10 | missing | the source of one finding is not known: related, not independent | 1 link(s), 0 independent |
| R10 | quarantined | the shared approval was held back | no findings, no link |
