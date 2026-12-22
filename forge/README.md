# CONTRANEXIS Evidence Audit

An app for Jira, Confluence and Rovo, built on Atlassian Forge. It checks whether a Jira issue agrees with the record
that governs it, and shows the evidence from both records.

**Two payments of 125,000 USD. Today both budgets allow 130,000. One of the payments was over its limit when it was made.**
A look at today's budget cannot tell which one. CONTRANEXIS finds the version of the budget page that was in force at the
moment of the payment, compares the two with a fixed rule and links every number to the place it was read from.

Six more checks answer questions of the same kind: *Is this spending within the approved limit? Was this invoice paid
before it was approved? Was this release closed although its required test had failed?*

- **A rule decides, not a language model.** The same records always give the same result. The Rovo agent only passes on
  what the rule returned.
- **It says when it does not know.** Different currencies, a missing time zone or two conflicting limits stop the
  comparison, and the panel names the reason.
- **It shows only what you may see.** Every record is read with your own Jira and Confluence permissions, on every run.

## The seven checks

| Check | Discrepancy it finds | Read from the issue | Reference record |
|---|---|---|---|
| C01 | Spending over the approved limit | Total spent | Budget: the approved limit |
| C02 | Payment before the required approval | Payment time, status history | Approval policy: required status, approvers |
| C03 | Completion before start | Start and completion times | None, or a separate completion record |
| C04 | Closed although the required test had failed | Build, required test, closing time | Test report: a table of test runs |
| C05 | Required document missing | Attached files | Document policy: the required documents |
| C06 | Payment over the limit in force at that time | Amount and time of the payment | Budget page in Confluence, with all its versions |
| C07 | Connected payments together over the limit | This payment and the payments in the issues connected with it | Budget: approved limit |

The reference record is a Jira issue or a Confluence page. You choose it; the app never searches for one. C06 needs a page,
because a Jira issue does not keep its earlier versions.

A check has four possible results, and only the second one is a pass:

| Result | Meaning |
|---|---|
| Discrepancy found | Proven by the two records that are shown. |
| No discrepancy | The rule ran on complete, comparable records and found none. |
| Not enough data | The records were read, but they do not allow a conclusion. The panel says what to correct. |
| Check not completed | A record could not be read. Nothing from either record is shown. |

## Try it: two issues, five checks

You need a Jira Cloud site where you can install apps and create issues. Confluence and Rovo are optional. All data below
is made up. Paste the texts as plain text (Ctrl+Shift+V).

When you install the app through its link, **tick the box "Confluence"**. It is not ticked by default, and C06 needs it.

**1. Create an issue called "Rules for P-17"** with this description. Replace `@you` with a real mention of yourself:
type `@` and pick your name.

<!-- sample: rules -->
```text
Project: P-17
Period: 2026-12
Limit ID: B-17
Currency: USD
Approved limit: 100000.00
Approval status: APPROVED
Approved at: 2026-12-10T09:00:00+05:00
Operation type: supplier-payment
Policy status: APPROVED
Effective from: 2026-01-01T00:00:00+05:00
Required status: Done
Approvers: @you
Required documents: Acceptance act; Invoice
Documents location: ISSUE_ATTACHMENTS
```

Below the text, insert a table with these two rows:

<!-- sample: runs -->
| Build | Test | Result | Finished at |
|---|---|---|---|
| 1.4.2 | payments-regression | FAILED | 2026-12-15T17:00:00+05:00 |

**2. Create a second issue called "Payment OP-42"** with this description:

<!-- sample: operation -->
```text
Project: P-17
Period: 2026-12
Limit ID: B-17
Currency: USD
Spent total: 125000.00
As of: 2026-12-18T12:00:00+05:00
Operation ID: OP-42
Operation type: supplier-payment
Started at: 2026-12-15T09:00:00+05:00
Completed at: 2026-12-15T07:30:00+05:00
Paid at: 2026-12-15T09:00:00+05:00
Build ID: 1.4.2
Required test: payments-regression
```

**3. Move the second issue to Done.** In this example, that change is the approval and also the closing.

**4. Open the panel in the second issue.** Click the button **View app actions** next to the title of the issue (four small
squares) and choose **CONTRANEXIS Evidence Audit**. Choose a check, enter the key of the first issue and press **Run
Evidence Audit**.

<!-- expected: before -->
| Check | Key of the first issue | Expected result |
|---|---|---|
| Spending over the approved limit | yes | Spending is 25,000.00 USD (25%) over the approved limit. |
| Payment before approval | yes | The payment was made … before the required approval. |
| Completion before start | leave empty | The operation is recorded as completed 1 h 30 min before it started. |
| Closed with a failed test | yes | The issue was closed although the last attempt of its required test had failed. |
| Missing required document | yes | 2 of 2 required documents are not attached to the issue. |

Each result shows the quoted text and a link to the record it came from.

**5. Correct the records and run the checks again.** Every discrepancy disappears:

<!-- expected: after -->
| Correction | Expected result |
|---|---|
| Second issue: `Spent total: 100000.00` | Spending equals the approved limit. |
| Second issue: `Paid at:` the current time, with its offset | The payment was made after the required approval. |
| Second issue: `Completed at: 2026-12-15T17:00:00+05:00` | The operation was completed 8 h after it started. |
| First issue: a table row `1.4.2`, `payments-regression`, `PASSED`, `2026-12-15T17:30:00+05:00` | The last attempt of the required test before the closing passed. |
| Second issue: attach any two non-empty files named `Acceptance act.pdf` and `Invoice.pdf` | All 2 required documents are attached to the issue. |

**6. Make it refuse.** Change `Currency: USD` to `Currency: EUR` in the second issue and run the first check. The result is
"Not enough data": the app does not apply an exchange rate by itself.

### The limit at the time of the payment (C06)

This needs Confluence on the same site and takes real time, because Confluence itself records when a version is published.

1. Create a page **Budget BRAVO** with these lines and publish it:

<!-- sample: budgetPage -->
```text
Project: BRAVO
Period: 2026-12
Limit ID: B-BRAVO
Currency: USD
Approved limit: 100000.00
Approval status: APPROVED
Approved at: 2026-12-10T09:00:00+05:00
```

2. Wait a minute. Create an issue with these lines and set `Paid at` to the current time, with your offset from UTC:

<!-- sample: payment -->
```text
Project: BRAVO
Period: 2026-12
Limit ID: B-BRAVO
Currency: USD
Payment ID: PAY-BRAVO
Amount: 125000.00
Paid at: 2026-12-23T10:00:00+05:00
```

3. Wait another minute. Change the limit on the page to `130000.00` and publish it again.
4. In the issue choose **Payment over the limit in force at that time**, paste the address of the page and run the audit.

Expected: *The payment was 25,000.00 USD (25%) over the limit in force when it was made.* The panel shows both limits side
by side (when it was paid: over by 25,000; today: 5,000 left), the order of events, and links to both versions of the page.

If you raise the limit before the time of the payment instead, the same payment is within the limit.

**Challenge the result.** Press **Challenge this result** below the order of events. You can enter another amount, move the
payment to another moment or leave out one version of the budget. The answer changes at once, is marked as a simulation and
says "would". It works on a copy of the facts: no record is changed and nothing is requested.

| Try this | Answer |
|---|---|
| Leave out version 1 | No result: the limit in force would not be known |
| Leave out version 2 | The payment would still be over the limit |
| Amount `100000.01` | Over by 0.01 |
| Moment "Right after version 2 was published" | Within the limit, 5,000 left |

### Several payments, one limit (C07)

Two payments can each fit the limit and exceed it together. The app finds the second one itself, through the links and
subtasks of the issue.

1. Create an issue with a budget: the lines of the budget page above, with the limit `100000.00`.
2. Create two issues with the lines of the payment above. Give them the ids `PAY-1` and `PAY-2` and the amounts `70000.00` and
   `55000.00`.
3. Link the two payment issues with each other (**Add linked work item**).
4. In one of them choose **Connected payments over one limit**, enter the key of the budget issue and run the audit.

Expected: *The 2 connected payments are together 25,000.00 USD (25%) over the approved limit.*

A link alone proves nothing. Whether a connected issue is a payment from the same limit is decided by what it states: project,
period, limit id, currency, payment id, amount and time, read with your permissions. A payment id that appears twice is added
once. A payment with `Payment status: CANCELLED` is not added. If a connected issue cannot be read, there is no result.

### From another agent, through MCP

The app is also a Forge MCP server (`rovo:mcp`) with one read-only tool, `run-audit`. Any agent can call it and gets the same
status, amounts, versions and links as the panel, plus a sentence that says which version the result depends on.

In Rovo: **Create agent**, set it up manually, **Add tools**, choose **CONTRANEXIS Evidence Audit** under the connected apps,
add **Run evidence audit**, and ask in the test chat:

> Use the evidence audit tool. Was the payment in FIN-6 within the limit in force when it was made? The budget is page 3506177.

An MCP client outside Atlassian connects to `https://mcp.atlassian.com/forge/b8932d99-4191-4ee8-8a34-54a4977660bc` after an
administrator has switched the tool on for the site. That way has not been tested yet.

### With a Confluence page

Copy the text and the table of the first issue to a Confluence page on the same site and change the limit to `130000.00`.
In the panel choose **On a Confluence page** and paste the address of the page. Spending of 125,000 is now within the
limit, and the evidence shows the version of the page. The limit in the old Jira issue is not used.

### With Rovo

Open Rovo Chat, choose **CONTRANEXIS Evidence Auditor** and ask, with your own issue keys:

> Check the spending in FIN-2 against its approved limit in FIN-1.

> This payment fits today's budget on page 3506177. Can I close the review?

The agent runs the same rule as the panel and returns the same status, amounts and links. To the second question, asked next
to a payment that was over its limit at the time, it answers that the payment fits only the current version.

## How records are written

A record can be plain lines (`Approved limit: 100000.00`), a two-column table, or a JSON object in a code block. Upper and
lower case, spaces, `_` and `-` in field names do not matter. Everything else must have exactly one meaning:

| Value | Accepted | Refused |
|---|---|---|
| Amount | `100000`, `100000.01`, `100,000.01` | `100,000`, `100 000,01`, `$100` |
| Currency | USD, EUR, GBP, UZS, KZT, RUB, JPY; both records must use the same one | Any other currency, any conversion |
| Time | ISO 8601 with an offset: `2026-12-15T09:00:00+05:00`, `2026-12-15T04:00Z` | A time without an offset |
| Approvers | A mention, or an Atlassian account id | A name that is only typed |

- A sentence such as "the director approved it" is never read as a fact. An approval is a status change in the issue
  history, made by a person whom the policy names.
- A time is known only as finely as it is written. Records can also state an accuracy, for example `Paid at accuracy: 2 min`
  and `Approval time accuracy: 2 min`. If the possible intervals overlap, the order is reported as unknown.
- A time later than the last edit of its record is a plan, not an event.
- For C04, only runs of the same test on the same build that ended before the issue was closed count. The last one decides.
- For C05, a file counts when its name begins with the name of the document and it is not empty.
- For C06, a version of the page applies from the moment Confluence published it. The version that was current at the payment
  decides, even if it was a draft or withdrawn: an older one does not come back. If that version is missing from the history,
  or if the times are too close to order, there is no result.

## Permissions and privacy

| Scope | Used for |
|---|---|
| `read:jira-work` | The issue under review, its history, attachments and links; the linked issues for C07; the reference issue |
| `read:page:confluence` | The Confluence page chosen as the reference, and its versions for C06 |

- The app only reads. It has no write scope, stores nothing, sends nothing to other services and never opens a link found
  in a record.
- All requests are made as the current user (`asUser`). There is no fallback to the permissions of the app.
- If a record is missing or closed to you, the answer is the same: it is not available. Nothing of the other record is
  shown either.
- The function log holds the check id, rule, result codes and durations. It holds no keys, titles, amounts or text.
- The Rovo agent receives the status, calculated values and links. Titles, quoted text, status names and file names stay
  out of its answer, so an instruction hidden in a record does not reach the model that way.

## Limits

- `APPROVED` in a budget or a policy is taken as written. The app does not check who approved that record.
- C01 uses the total stated in the issue. It does not add up payments.
- C05 reads file names, not the content of files.
- C06 compares one payment with the whole limit. Other payments from the same budget are not added.
- C07 reads issues that are directly connected with the payment, at most 30. A payment without a connection is not found, so
  "no discrepancy" does not mean that the whole budget is kept.
- Issue histories of more than 2,000 changes and pages with more than 250 versions are reported as not checked.
- Status names are compared with the issue history, where Jira keeps the original names. In a policy write `Done`, even if your
  Jira shows a translation.
- The panel and the rules are in English.

## How it is built

```text
src/core       reading records, money, time, evidence; no network, no Forge
src/rules      C01 to C07, one file each; catalog.ts lists them
src/adapters   Jira and Confluence answers -> records; limits on time and retries
src/forge      the only code that calls Atlassian, always as the current user
src/panel      what the issue panel may ask for
src/rovo       what the agent may ask for and what it is told
src/frontend   the panel (Forge UI Kit)
src/signals    signals about slower approvals; measured, but not used by the app yet
```

The panel and the agent call the same function, `runAudit`. A new check is one rule file, one entry in the catalog and its
words in the panel.
The measurements behind `src/signals` are in [docs/approval-delays.md](docs/approval-delays.md).

Forge modules: `jira:issuePanel`, `rovo:agent`, `rovo:mcp`, `action`. Jira is required; Confluence is an optional product on the same
site.

### Run the tests

Node.js 22, 24 or 26 is required. No Atlassian account is needed.

```bash
cd forge
npm ci
npm run check
```

The tests replace only Atlassian's side of the connection. On 22 and 23 December 2026 all seven checks, a budget page in two
versions, the simulation, the Rovo agent and a second agent with the MCP tool were also run on a live Atlassian site. The examples on this page are tests too: `tests/readme.test.ts`
reads them from this file and checks the expected results.

### Deploy your own copy

```bash
npm install -g @forge/cli
forge login
forge register
forge deploy
forge install
```

`forge register` writes your own app id to `manifest.yml`.

## What is new and what existed before

[CONTRANEXIS](../README.md) (formerly ALIBI) is an earlier project by the same author: a local forensic engine in Python
that runs on a Relate graph. This Forge app is new. It was written in TypeScript in December 2026 for Codegeist and does
not run or include the Python engine. It takes over two ideas from it: a citation for every value, and refusing to
conclude when the data is not clear.

MIT License, see [LICENSE](../LICENSE). AI assistance is described in [AI_USAGE.md](../AI_USAGE.md).
