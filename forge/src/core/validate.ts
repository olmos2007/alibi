// Decides whether an expense record and a budget record may be compared at all.
// Every mismatch is reported, not only the first, so that one correction round is enough.

import { identifier, instant, state } from './fieldSpecs';
import { differOnlyByAlphabet, formatMinor, parseCurrency, parseMoney, parsePeriod, type Instant, type Money } from './normalize';
import { notYetHappened, unsuitableReference } from './reasons';
import { readRecord, type FieldSpec, type RecordReading, type RecordSpec } from './record';
import { moment, orderOf, type Moment } from './timeOrder';
import type { Evidence, Reason, ReasonCode, SourceDocument } from './types';

export interface BudgetKey {
  project: string;
  period: string;
  limitId: string;
  currency: string;
}

export interface ExpenseRecord extends BudgetKey {
  spentTotal: Money;
  asOf: Instant;
}

export interface BudgetRecord extends BudgetKey {
  approvedLimit: Money;
  status: string;
  approvedAt: Instant;
}

const same = (value: string): string => value;

/** The fields that tie an expense to its limit; both records must state them identically. */
export function keyFields<V extends BudgetKey>() {
  return {
    project: identifier('the project', 'P-17', 'project', 'project_id'),
    period: { names: ['period'], label: 'the period', example: '2026-12', parse: parsePeriod, show: same },
    limitId: identifier('the limit id', 'B-17', 'limit_id'),
    currency: { names: ['currency'], label: 'the currency', example: 'USD', parse: parseCurrency, show: same },
  } as unknown as { [K in keyof BudgetKey]: FieldSpec<V, K> };
}

export const moneyField = {
  example: '100000.00',
  critical: true,
  parse: (raw: string, known: { currency?: string }) => (known.currency ? parseMoney(raw, known.currency) : null),
  show: (value: Money) => formatMinor(value.minor, value.currency),
};

export const EXPENSE_RECORD: RecordSpec<ExpenseRecord> = {
  role: 'expense',
  title: 'expense record',
  fields: {
    ...keyFields<ExpenseRecord>(),
    spentTotal: { ...moneyField, names: ['spent_total'], label: 'the total spent' },
    asOf: instant('the date of the total', 'as_of'),
  },
};

export const BUDGET_RECORD: RecordSpec<BudgetRecord> = {
  role: 'budget',
  title: 'budget record',
  fields: {
    ...keyFields<BudgetRecord>(),
    approvedLimit: { ...moneyField, names: ['approved_limit'], label: 'the approved limit' },
    status: state('the approval status', 'APPROVED', 'status', 'approval_status'),
    approvedAt: instant('the approval time', 'approved_at'),
  },
};

export type Comparable =
  | { ok: true; expense: ExpenseRecord; budget: BudgetRecord; spentEvidence: Evidence; limitEvidence: Evidence }
  | { ok: false; reasons: Reason[] };

export function validateComparison(expenseDocument: SourceDocument, budgetDocument: SourceDocument): Comparable {
  const unsuitable = unsuitableReference(expenseDocument, budgetDocument, 'budget', BUDGET_RECORD.title);
  if (unsuitable) return { ok: false, reasons: [unsuitable] };

  const expense = readRecord(expenseDocument, EXPENSE_RECORD);
  const budget = readRecord(budgetDocument, BUDGET_RECORD);
  const { asOf } = expense.values;
  const reasons = [
    ...expense.reasons, ...budget.reasons,
    ...budgetConflicts(expense, budget, asOf ? { at: moment(asOf), evidence: expense.evidence.asOf!, when: 'at the date of the expense total' } : null),
    ...planned(expenseDocument, expense.values.asOf, expense.evidence.asOf, 'The date of the total'),
    ...planned(budgetDocument, budget.values.approvedAt, budget.evidence.approvedAt, 'The approval time'),
  ];
  if (reasons.length > 0) return { ok: false, reasons };
  return {
    ok: true,
    expense: expense.values as ExpenseRecord,
    budget: budget.values as BudgetRecord,
    spentEvidence: expense.evidence.spentTotal!,
    limitEvidence: budget.evidence.approvedLimit!,
  };
}

function planned(document: SourceDocument, stated: Instant | undefined, cited: Evidence | undefined, label: string): Reason[] {
  const reason = stated && cited ? notYetHappened(document, moment(stated), cited, label) : null;
  return reason ? [reason] : [];
}

const MUST_MATCH: readonly (readonly [keyof BudgetKey, ReasonCode, string])[] = [
  ['project', 'PROJECT_MISMATCH', 'The two records belong to different projects.'],
  ['period', 'PERIOD_MISMATCH', 'The two records cover different periods.'],
  ['limitId', 'LIMIT_MISMATCH', 'The two records refer to different limits.'],
  ['currency', 'CURRENCY_MISMATCH', 'The amounts are in different currencies. No exchange rate is applied.'],
];

/** Why this budget does not govern this spending. `happened` is the moment at which the limit had to be approved. */
export function budgetConflicts(
  subject: RecordReading<BudgetKey>, budget: RecordReading<BudgetRecord>, happened: { at: Moment; evidence: Evidence; when: string } | null,
): Reason[] {
  const reasons: Reason[] = [];
  const cite = (...items: (Evidence | undefined)[]) => items.filter((item) => item !== undefined);

  for (const [field, code, message] of MUST_MATCH) {
    const [spent, limit] = [subject.values[field], budget.values[field]];
    if (spent === undefined || limit === undefined || spent === limit) continue;
    const hint = differOnlyByAlphabet(spent, limit)
      ? ' The two values look alike, but one contains Cyrillic letters and the other Latin ones.'
      : '';
    reasons.push({ code, role: null, field, message: message + hint, evidence: cite(subject.evidence[field], budget.evidence[field]) });
  }

  const { status, approvedAt } = budget.values;
  if (status !== undefined && status !== 'APPROVED') {
    reasons.push({
      code: 'LIMIT_NOT_APPROVED', role: 'budget', field: 'status', evidence: cite(budget.evidence.status),
      message: 'The budget record is not marked APPROVED, so there is no approved limit to compare with.',
    });
  }
  if (approvedAt && happened && orderOf(happened.at, moment(approvedAt)) !== 'NOT_BEFORE') {
    reasons.push({
      code: 'APPROVED_AFTER_REPORT', role: 'budget', field: 'approvedAt',
      evidence: cite(budget.evidence.approvedAt, happened.evidence),
      message: `By the stated times, the limit was not yet approved ${happened.when}.`,
    });
  }
  return reasons;
}
