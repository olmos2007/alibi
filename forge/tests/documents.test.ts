// Step 19: C05, a document that the policy requires is not there.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { AuditReport } from '../src/core/runAudit';
import { deliverySite, file } from './support/cases';
import { confluence, FakeSite } from './support/site';

const audit = (site: FakeSite) => site.audit('PAY-8', confluence('901'), 'C05');
const codes = (report: AuditReport) => report.reasons.map((reason) => reason.code);
const act = file('Acceptance_act_OP-42.pdf');
const invoice = file('invoice 118.pdf');

test('19: with the complete list read, a missing act is a finding', async () => {
  const report = await audit(deliverySite([invoice, file('photo.jpg')]));
  assert.deepEqual([report.status, report.headline], ['FINDING', '1 of 2 required documents is not attached to the issue.']);
  assert.deepEqual(report.evidence.map((item) => [item.field, item.fragment, item.normalized, item.product]), [
    ['missingDocument', '"required_documents":"Acceptance act; Invoice"', 'Acceptance act', 'confluence'],
    ['attachments', 'invoice 118.pdf; photo.jpg', '2', 'jira'],
  ]);
});

test('19: an empty list is a complete list', async () => {
  const report = await audit(deliverySite([]));
  assert.deepEqual([report.status, report.headline], ['FINDING', '2 of 2 required documents are not attached to the issue.']);
  assert.equal(report.evidence.at(-1)!.fragment, 'No files are attached');
});

test('19: with every document attached the check is clear and cites the files', async () => {
  const report = await audit(deliverySite([file('photo.jpg'), act, invoice]));
  assert.deepEqual([report.status, report.headline], ['CLEAR', 'All 2 required documents are attached to the issue.']);
  assert.deepEqual(report.evidence.slice(1).map((item) => item.fragment), ['Acceptance_act_OP-42.pdf', 'invoice 118.pdf']);
});

test('19: without a confirmed list nothing is claimed', async () => {
  for (const list of [undefined, null, 'none', [invoice, { id: '1' }]]) {
    const report = await audit(deliverySite(list));
    assert.deepEqual([report.status, codes(report)], ['INSUFFICIENT_DATA', ['LIST_NOT_CONFIRMED']], String(list));
  }
});

test('19: a similar or empty file is neither a proof nor a violation', async () => {
  for (const doubtful of [file('Draft acceptance act.pdf'), file('acceptance act.pdf', 0)]) {
    const report = await audit(deliverySite([invoice, doubtful]));
    assert.deepEqual([report.status, codes(report)], ['INSUFFICIENT_DATA', ['DOCUMENT_UNCLEAR']], doubtful.filename);
  }
  assert.equal((await audit(deliverySite([invoice, file('Acceptance activity.pdf')]))).status, 'FINDING', 'whole words only');
  const mixed = await audit(deliverySite([file('Draft acceptance act.pdf')]));
  assert.deepEqual([mixed.status, mixed.evidence[0]!.normalized, codes(mixed)], ['FINDING', 'Invoice', ['DOCUMENT_UNCLEAR']]);
});

test('19: the requirement must come from a policy that governs the operation', async () => {
  const cases = [
    [{ required_documents: undefined }, 'MISSING_FIELD'],
    [{ policy_status: 'DRAFT' }, 'POLICY_NOT_APPROVED'],
    [{ operation_type: 'travel' }, 'OPERATION_TYPE_MISMATCH'],
    [{ effective_from: '2026-12-16T00:00:00+05:00' }, 'POLICY_NOT_IN_FORCE'],
    [{ documents_location: 'PAPER_ARCHIVE' }, 'UNSUPPORTED_LOCATION'],
  ] as const;
  for (const [policy, expected] of cases) {
    const report = await audit(deliverySite([invoice], policy));
    assert.deepEqual([report.status, codes(report)], ['INSUFFICIENT_DATA', [expected]], expected);
  }
});

test('19: an operation that is not completed owes no documents yet', async () => {
  assert.deepEqual(codes(await audit(deliverySite([], {}, { completed_at: undefined }))), ['MISSING_FIELD']);
  assert.deepEqual(codes(await audit(deliverySite([], {}, { completed_at: '2027-01-15T17:00:00+05:00' }))), ['EVENT_AFTER_RECORD']);
});

test('19: a closed policy page gives nothing away', async () => {
  const site = deliverySite([invoice]);
  site.denied.add('901');
  const report = await audit(site);
  assert.equal(report.status, 'UNAVAILABLE');
  assert.doesNotMatch(JSON.stringify(report), /invoice|Acceptance|901|PAY-8/i);
});
