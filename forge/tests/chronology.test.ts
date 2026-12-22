// Steps 17 and 23: C03, a completion recorded before the start.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { AuditReport } from '../src/core/runAudit';
import { LATER, operationSite } from './support/cases';
import { confluence, doc, FakeSite, jira, lines, record } from './support/site';

const audit = (site: FakeSite) => site.audit('OPS-5', null, 'C03');
const codes = (report: AuditReport) => report.reasons.map((reason) => reason.code);

test('17: a completion before the start is a finding with both times cited', async () => {
  const report = await audit(operationSite({ completed_at: '2026-12-15T07:30:00+05:00' }));
  assert.deepEqual([report.status, report.headline], ['FINDING', 'The operation is recorded as completed 1 h 30 min before it started.']);
  assert.deepEqual(report.evidence.map((item) => [item.field, item.normalized]), [
    ['startedAt', '2026-12-15T04:00:00.000Z'], ['completedAt', '2026-12-15T02:30:00.000Z'],
  ]);
  assert.equal(report.mode, 'JIRA_ONLY');
});

test('17: a completion after the start is clear', async () => {
  const report = await audit(operationSite());
  assert.deepEqual([report.status, report.headline], ['CLEAR', 'The operation was completed 8 h after it started.']);
});

test('17: 09:00 UTC+5 and 04:00 UTC of one day are the same moment', async () => {
  const report = await audit(operationSite({ completed_at: '2026-12-15T04:00:00Z' }));
  assert.deepEqual([report.status, report.headline], ['CLEAR', 'The operation started and was completed at the same moment.']);
  // Compared as written, 04:00 looks earlier than 09:00.
  const minutes = await audit(operationSite({ started_at: '2026-12-15T09:00+05:00', completed_at: '2026-12-15T04:00Z' }));
  assert.equal(minutes.status, 'CLEAR');
});

test('17: a time without an offset is refused', async () => {
  for (const time of ['2026-12-15T07:30:00', '2026-12-15T07:30:00-00:00']) {
    const report = await audit(operationSite({ completed_at: time }));
    assert.deepEqual([report.status, codes(report)], ['INSUFFICIENT_DATA', ['UNKNOWN_OFFSET']], time);
  }
});

test('17: a missing time is reported once', async () => {
  assert.deepEqual(codes(await audit(operationSite({ completed_at: undefined }))), ['MISSING_FIELD']);
  assert.deepEqual(codes(await audit(operationSite({ operation_id: undefined }))), ['MISSING_FIELD']);
});

test('17: the completion may be stated in a separate record of the same operation', async () => {
  const act = (changes = {}) => doc(lines(...Object.entries({ operation_id: 'OP-42', completed_at: '2026-12-15T08:00:00+05:00', ...changes }).map(([k, v]) => `${k} = ${v}`)));
  const site = operationSite().page('300', act());
  const report = await site.audit('OPS-5', confluence('300'), 'C03');
  assert.deepEqual([report.status, report.evidence[1]!.product], ['FINDING', 'confluence'], 'the chosen record counts, not the issue');
  site.page('300', act({ operation_id: 'OP-43' }));
  assert.deepEqual(codes(await site.audit('OPS-5', confluence('300'), 'C03')), ['OPERATION_MISMATCH']);
  assert.deepEqual(codes(await site.audit('OPS-5', jira('OPS-5'), 'C03')), ['SAME_SOURCE']);
});

test('17: the time of an event is not the time it was entered', async () => {
  // Entered on 20 December about 15 December: the event time decides.
  const report = await audit(operationSite());
  assert.equal(report.evidence[1]!.version.updatedAt, LATER);
  assert.equal(report.evidence[1]!.normalized, '2026-12-15T12:00:00.000Z');
  // A completion later than the last edit is a plan.
  const planned = await audit(operationSite({ completed_at: '2026-12-31T17:00:00+05:00' }));
  assert.deepEqual([planned.status, codes(planned)], ['INSUFFICIENT_DATA', ['EVENT_AFTER_RECORD']]);
});

test('23: overlapping errors leave the order open', async () => {
  const near = { completed_at: '2026-12-15T08:58:00+05:00', completed_at_accuracy: '5 min' };
  assert.deepEqual(codes(await audit(operationSite(near))), ['ORDER_UNCERTAIN']);
  assert.equal((await audit(operationSite({ ...near, completed_at: '2026-12-15T08:50:00+05:00' }))).status, 'FINDING');
  assert.equal((await audit(operationSite({ ...near, completed_at: '2026-12-15T09:06:00+05:00' }))).status, 'CLEAR');
  assert.deepEqual(codes(await audit(operationSite({ ...near, completed_at_accuracy: '5 m' }))), ['UNSUPPORTED_FORMAT']);
});

test('12: an unavailable completion record is not replaced by the time in the issue', async () => {
  const report = await operationSite().audit('OPS-5', confluence('404'), 'C03');
  assert.deepEqual([report.status, report.evidence], ['UNAVAILABLE', []]);
});

test('17: two different start times are refused', async () => {
  const site = operationSite();
  site.issue('OPS-5', doc(...[record({ started_at: '2026-12-15T10:00:00+05:00' }), record({
    operation_id: 'OP-42', started_at: '2026-12-15T09:00:00+05:00', completed_at: '2026-12-15T17:00:00+05:00',
  })].flatMap((item) => item.content as [])), undefined, { updated: LATER });
  assert.deepEqual(codes(await audit(site)), ['AMBIGUOUS_FIELD']);
});
