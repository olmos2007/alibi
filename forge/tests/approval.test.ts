// Steps 16 and 23: C02, a payment before its required approval.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { AuditReport } from '../src/core/runAudit';
import { APPROVER, approvedAtTen, LATER, OTHER_PERSON, payment, paymentSite } from './support/cases';
import { doc, code, FakeSite, jira, paragraph, response } from './support/site';

const audit = (site: FakeSite) => site.audit('PAY-7', jira('PAY-1'), 'C02');
const codes = (report: AuditReport) => report.reasons.map((reason) => reason.code);

test('16: paid at 09:00 and approved at 10:00 is a finding with both moments cited', async () => {
  const report = await audit(paymentSite({ paid_at: '2026-12-15T09:00:00+05:00' }));
  assert.deepEqual([report.status, report.rule.code], ['FINDING', 'C02']);
  assert.equal(report.headline, 'The payment was made 1 h before the required approval.');
  assert.deepEqual(report.evidence.map((item) => [item.field, item.fragment, item.normalized, item.location]), [
    ['paidAt', '"paid_at": "2026-12-15T09:00:00+05:00"', '2026-12-15T04:00:00.000Z', 'description, code block 1, line 4'],
    ['approvedAt', 'In Review \u2192 Approved', '2026-12-15T05:00:00.000Z', 'history, change 50002'],
  ]);
});

test('16: paid after the approval is clear', async () => {
  const report = await audit(paymentSite());
  assert.deepEqual([report.status, report.headline], ['CLEAR', 'The payment was made after the required approval.']);
  assert.equal(report.evidence.length, 2);
});

test('16: without an approval in the history nothing is claimed', async () => {
  const report = await audit(paymentSite().history('PAY-7', ...approvedAtTen.slice(0, 2)));
  assert.deepEqual([report.status, codes(report)], ['INSUFFICIENT_DATA', ['APPROVAL_NOT_FOUND']]);
});

test('16: the word "approved" in the text or in a field is not an approval', async () => {
  const site = paymentSite().history('PAY-7', ...approvedAtTen.slice(0, 2));
  site.issue('PAY-7', doc(
    paragraph('Одобрено директором. Approved by the director at 08:00.'), paragraph('approval_status = APPROVED'),
    code(JSON.stringify({ operation_id: 'OP-42', operation_type: 'supplier-payment', paid_at: '2026-12-15T11:00:00+05:00', approved_at: '2026-12-15T08:00:00+05:00' })),
  ), undefined, { updated: LATER });
  assert.deepEqual(codes(await audit(site)), ['APPROVAL_NOT_FOUND']);
});

test('16: the right status set by the wrong person is not an approval', async () => {
  const [created, review, approval] = approvedAtTen;
  const wrong = { ...approval!, by: OTHER_PERSON };
  const report = await audit(paymentSite().history('PAY-7', created!, review!, wrong));
  assert.deepEqual([report.status, codes(report)], ['INSUFFICIENT_DATA', ['APPROVER_NOT_AUTHORIZED']]);

  // The approver repeats it after the payment: only that second change counts.
  const late = await audit(paymentSite().history('PAY-7', created!, review!, wrong,
    { at: '2026-12-15T12:00:00.000+0500', by: OTHER_PERSON, from: 'Approved', to: 'In Review' },
    { at: '2026-12-15T13:00:00.000+0500', by: APPROVER, from: 'In Review', to: 'Approved' }));
  assert.deepEqual([late.status, late.headline], ['FINDING', 'The payment was made 2 h before the required approval.']);
  assert.match(late.details.join(' '), /set by someone the policy does not name/);
});

test('16: an approval that was withdrawn before the payment does not count, one withdrawn later does', async () => {
  const back = (at: string) => ({ at, by: OTHER_PERSON, from: 'Approved', to: 'In Review' });
  const withdrawn = await audit(paymentSite().history('PAY-7', ...approvedAtTen, back('2026-12-15T10:30:00.000+0500')));
  assert.deepEqual([withdrawn.status, codes(withdrawn)], ['INSUFFICIENT_DATA', ['APPROVAL_WITHDRAWN']]);
  const later = await audit(paymentSite().history('PAY-7', ...approvedAtTen, back('2026-12-16T10:30:00.000+0500')));
  assert.equal(later.status, 'CLEAR');
  const again = await audit(paymentSite().history('PAY-7', ...approvedAtTen, back('2026-12-15T10:30:00.000+0500'),
    { at: '2026-12-15T10:45:00.000+0500', by: APPROVER, from: 'In Review', to: 'Approved' }));
  assert.equal(again.status, 'CLEAR');
  const paid = await audit(paymentSite().history('PAY-7', ...approvedAtTen,
    { at: '2026-12-15T10:30:00.000+0500', by: OTHER_PERSON, from: 'Approved', to: 'Paid' }));
  assert.equal(paid.status, 'CLEAR', 'moving on is not a withdrawal');
});

test('23: with an error of 2 minutes on both sides 09:59 against 10:00 has no order, 09:30 does', async () => {
  const measured = (paid_at: string) => paymentSite({ paid_at, paid_at_accuracy: '2 min' }, { approval_time_accuracy: 'PT2M' });
  const close = await audit(measured('2026-12-15T09:59:00+05:00'));
  assert.deepEqual([close.status, codes(close)], ['INSUFFICIENT_DATA', ['ORDER_UNCERTAIN']]);
  const early = await audit(measured('2026-12-15T09:30:00+05:00'));
  assert.deepEqual([early.status, early.headline], ['FINDING', 'The payment was made 30 min before the required approval.']);
  assert.match(early.details.join(' '), /\u00b1 2 min/);
  assert.equal((await audit(paymentSite({ paid_at: '2026-12-15T09:59:00+05:00' }))).status, 'FINDING', 'without a stated error it is a minute earlier');
});

test('23: a payment written to the minute is not ordered against an approval within that minute', async () => {
  const [created, review, approval] = approvedAtTen;
  const site = paymentSite({ paid_at: '2026-12-15T10:00+05:00' }).history('PAY-7', created!, review!, { ...approval!, at: '2026-12-15T10:00:30.000+0500' });
  assert.deepEqual(codes(await audit(site)), ['ORDER_UNCERTAIN']);
});

test('16: a return to the very first status is a withdrawal too', async () => {
  const report = await audit(paymentSite().history('PAY-7',
    { at: '2026-12-15T10:00:00.000+0500', by: APPROVER, from: 'To Do', to: 'Approved' },
    { at: '2026-12-15T10:30:00.000+0500', by: OTHER_PERSON, from: 'Approved', to: 'To Do' }));
  assert.deepEqual(codes(report), ['APPROVAL_WITHDRAWN']);
});

test('23: the accuracy of the approval counts as much as that of the payment', async () => {
  const site = paymentSite({ paid_at: '2026-12-15T09:59:00+05:00' }, { approval_time_accuracy: '2 min' });
  assert.deepEqual(codes(await audit(site)), ['ORDER_UNCERTAIN']);
});

test('16: a policy that does not govern the operation proves nothing', async () => {
  const cases = [
    [{ policy_status: 'DRAFT' }, 'POLICY_NOT_APPROVED'],
    [{ operation_type: 'travel' }, 'OPERATION_TYPE_MISMATCH'],
    [{ effective_from: '2026-12-16T00:00:00+05:00' }, 'POLICY_NOT_IN_FORCE'],
    [{ approver_ids: undefined }, 'MISSING_FIELD'],
    [{ approver_ids: 'the director' }, 'UNSUPPORTED_FORMAT'],
    [{ required_status: undefined }, 'MISSING_FIELD'],
  ] as const;
  for (const [policy, expected] of cases) {
    const report = await audit(paymentSite({ paid_at: '2026-12-15T09:00:00+05:00' }, policy));
    assert.deepEqual([report.status, codes(report)], ['INSUFFICIENT_DATA', [expected]], expected);
  }
});

test('16: a payment planned for later than the last edit of the issue has not happened', async () => {
  const report = await audit(paymentSite({ paid_at: '2026-12-25T09:00:00+05:00' }));
  assert.deepEqual([report.status, codes(report)], ['INSUFFICIENT_DATA', ['EVENT_AFTER_RECORD']]);
});

test('16: the history is read to its end, however many pages it takes', async () => {
  const noise = Array.from({ length: 230 }, (_, i) => ({ at: new Date(Date.UTC(2026, 11, 15, 2, 0, i)).toISOString() }));
  const site = paymentSite({ paid_at: '2026-12-15T09:00:00+05:00' }).history('PAY-7', ...noise, ...approvedAtTen);
  const report = await audit(site);
  assert.equal(report.status, 'FINDING');
  assert.deepEqual(site.requests.filter((line) => line.startsWith('history')), ['history PAY-7 from 0', 'history PAY-7 from 100', 'history PAY-7 from 200']);
});

test('16: a history that breaks off is never used in part', async () => {
  const noise = Array.from({ length: 120 }, () => ({ at: '2026-12-15T02:00:00.000Z' }));
  const answers = {
    'a refused page': () => response(403, {}),
    'a server error': () => response(500, {}),
    'an empty page': () => response(200, { startAt: 100, maxResults: 100, total: 123, isLast: true, values: [] }),
    'a page without a total': () => response(200, { values: [] }),
    'the first page again': () => response(200, { total: 123, values: [{ id: '50000', created: '2026-12-15T02:00:00.000Z', items: [] }] }),
  };
  for (const [name, answer] of Object.entries(answers)) {
    const site = paymentSite({ paid_at: '2026-12-15T09:00:00+05:00' }).history('PAY-7', ...noise, ...approvedAtTen);
    site.changelogAnswer = (_key, startAt, usual) => (startAt === 0 ? usual : answer());
    const report = await audit(site);
    assert.deepEqual([report.status, report.evidence, report.reasons], ['UNAVAILABLE', [], []], name);
  }
});

test('16: the order of the history is taken from its times, not from the order of the answer', async () => {
  // Read as listed, the review of 08:00 would look like a withdrawal of the approval.
  assert.equal((await audit(paymentSite().history('PAY-7', ...approvedAtTen.toReversed()))).status, 'CLEAR');
});

test('16: an entry that arrives twice because the pages shifted is counted once', async () => {
  const noise = (length: number) => Array.from({ length }, () => ({ at: '2026-12-15T02:00:00.000Z' }));
  const [, review, approval] = approvedAtTen;
  const site = paymentSite({ paid_at: '2026-12-15T09:00:00+05:00' }).history('PAY-7', ...noise(99), review!, ...noise(20), approval!);
  let shifted = false;
  site.changelogAnswer = (_key, startAt, usual) => {
    if (startAt === 0 || shifted) return usual;
    shifted = true;
    const again = { id: '50099', created: review!.at, items: [{ fieldId: 'status', fromString: review!.from, toString: review!.to }] };
    return { ...usual, json: async () => { const body = (await usual.json()) as { values: unknown[] }; return { ...body, values: [again, ...body.values.slice(0, -1)] }; } };
  };
  const report = await audit(site);
  assert.deepEqual([report.status, site.requests.filter((line) => line.startsWith('history')).at(-1)], ['FINDING', 'history PAY-7 from 120']);
  assert.match(report.details.join(' '), /read to its end: 2 status changes/);
});

test('a history longer than the check can read is reported, not cut', async () => {
  const site = paymentSite().history('PAY-7', ...Array.from({ length: 2_001 }, () => ({ at: '2026-12-15T02:00:00.000Z' })));
  const report = await audit(site);
  assert.deepEqual([report.status, report.failures.map((failure) => failure.kind)], ['UNAVAILABLE', ['INCOMPLETE']]);
});

test('names and addresses from the history never leave the adapter', async () => {
  const report = await audit(paymentSite().issue('PAY-7', payment(), undefined, { updated: LATER }));
  assert.doesNotMatch(JSON.stringify(report), /Secret Name|secret@example\.com|5b10ac8d82e05b22cc7d4ef5/);
});

test('16: approvers are named by a mention; a typed name identifies nobody', async () => {
  const mention = (name: string, id: string) => ({ type: 'mention', attrs: { id, text: name, accessLevel: '' } });
  const policy = (...approvers: (string | object)[]) => doc(
    paragraph('Operation type: supplier-payment'), paragraph('Policy status: APPROVED'), paragraph('Effective from: 2026-01-01T00:00:00+05:00'),
    paragraph('Required status: Approved'), paragraph('Approvers: ', ...approvers as string[]),
  );
  const run = async (...approvers: (string | object)[]) => {
    const report = await audit(paymentSite({ paid_at: '2026-12-15T09:00:00+05:00' }).issue('PAY-1', policy(...approvers)));
    assert.doesNotMatch(JSON.stringify(report), new RegExp(`${APPROVER}|[\uE000-\uE002]`), 'neither an account id nor its marks are shown');
    return [report.status, ...codes(report)];
  };
  const [listed, other] = [mention('@Olmos Turaev', APPROVER), mention('@Ann Lee', OTHER_PERSON)];
  assert.deepEqual(await run(listed), ['FINDING']);
  assert.deepEqual(await run(other, ' ', listed), ['FINDING']);
  assert.deepEqual(await run(other, ', ', mention('@Olmos Turaev', '712020:bbbbbbbb-0000-4000-8000-000000000002')), ['INSUFFICIENT_DATA', 'APPROVER_NOT_AUTHORIZED'], 'the same name, another person');
  for (const typed of ['@Olmos Turaev', 'FinanceDirector', 'the finance director']) assert.deepEqual(await run(typed), ['INSUFFICIENT_DATA', 'UNSUPPORTED_FORMAT'], typed);
  assert.deepEqual(await run(listed, ' or the finance director'), ['INSUFFICIENT_DATA', 'UNSUPPORTED_FORMAT']);
});
