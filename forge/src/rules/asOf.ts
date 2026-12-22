// C06: a payment exceeded the limit that was in force when it was made, whatever the budget says today.
// A budget page changes over time. A published version applies from the moment it is published, never backwards, so
// the version that was current at the payment decides. The current version is compared too, to show what a check
// against today's budget would have missed.

import { accuracy, identifier, instant } from '../core/fieldSpecs';
import { formatMinor, groupThousands, parseInstant, percentOf, type Instant, type Money } from '../core/normalize';
import { notYetHappened, orderUncertain, unsuitableReference } from '../core/reasons';
import { readRecord, type RecordReading, type RecordSpec } from '../core/record';
import { moment, orderOf } from '../core/timeOrder';
import type { Facts } from '../core/whatIf';
import type { AsOf, Comparison, Evidence, Reason, ReasonCode, RuleInfo, RuleResult, SourceDocument } from '../core/types';
import { budgetConflicts, BUDGET_RECORD, keyFields, moneyField, type BudgetKey, type BudgetRecord } from '../core/validate';
import { NOTHING_TO_RESOLVE, notEstablished } from './outcome';

export const C06: RuleInfo = { code: 'C06', version: '1.0.0', title: 'Payment and the limit in force at that time' };

export interface PaymentRecord extends BudgetKey {
  paymentId: string;
  amount: Money;
  paidAt: Instant;
  paidAtAccuracy: number;
}

export const PAYMENT_RECORD: RecordSpec<PaymentRecord> = {
  role: 'payment',
  title: 'payment record',
  fields: {
    ...keyFields<PaymentRecord>(),
    paymentId: identifier('the payment id', 'PAY-42', 'payment_id'),
    amount: { ...moneyField, names: ['amount', 'payment_amount'], label: 'the amount of the payment' },
    paidAt: instant('the time of the payment', 'paid_at'),
    paidAtAccuracy: accuracy('the accuracy of the payment time', 'paid_at_accuracy'),
  },
};

const refuse = (code: ReasonCode, message: string, evidence: Evidence[]): Reason =>
  ({ code, role: 'budget', field: null, message, evidence });

export function checkLimitAtPayment(payment: SourceDocument, page: SourceDocument): RuleResult {
  const unsuitable = unsuitableReference(payment, page, 'budget', BUDGET_RECORD.title);
  if (unsuitable) return notEstablished(C06, [unsuitable]);

  const record = readRecord(payment, PAYMENT_RECORD);
  const { paidAt, paidAtAccuracy, amount } = record.values;
  const paid = paidAt ? { at: moment(paidAt, paidAtAccuracy), evidence: record.evidence.paidAt! } : null;
  const planned = paid && notYetHappened(payment, paid.at, paid.evidence, 'The payment time');
  const versions = [...(page.versions ?? [])].sort((a, b) => a.version.number! - b.version.number!);
  const reasons: Reason[] = [
    ...record.reasons, ...(planned ? [planned] : []),
    ...(versions.length > 0 ? [] : [refuse('HISTORY_NOT_CONFIRMED', 'The earlier versions of the budget are not available. Choose a Confluence page: a Jira issue does not keep them.', [])]),
  ];
  if (reasons.length > 0 || !paid || !amount) return notEstablished(C06, reasons);

  // The last version published before the payment, and any whose order with the payment cannot be told.
  const relation = (version: SourceDocument) => orderOf(paid.at, moment(publishedAt(version)));
  const candidates = [versions.filter((version) => relation(version) === 'NOT_BEFORE').at(-1), ...versions.filter((version) => relation(version) === 'UNCERTAIN')]
    .filter((version) => version !== undefined);
  const inForce = candidates[0];
  if (!inForce) return notEstablished(C06, [refuse('BUDGET_NOT_PUBLISHED', 'No version of the budget had been published when the payment was made.', [paid.evidence])]);
  const readings = candidates.map((version) => readRecord(version, BUDGET_RECORD));
  const budget = readings[0]!;
  if (new Set(readings.map(meaning)).size > 1) {
    return notEstablished(C06, [orderUncertain('The payment and the publication of another version of the budget', [
      paid.evidence, ...readings.flatMap((reading) => reading.evidence.approvedLimit ?? []),
    ])]);
  }
  const current = versions.at(-1)!;
  const next = inForce.version.number! + 1;
  if (current.version.number !== page.version.number || (inForce !== current && !versions.some((version) => version.version.number === next))) {
    return notEstablished(C06, [refuse('VERSION_MISSING', `Version ${next} of the budget page is missing from its history, so the limit in force cannot be established.`, [])]);
  }
  const conflicts = [...budget.reasons, ...budgetConflicts(record, budget, { ...paid, when: 'when the payment was made' })];
  if (conflicts.length > 0) return notEstablished(C06, conflicts);

  const { currency } = amount;
  const then = compare(record.values as PaymentRecord, budget.values as BudgetRecord);
  const latest = inForce === current ? null : readRecord(current, BUDGET_RECORD);
  const comparable = latest !== null && latest.reasons.length === 0 &&
    budgetConflicts(record, latest, null).every((reason) => reason.code === 'LIMIT_NOT_APPROVED') && latest.values.status === 'APPROVED';
  const now = comparable ? compare(record.values as PaymentRecord, latest.values as BudgetRecord) : null;
  const over = then.percent !== null || isOver(then);
  const overNow = now !== null && isOver(now);

  const facts: Facts = {
    paidAt: paid.at.instant.utc,
    amount: then.spent,
    currency,
    steps: versions.map((version) => {
      const limit = readRecord(version, BUDGET_RECORD).values.approvedLimit;
      return { version: version.version.number!, publishedAt: publishedAt(version).utc, limit: limit ? formatMinor(limit.minor, limit.currency) : null };
    }),
  };
  const asOf: AsOf = {
    ...facts,
    inForce: inForce.version.number!,
    today: now && { version: current.version.number!, limit: now.limit, difference: now.difference },
    // The version that decided is known here; its place is not worked out again from the times.
    dependsOn: facts.steps.map(({ version }) => ({
      version, resultWithout: version === inForce.version.number ? 'INSUFFICIENT_DATA' : over ? 'FINDING' : 'CLEAR',
    })),
  };
  const difference = groupThousands(then.difference.replace('-', ''));
  return {
    status: over ? 'FINDING' : 'CLEAR',
    rule: C06,
    headline: over
      ? `The payment was ${difference} ${currency}${then.percent ? ` (${then.percent}%)` : ''} over the limit in force when it was made.`
      : amount.minor === budget.values.approvedLimit!.minor
        ? 'The payment equals the limit in force when it was made.'
        : `The payment was within the limit in force when it was made, with ${difference} ${currency} left.`,
    nextStep: nextStep(over, now === null ? null : overNow),
    comparison: then,
    evidence: [
      record.evidence.amount!, paid.evidence,
      { ...budget.evidence.approvedLimit!, field: 'limitInForce' },
      ...(now ? [{ ...latest!.evidence.approvedLimit!, field: 'limitToday' }] : []),
    ],
    reasons: [],
    asOf,
    details: [
      `Version ${inForce.version.number} of the budget was the current one when the payment was made. A version applies from the moment it is published and does not change earlier payments.`,
      `Payment minus that limit: ${then.spent} \u2212 ${then.limit} = ${then.difference} ${currency}, calculated in whole minor units.`,
      ...(now ? [`The same payment against the current version ${current.version.number}: ${now.spent} \u2212 ${now.limit} = ${now.difference} ${currency}.`]
        : inForce === current ? ['That version is still the current one.'] : ['The current version does not state an approved limit that can be compared.']),
      `The history of the page was read to its end: ${versions.length} version${versions.length === 1 ? '' : 's'}.`,
    ],
  };
}

const isOver = (comparison: Comparison): boolean => !comparison.difference.startsWith('-') && /[1-9]/.test(comparison.difference);

function nextStep(over: boolean, overToday: boolean | null): string {
  if (over && overToday === false) return 'The limit was raised only after the payment. Check who approved the payment before that.';
  if (over) return 'Check whether an additional approval covers the difference.';
  return overToday ? 'The limit was lowered only after the payment. That does not make the payment wrong.' : NOTHING_TO_RESOLVE;
}

function compare(payment: PaymentRecord, budget: BudgetRecord): Comparison {
  const { currency } = payment.amount;
  const [spent, limit] = [payment.amount.minor, budget.approvedLimit.minor];
  const difference = spent - limit;
  return {
    project: payment.project, period: payment.period, limitId: payment.limitId, currency,
    spent: formatMinor(spent, currency),
    limit: formatMinor(limit, currency),
    difference: formatMinor(difference, currency),
    percent: difference > 0n && limit > 0n ? percentOf(difference, limit) : null,
  };
}

/** Two versions mean the same when every field reads the same or fails the same way. */
const meaning = (reading: RecordReading<BudgetRecord>): string => JSON.stringify([
  Object.entries(reading.evidence).map(([field, item]) => [field, item?.normalized]), reading.reasons.map((reason) => reason.code),
]);

/** The adapter lets no version through whose time it could not read. */
function publishedAt(version: SourceDocument): Instant {
  const parsed = parseInstant(version.version.updatedAt ?? '');
  if (!parsed.ok) throw new Error('unreadable time in the page history');
  return parsed.value;
}
