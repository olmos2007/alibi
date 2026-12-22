// Step 18: C04, an issue closed although its required test had failed. It was closed on 15 December at 18:00 UTC+5.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { AuditReport } from '../src/core/runAudit';
import { releaseSite, run, testReport } from './support/cases';
import { confluence, doc, FakeSite, paragraph, table } from './support/site';

const audit = (site: FakeSite) => site.audit('REL-3', confluence('900'), 'C04');
const codes = (report: AuditReport) => report.reasons.map((reason) => reason.code);
const at = (time: string) => `2026-12-15T${time}+05:00`;

test('18: closed with a failed required test of the same build is a finding', async () => {
  const report = await audit(releaseSite([run('PASSED', at('15:00:00')), run('FAILED', at('17:00:00'))]));
  assert.deepEqual([report.status, report.headline], ['FINDING', 'The issue was closed although the last attempt of its required test had failed.']);
  assert.deepEqual(report.evidence.map((item) => [item.field, item.fragment, item.normalized]), [
    ['closedAt', 'Status: Done', '2026-12-15T13:00:00.000Z'],
    ['result', '1.4.2 | payments-regression | FAILED | 2026-12-15T17:00:00+05:00', 'FAILED'],
  ]);
});

test('18: a successful repeat before the closing removes the warning, whatever the order of rows', async () => {
  const [failed, passed] = [run('FAILED', at('15:00:00')), run('Passed', at('17:00:00'))];
  for (const rows of [[failed, passed], [passed, failed]]) assert.equal((await audit(releaseSite(rows))).status, 'CLEAR');
});

test('18: a repeat after the closing does not repair it', async () => {
  const report = await audit(releaseSite([run('FAILED', at('17:00:00')), run('PASSED', at('19:00:00'))]));
  assert.equal(report.status, 'FINDING');
  assert.match(report.details.join(' '), /after the closing are not counted: 1/);
});

test('18: failures of another build or another test are not counted', async () => {
  const report = await audit(releaseSite([
    run('PASSED', at('15:00:00')), run('FAILED', at('17:00:00'), '1.4.3'), run('FAILED', at('17:00:00'), '1.4.2', 'smoke'),
  ]));
  assert.equal(report.status, 'CLEAR');
  assert.match(report.details.join(' '), /other builds or tests are not counted: 2/);
});

test('18: without a run of this build before the closing nothing is claimed', async () => {
  for (const rows of [[run('PASSED', at('15:00:00'), '1.4.1')], [run('PASSED', at('19:00:00'))], []]) {
    assert.deepEqual(codes(await audit(releaseSite(rows))), ['TEST_RUN_NOT_FOUND']);
  }
});

test('18: an open issue is not a pass', async () => {
  const open = { status: { name: 'In Progress', statusCategory: { key: 'indeterminate' } } };
  const report = await audit(releaseSite([run('PASSED', at('15:00:00'))], open));
  assert.deepEqual([report.status, codes(report)], ['INSUFFICIENT_DATA', ['ISSUE_NOT_CLOSED']]);
  assert.deepEqual(codes(await audit(releaseSite([run('PASSED', at('15:00:00'))], { statuscategorychangedate: null }))), ['CLOSING_TIME_UNKNOWN']);
  assert.deepEqual(codes(await audit(releaseSite([run('PASSED', at('15:00:00'))], { status: undefined }))), ['CLOSING_TIME_UNKNOWN']);
});

test('18: a last attempt without a verdict, or two that contradict each other, is not decided', async () => {
  assert.deepEqual(codes(await audit(releaseSite([run('PASSED', at('15:00:00')), run('SKIPPED', at('17:00:00'))]))), ['NO_VERDICT']);
  const tie = [run('PASSED', at('17:00:00')), run('FAILED', at('17:00:00'))];
  assert.deepEqual(codes(await audit(releaseSite(tie))), ['AMBIGUOUS_ATTEMPT']);
  assert.deepEqual(codes(await audit(releaseSite(tie.toReversed()))), ['AMBIGUOUS_ATTEMPT']);
  assert.equal((await audit(releaseSite([run('FAILED', at('17:00:00')), run('FAILED', at('17:00:00'))]))).status, 'FINDING');
});

test('18: an attempt within the very minute of the closing decides only if it changes nothing', async () => {
  const minute = '2026-12-15T18:00+05:00';
  assert.deepEqual(codes(await audit(releaseSite([run('FAILED', at('15:00:00')), run('PASSED', minute)]))), ['ORDER_UNCERTAIN']);
  assert.equal((await audit(releaseSite([run('PASSED', at('15:00:00')), run('PASSED', minute)]))).status, 'CLEAR');
  assert.deepEqual(codes(await audit(releaseSite([run('PASSED', minute)]))), ['ORDER_UNCERTAIN']);
});

test('18: a row that almost names the build or the test stops the check', async () => {
  for (const similar of [run('FAILED', at('17:00:00'), '1.4.2', 'Payments-Regression'), run('FAILED', at('17:00:00'), '1-4-2'), run('FAILED', at('17:00:00'), '1.4.2', 'p\u0430yments-regression')]) {
    assert.deepEqual(codes(await audit(releaseSite([run('PASSED', at('15:00:00')), similar]))), ['SIMILAR_IDENTIFIER'], similar.join());
  }
});

test('18: a report that cannot be read completely stops the check', async () => {
  assert.deepEqual(codes(await audit(releaseSite([run('FAILED', '15.12.2026 17:00')]))), ['UNSUPPORTED_FORMAT']);
  assert.deepEqual(codes(await audit(releaseSite([run('FAILED', '2026-12-15T17:00:00')]))), ['UNKNOWN_OFFSET']);
  const site = releaseSite([]);
  site.page('900', doc(paragraph('All tests passed.')));
  assert.deepEqual(codes(await audit(site)), ['MISSING_FIELD']);
  site.page('900', doc(table(['Build', 'Test', 'Result'], ['1.4.2', 'payments-regression', 'PASSED'])));
  assert.deepEqual(codes(await audit(site)), ['UNSUPPORTED_TABLE']);
});

test('18: a run dated later than the report itself has not taken place', async () => {
  const later = { statuscategorychangedate: '2026-12-22T18:00:00.000+0500', updated: '2026-12-22T18:00:00.000+0500' };
  const planned = releaseSite([run('FAILED', at('17:00:00')), run('PASSED', '2026-12-21T17:00:00+05:00')], later);
  assert.deepEqual(codes(await audit(planned)), ['EVENT_AFTER_RECORD']);
});

test('18: columns may stand in any order and next to others', async () => {
  const site = releaseSite([]);
  site.page('900', doc(table(['Owner', 'Finished at', 'Result', 'Test ID', 'Build ID'], ['QA', at('17:00:00'), 'FAILED', 'payments-regression', '1.4.2'], ['', '', '', '', ''])));
  const report = await audit(site);
  assert.equal(report.status, 'FINDING');
  assert.match(report.details.join(' '), /other builds or tests are not counted: 0/, 'an empty row is not a run');
});

test('18: the report is read anew on every run', async () => {
  const site = releaseSite([run('FAILED', at('17:00:00'))]);
  assert.equal((await audit(site)).status, 'FINDING');
  site.page('900', testReport(run('FAILED', at('17:00:00')), run('PASSED', at('17:30:00'))), 'Test report');
  assert.equal((await audit(site)).status, 'CLEAR');
  site.denied.add('900');
  assert.equal((await audit(site)).status, 'UNAVAILABLE');
});
