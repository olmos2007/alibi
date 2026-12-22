// Steps 07 to 12 and 15: the whole chain from API answers to the report, through the real adapters.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { logEntry } from '../src/forge/log';
import { budgetRecord, expenseRecord } from './support/records';
import { confluence, doc, FakeSite, jira, lines, record, table } from './support/site';

const PAGE = '4128771';
const budgetPage = (approvedLimit: string) => doc(table(
  ['Field', 'Value'], ['Project', 'P-17'], ['Period', '2026-12'], ['Limit ID', 'B-17'], ['Approved limit', approvedLimit],
  ['Currency', 'USD'], ['Approval status', 'APPROVED'], ['Approved at', '2026-12-10T09:00:00+05:00'],
));
const newSite = () => new FakeSite().issue('FIN-102', record(expenseRecord())).issue('FIN-101', record(budgetRecord()));

test('08: two Jira issues are read, compared and cited', async () => {
  const report = await newSite().audit('FIN-102', jira('FIN-101'));
  assert.deepEqual([report.status, report.rule.code, report.comparison?.difference, report.mode], ['FINDING', 'C01', '25000.00', 'JIRA_JIRA']);
  assert.deepEqual(report.evidence.map((item) => item.url), [
    'https://example.atlassian.net/browse/FIN-102', 'https://example.atlassian.net/browse/FIN-101',
  ]);
  assert.match(report.limitations.join(' '), /No separate approved document/);
});

test('07: editing only the budget issue changes the result and its recorded time', async () => {
  const site = newSite();
  const before = await site.audit('FIN-102', jira('FIN-101'));
  site.issue('FIN-101', record(budgetRecord({ approvedLimit: '110000.00' })));
  const after = await site.audit('FIN-102', jira('FIN-101'));
  assert.deepEqual([before.comparison?.difference, after.comparison?.difference], ['25000.00', '15000.00']);
  assert.equal(before.evidence[0]!.version.updatedAt, after.evidence[0]!.version.updatedAt);
  assert.notEqual(before.evidence[1]!.version.updatedAt, after.evidence[1]!.version.updatedAt);
});

test('09: the warning disappears after the amount is corrected, and another pair works the same way', async () => {
  const site = newSite();
  assert.equal((await site.audit('FIN-102', jira('FIN-101'))).status, 'FINDING');
  site.issue('FIN-102', record(expenseRecord({ spentTotal: '100000.00' })));
  assert.equal((await site.audit('FIN-102', jira('FIN-101'))).status, 'CLEAR');

  const other = { project: 'P-30', limitId: 'B-30' };
  site.issue('OPS-8', record(expenseRecord({ ...other, spentTotal: '70.10' }))).issue('OPS-7', record(budgetRecord({ ...other, approvedLimit: '70.00' })));
  assert.equal((await site.audit('OPS-8', jira('OPS-7'))).comparison?.difference, '0.10');
});

test('11: the limit comes only from the selected page, not from the old Jira issue', async () => {
  const site = newSite().page(PAGE, budgetPage('130000.00'));
  const report = await site.audit('FIN-102', confluence(PAGE));
  assert.deepEqual([report.status, report.comparison?.limit, report.mode], ['CLEAR', '130000.00', 'JIRA_CONFLUENCE']);
  assert.equal(report.evidence[1]!.url, `https://example.atlassian.net/wiki/pages/viewpage.action?pageId=${PAGE}`);
  assert.deepEqual(site.requests, ['issue FIN-102', `page ${PAGE}`]);
});

test('10, 12: a new page version is read on the next run and shown in the evidence', async () => {
  const site = newSite().page(PAGE, budgetPage('130000.00'));
  assert.equal((await site.audit('FIN-102', confluence(PAGE))).evidence[1]!.version.number, 1);
  site.page(PAGE, budgetPage('100000.00'));
  const report = await site.audit('FIN-102', confluence(PAGE));
  assert.deepEqual([report.status, report.comparison?.difference, report.evidence[1]!.version.number], ['FINDING', '25000.00', 2]);
});

test('11: a page with named lines is read as well as a table', async () => {
  const site = newSite().page(PAGE, doc(lines(
    'project_id=P-17', 'period=2026-12', 'limit_id=B-17', 'approved_limit=100000.00', 'currency=USD',
    'approval_status=APPROVED', 'approved_at=2026-12-10T09:00:00+05:00',
  )));
  assert.equal((await site.audit('FIN-102', confluence(PAGE))).comparison?.difference, '25000.00');
});

test('12: without access to a record nothing from either record is shown', async () => {
  const secret = 'Board only: layoffs budget';
  for (const [denied, budget] of [['FIN-101', jira('FIN-101')], [PAGE, confluence(PAGE)], ['FIN-102', jira('FIN-101')]] as const) {
    const site = newSite().issue('FIN-101', record(budgetRecord()), secret).page(PAGE, budgetPage('100000.00'), secret);
    assert.equal((await site.audit('FIN-102', budget)).status, 'FINDING');
    site.denied.add(denied);
    const report = await site.audit('FIN-102', budget);
    assert.equal(report.status, 'UNAVAILABLE', denied);
    assert.equal(report.comparison, null);
    assert.deepEqual([report.evidence, report.reasons], [[], []]);
    assert.doesNotMatch(JSON.stringify(report), /100000|125000|100,000|layoffs|P-17|FIN-10|4128771/);
  }
});

test('12: a hidden record and a record that never existed give the same answer', async () => {
  const site = newSite();
  site.denied.add('FIN-101');
  const hidden = await site.audit('FIN-102', jira('FIN-101'));
  const missing = await site.audit('FIN-102', jira('FIN-999'));
  assert.deepEqual(hidden, missing);
});

test('12: an unavailable page is never replaced by the Jira limit', async () => {
  const site = newSite();
  const report = await site.audit('FIN-102', confluence(PAGE));
  assert.equal(report.status, 'UNAVAILABLE');
  assert.deepEqual(site.requests, ['issue FIN-102', `page ${PAGE}`]);
  assert.match(report.failures[0]!.message, /choose a Jira issue instead/);
});

test('an archived or draft page does not state a limit', async () => {
  for (const status of ['archived', 'trashed', 'draft']) {
    const site = newSite().page(PAGE, budgetPage('100000.00'), 'Approved budget', status);
    const report = await site.audit('FIN-102', confluence(PAGE));
    assert.deepEqual([report.status, report.reasons.map((reason) => reason.code)], ['INSUFFICIENT_DATA', ['SOURCE_NOT_CURRENT']], status);
  }
});

test('an issue without a description is incomplete, not clear', async () => {
  const report = await newSite().issue('FIN-102', null).audit('FIN-102', jira('FIN-101'));
  assert.equal(report.status, 'INSUFFICIENT_DATA');
  assert.equal(report.reasons.filter((reason) => reason.code === 'MISSING_FIELD').length, 6);
});

test('08: repeated runs on unchanged data give the same report', async () => {
  const site = newSite();
  assert.deepEqual(await site.audit('FIN-102', jira('FIN-101')), await site.audit('FIN-102', jira('FIN-101')));
});

test('21: one run asks for each record exactly once', async () => {
  const site = newSite();
  await site.audit('FIN-102', jira('FIN-101'));
  assert.deepEqual(site.requests, ['issue FIN-102', 'issue FIN-101']);
});

test('20: the log line carries codes and durations, never content', async () => {
  const site = newSite().issue('FIN-101', record(budgetRecord({ status: 'SECRET-DRAFT' })), 'Secret title');
  const entry = JSON.stringify(logEntry(await site.audit('FIN-102', jira('FIN-101'))));
  assert.match(entry, /"status":"INSUFFICIENT_DATA"/);
  assert.match(entry, /LIMIT_NOT_APPROVED/);
  assert.doesNotMatch(entry, /SECRET|Secret|FIN-|P-17|100000|125000/);
});
