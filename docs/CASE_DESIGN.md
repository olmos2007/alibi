# Case design: "The Kestrel Ledger" (spoilers)

## Story in one paragraph

Rustam Aliev, Head of Procurement at Aurelis Freight Group (AFG), sets up a supplier, Kestrel Supply LLC,
through his wife's sister Malika Yusupova. He signs a USD 149,200 contract with it, then pays it in three
instalments just under his USD 50,000 approval limit, starting before Kestrel even exists. Kestrel passes the
money to Ostrava Trading FZE (Dubai, 60% Malika) and on to Bluewater Holdings (Cyprus, owned by her relative
Bahrom). Bluewater sends USD 131,000 back to AFG as a fake "customer advance", which Rustam has booked as Q1
revenue so the quarter hits its bonus target. Separately, Rustam uses the sysadmin Timur's password (shared in
chat a few days earlier) to copy the confidential tariff file to his own USB stick while Timur is on a flight to
Istanbul. The competitor who receives the file pays Ostrava USD 40,000 four days later.

## Cast

| Person | Role | Truth |
|---|---|---|
| Rustam Aliev | Head of Procurement, limit USD 50k | perpetrator |
| Malika Yusupova | Kestrel director, Ostrava 60% | wife's sister, nominee |
| Bahrom Yusupov | Ostrava 40% + manager, Bluewater owner | relative, conduit |
| Timur Saidov | sysadmin | careless (shared password), innocent of the leak |
| Dilnoza Karimova | CFO | innocent; was in Almaty when Rustam says she approved Kestrel |
| Javlon Usmonov | accountant | honest witness |

## Planted paradoxes → rule → documents

| # | Paradox | Rule | Docs |
|---|---|---|---|
| 1 | "Signed at 14:00 in room 4B", but first badge-in at 14:47 | R2 | 18, 16 |
| 2 | "Left around 18:00" on 2 April, but badge-out at 19:41 | R2 | 18, 17 |
| 3 | 6 dealings with Kestrel (vendor created, signed, approved, paid) before its registration on 16.03 | R3 | 06, 07, 08, 11, 12, 14 |
| 4 | Round trip AFG → Kestrel → Ostrava → Bluewater → AFG (19 days) | R4 | 11, 12, 13 |
| 5 | Rustam says the CFO approved Kestrel in her Tashkent office on 10.03 11:00; she was in an Almaty hotel | R5 | 18, 25 |
| 6 | Malika says the contract was signed at Chorsu Coffee 17:30; Rustam was inside HQ 14:47–19:05 | R5 | 23, 16 |
| 7 | Timur's credentials used at the HQ console 18:55–19:20 while he was on flight SL371 | R5 | 27, 26 |
| 8 | Three versions of the signing (14:00 HQ / 10:00 Mirabad / 17:30 Chorsu) | R6 | 18, 19, 23 |
| 9 | Approver's sister-in-law is the payee's director and owner | R7 | 05, 08, 14 |
| 10 | 49,800 / 49,500 / 49,900 against a 50,000 limit, three invoices dated the same day | R8 | 03, 14 |
| 11 | Confidential file read → USB mounted 4 min later → written to USB; login Timur, USB issued to Rustam | R9 | 02, 27, 29 |
| 12 | "In person" in Tashkent 10:20 and in Dubai 11:00 GST the same morning (2,228 km in 100 min) | R1 | 08, 09 |
| 13–16 | Denials: Rustam–Malika tie, Rustam–USB stick, Malika–Rustam tie, Malika–Ostrava shares | R10 | 18, 23 vs 05, 09, 29 |

| 17 | (after uploading doc 31) USD 12,000 from Ostrava and USD 4,800 from Bluewater land in Rustam's personal account | R12 | 31, 12, 13, 14 |

**Document 31** (`demo_upload/`) is the approver's personal bank statement, added live in the demo. It
contains his normal salary (a decoy for R12) and two "consulting/advisory" payments from the shell network:
the round trip leaked a commission back to him.

**R11 corroboration** links the findings into one story: the three approvals connect R3, R7 and R8; the
12 March payment connects R3 and R4; the 2 April console session connects R5 (Timur) and R9; the signing
claims connect R2, R5 (Chorsu) and R6. After the upload, R12 joins R4, R7 and R8.

Corroborating context the engine surfaces but does not flag: chat 30 (password shared on 30.03, "did you change
your password?" on 02.04), Javlon's sighting of Rustam at WS-PROC-07 with a blue USB stick (22), the
Caspian → Ostrava payment (13), the revenue ledger and bonus threshold (15), the contract stamp bearing a
registration number that did not exist yet (07).

## Decoys (must NOT fire)

| Decoy | Why it is innocent | What protects against it |
|---|---|---|
| VPN log in UTC: `18:40:11` | = 21:40 Istanbul, after landing | offsets preserved end-to-end (`test_utc_trap…`) |
| CFO's Almaty branch meeting during her Almaty hotel stay | same city | interval scope `city` for STAY |
| Tashkent Pallet Works, single 48,000 payment | one payment ≠ splitting | R8 needs ≥ 2 within 14 days and a total above the limit |
| Timur "left at about 16:00" vs 16:20 | approximate testimony | precision ±30 min + 15 min tolerance |
| Javlon "came in around nine" vs 09:01 | approximate testimony | same |
| CEO VPN from Dubai | no conflicting presence | no rule matches |
| Rustam's salary from AFG in doc 31 | ordinary pay | R12 only follows money that starts at the approved vendor |
