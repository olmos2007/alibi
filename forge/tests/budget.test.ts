// Steps 01, 02, 04 and 05: one function, two records, one reproducible result.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { checkBudget } from '../src/rules/budget';
import { budgetDocument, budgetRecord, expenseDocument, expenseRecord, issueDocument } from './support/records';
import { code, doc, lines, table, text, paragraph, record } from './support/site';

const codes = (result: ReturnType<typeof checkBudget>) => result.reasons.map((reason) => reason.code);

test('01: 125000 against 100000 is C01 with 25000 USD and 25%', () => {
  const result = checkBudget(expenseDocument(), budgetDocument());
  assert.equal(result.status, 'FINDING');
  assert.equal(result.rule.code, 'C01');
  assert.deepEqual(result.comparison, {
    project: 'P-17', period: '2026-12', limitId: 'B-17', currency: 'USD',
    spent: '125000.00', limit: '100000.00', difference: '25000.00', percent: '25',
  });
  assert.equal(result.headline, 'Spending is 25,000.00 USD (25%) over the approved limit.');
});

test('02: each amount cites its own record and the exact text it was read from', () => {
  const [spent, limit] = checkBudget(expenseDocument(), budgetDocument()).evidence;
  assert.deepEqual(
    [spent!.fragment, spent!.sourceId, spent!.url, spent!.location, spent!.normalized],
    ['"spentTotal": "125000.00"', 'FIN-102', 'https://example.atlassian.net/browse/FIN-102', 'description, code block 1, line 6', '125000.00'],
  );
  assert.deepEqual(
    [limit!.fragment, limit!.sourceId, limit!.url, limit!.location, limit!.normalized],
    ['"approvedLimit": "100000.00"', 'FIN-101', 'https://example.atlassian.net/browse/FIN-101', 'description, code block 1, line 6', '100000.00'],
  );
});

test('05: spending equal to or below the limit is clear and still cites both records', () => {
  for (const [spentTotal, difference] of [['100000.00', '0.00'], ['95000.00', '-5000.00'], ['0.00', '-100000.00']] as const) {
    const result = checkBudget(expenseDocument({ spentTotal }), budgetDocument());
    assert.equal(result.status, 'CLEAR', spentTotal);
    assert.equal(result.comparison?.difference, difference);
    assert.equal(result.comparison?.percent, null);
    assert.equal(result.evidence.length, 2);
  }
});

test('05: other amounts use the same arithmetic', () => {
  const result = checkBudget(expenseDocument({ spentTotal: '1000.00' }), budgetDocument({ approvedLimit: '800.00' }));
  assert.deepEqual([result.comparison?.difference, result.comparison?.percent], ['200.00', '25']);
});

test('03: one cent over the limit is exactly one cent', () => {
  const result = checkBudget(expenseDocument({ spentTotal: '100000.01' }), budgetDocument());
  assert.equal(result.status, 'FINDING');
  assert.deepEqual([result.comparison?.difference, result.comparison?.percent], ['0.01', '<0.01']);
});

test('05: a zero limit gives the amount without a percentage', () => {
  const result = checkBudget(expenseDocument(), budgetDocument({ approvedLimit: '0.00' }));
  assert.equal(result.status, 'FINDING');
  assert.deepEqual([result.comparison?.difference, result.comparison?.percent], ['125000.00', null]);
  assert.equal(result.headline, 'Spending is 125,000.00 USD over the approved limit.');
});

test('04: records that cannot be compared are refused with the reason', () => {
  const cases: [string, Record<string, string | undefined>, Record<string, string | undefined>, string[]][] = [
    ['currency', { currency: 'EUR' }, {}, ['CURRENCY_MISMATCH']],
    ['project', { project: 'P-18' }, {}, ['PROJECT_MISMATCH']],
    ['period', { period: '2026-11' }, {}, ['PERIOD_MISMATCH']],
    ['limit id', { limitId: 'B-18' }, {}, ['LIMIT_MISMATCH']],
    ['approval after the report', { asOf: '2026-12-10T08:59:59+05:00' }, {}, ['APPROVED_AFTER_REPORT']],
    ['approval within the minute of the report', { asOf: '2026-12-10T09:00:30+05:00' }, { approvedAt: '2026-12-10T09:00+05:00' }, ['APPROVED_AFTER_REPORT']],
    ['a forecast instead of a total', { asOf: '2026-12-31T23:59:59+05:00' }, {}, ['EVENT_AFTER_RECORD']],
    ['a planned approval', { asOf: '2026-12-18T12:00:00+05:00' }, { approvedAt: '2026-12-18T12:00:01+05:00' }, ['APPROVED_AFTER_REPORT', 'EVENT_AFTER_RECORD']],
    ['draft limit', {}, { status: 'DRAFT' }, ['LIMIT_NOT_APPROVED']],
    ['no amount', { spentTotal: undefined }, {}, ['MISSING_FIELD']],
    ['empty amount', { spentTotal: ' ' }, {}, ['MISSING_FIELD']],
    ['ambiguous separator', {}, { approvedLimit: '100,000' }, ['UNSUPPORTED_FORMAT']],
    ['negative limit', {}, { approvedLimit: '-1.00' }, ['NEGATIVE_AMOUNT']],
    ['unknown currency', { currency: 'XYZ' }, { currency: 'XYZ' }, ['UNSUPPORTED_CURRENCY', 'UNSUPPORTED_CURRENCY']],
    ['no offset', { asOf: '2026-12-18T12:00:00' }, {}, ['UNKNOWN_OFFSET']],
    ['several at once', { currency: 'EUR', period: '2026-11' }, { status: 'DRAFT' }, ['PERIOD_MISMATCH', 'CURRENCY_MISMATCH', 'LIMIT_NOT_APPROVED']],
  ];
  for (const [name, expense, budget, expected] of cases) {
    const result = checkBudget(expenseDocument(expense), budgetDocument(budget));
    assert.equal(result.status, 'INSUFFICIENT_DATA', name);
    assert.deepEqual(codes(result), expected, name);
    assert.equal(result.comparison, null, name);
  }
});

test('04: approval at the very moment of the report counts, whatever the offset it is written in', () => {
  const result = checkBudget(expenseDocument(), budgetDocument({ approvedAt: '2026-12-18T07:00:00Z' }));
  assert.equal(result.status, 'FINDING');
});

test('04: two limits without an explicit choice are refused and both are shown', () => {
  const twice = issueDocument('FIN-101', doc(
    code(JSON.stringify(budgetRecord())), code(JSON.stringify(budgetRecord({ approvedLimit: '130000.00' }))),
  ));
  const result = checkBudget(expenseDocument(), twice);
  assert.equal(result.status, 'INSUFFICIENT_DATA');
  assert.deepEqual(codes(result), ['AMBIGUOUS_FIELD']);
  assert.deepEqual(result.reasons[0]!.evidence.map((item) => item.normalized), ['100000.00', '130000.00']);
});

test('04: a duplicate JSON key cannot silently replace the limit', () => {
  const body = JSON.stringify(budgetRecord()).replace('"status"', '"approvedLimit":"999999.00","status"');
  assert.deepEqual(codes(checkBudget(expenseDocument(), issueDocument('FIN-101', doc(code(body))))), ['AMBIGUOUS_FIELD']);
});

test('04: the same limit written twice is one fact', () => {
  const twice = issueDocument('FIN-101', doc(code(JSON.stringify(budgetRecord())), lines('approved_limit = 100,000.00')));
  assert.equal(checkBudget(expenseDocument(), twice).status, 'FINDING');
});

test('04: ids that look alike but mix alphabets are refused with an explanation', () => {
  const result = checkBudget(expenseDocument({ project: '\u0420-17' }), budgetDocument());
  assert.deepEqual(codes(result), ['PROJECT_MISMATCH']);
  assert.match(result.reasons[0]!.message, /Cyrillic/);
});

test('04: an expense cannot be its own limit', () => {
  const both = issueDocument('FIN-102', record({ ...budgetRecord(), ...expenseRecord() }));
  assert.deepEqual(codes(checkBudget(both, both)), ['SAME_SOURCE']);
});

test('07: named lines and two-column tables carry the same record as JSON', () => {
  const expense = issueDocument('FIN-102', doc(lines(
    'project_id=P-17', 'period=2026-12', 'limit_id=B-17', 'spent_total=125000.00', 'currency=USD', 'as_of=2026-12-18T12:00:00+05:00',
  )));
  const budget = issueDocument('FIN-101', doc(table(
    ['Field', 'Value'], ['Project', 'P-17'], ['Period', '2026-12'], ['Limit ID', 'B-17'], ['Approved limit', '100,000.00'],
    ['Currency', 'USD'], ['Approval status', 'Approved'], ['Approved at', '2026-12-10T09:00:00+05:00'],
  )));
  const result = checkBudget(expense, budget);
  assert.equal(result.comparison?.difference, '25000.00');
  assert.deepEqual(result.evidence.map((item) => [item.fragment, item.location]), [
    ['spent_total=125000.00', 'description, text 1, line 4'], ['Approved limit | 100,000.00', 'description, table 1, row 5'],
  ]);
});

test('unreadable layouts stop the calculation instead of being skipped', () => {
  const typographic = issueDocument('FIN-101', doc(paragraph('{\u201capprovedLimit\u201d: \u201c100000.00\u201d}')));
  assert.ok(codes(checkBudget(expenseDocument(), typographic)).includes('MALFORMED_JSON'));
  const wide = issueDocument('FIN-101', doc(code(JSON.stringify(budgetRecord())), table(['Owner', 'Approved limit', 'Note'], ['A', '5.00', '-'])));
  assert.deepEqual(codes(checkBudget(expenseDocument(), wide)), ['UNSUPPORTED_TABLE']);
});

test('prose and struck-through text are not evidence', () => {
  const budget = issueDocument('FIN-101', doc(
    paragraph('The approved limit is 900000.00 USD, everything is agreed.'),
    paragraph(text('approved_limit = 500000.00', 'strike')),
    code(JSON.stringify(budgetRecord())),
  ));
  assert.equal(checkBudget(expenseDocument(), budget).comparison?.limit, '100000.00');
});
