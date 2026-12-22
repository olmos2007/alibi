// C07: several payments, each within the limit, exceed it together. The payments are the issue under review and the
// issues connected with it. A connection alone proves no payment: each one has to state its own id, amount and time.

import { state } from '../core/fieldSpecs';
import { formatMinor, groupThousands, percentOf } from '../core/normalize';
import { notYetHappened, unsuitableReference } from '../core/reasons';
import { readRecord, type RecordReading, type RecordSpec } from '../core/record';
import { moment } from '../core/timeOrder';
import type { Comparison, Reason, RuleInfo, RuleResult, SourceDocument } from '../core/types';
import { budgetConflicts, BUDGET_RECORD } from '../core/validate';
import { PAYMENT_RECORD, type PaymentRecord } from './asOf';
import { NOTHING_TO_RESOLVE, notEstablished } from './outcome';

export const C07: RuleInfo = { code: 'C07', version: '1.0.0', title: 'Connected payments against one limit' };

interface LinkedPayment extends PaymentRecord {
  paymentStatus: string;
}

const LINKED_PAYMENT: RecordSpec<LinkedPayment> = {
  ...PAYMENT_RECORD,
  fields: { ...PAYMENT_RECORD.fields, paymentStatus: { ...state('the status of the payment', 'PAID', 'payment_status'), optional: true } },
};

/** A payment with one of these statuses did not happen or was taken back. */
const NOT_PAID = new Set(['CANCELLED', 'CANCELED', 'REJECTED', 'REVERSED', 'VOID']);

type Reading = RecordReading<LinkedPayment> & { document: SourceDocument };

export function checkLinkedPayments(issue: SourceDocument, budgetDocument: SourceDocument): RuleResult {
  const unsuitable = unsuitableReference(issue, budgetDocument, 'budget', BUDGET_RECORD.title);
  if (unsuitable) return notEstablished(C07, [unsuitable]);

  const budget = readRecord(budgetDocument, BUDGET_RECORD);
  const own: Reading = { ...readRecord(issue, LINKED_PAYMENT), document: issue };
  const connected = (issue.linked ?? []).filter((document) => document.internalId !== budgetDocument.internalId)
    .map((document): Reading => ({ ...readRecord(document, LINKED_PAYMENT), document }));
  const { project, period, limitId, currency } = own.values;

  // An issue that names another limit, or that names no payment at all, is none of the payments looked for.
  const related = connected.filter(({ values }) => values.paymentId !== undefined &&
    !(['project', 'period', 'limitId'] as const).some((field) => values[field] !== undefined && values[field] !== own.values[field]));
  const reasons: Reason[] = [...own.reasons, ...budget.reasons, ...related.flatMap((reading) => reading.reasons)];

  const counted = new Map<string, Reading>();
  const [cancelled, repeated] = [[] as Reading[], [] as Reading[]];
  for (const reading of [own, ...related]) {
    const { paymentId, amount, paidAt, paymentStatus } = reading.values;
    if (!paymentId || !amount || !paidAt) continue;
    if (paymentStatus && NOT_PAID.has(paymentStatus)) {
      cancelled.push(reading);
      continue;
    }
    if (reading !== own && reading.values.currency !== currency) {
      reasons.push({ code: 'CURRENCY_MISMATCH', role: 'payment', field: 'currency', evidence: [own.evidence.currency!, reading.evidence.currency!],
        message: 'The payments are in different currencies. No exchange rate is applied.' });
      continue;
    }
    const same = counted.get(paymentId);
    if (!same) counted.set(paymentId, reading);
    else if (same.values.amount!.minor === amount.minor) repeated.push(reading);
    else {
      reasons.push({ code: 'AMBIGUOUS_FIELD', role: 'payment', field: 'amount', evidence: [same.evidence.amount!, reading.evidence.amount!],
        message: 'Two issues state different amounts for the same payment id.' });
    }
    const planned = notYetHappened(reading.document, moment(paidAt, reading.values.paidAtAccuracy), reading.evidence.paidAt!, 'The payment time');
    if (planned) reasons.push(planned);
  }
  const payments = [...counted.values()];
  const last = [...payments].sort((a, b) => a.values.paidAt!.utcMs - b.values.paidAt!.utcMs).at(-1);
  reasons.push(...budgetConflicts(own, budget, last ? { at: moment(last.values.paidAt!), evidence: last.evidence.paidAt!, when: 'when the last payment was made' } : null));
  if (reasons.length > 0) return notEstablished(C07, reasons);
  if (payments.length === 0) {
    return notEstablished(C07, [{ code: 'MISSING_FIELD', role: 'payment', field: 'paymentStatus', evidence: cancelled.map((item) => item.evidence.paymentStatus!),
      message: 'Every payment found was cancelled or reversed, so there is no spending to compare.' }]);
  }

  const total = payments.reduce((sum, reading) => sum + reading.values.amount!.minor, 0n);
  const limit = budget.values.approvedLimit!.minor;
  const difference = total - limit;
  const over = difference > 0n;
  const comparison: Comparison = {
    project: project!, period: period!, limitId: limitId!, currency: currency!,
    spent: formatMinor(total, currency!), limit: formatMinor(limit, currency!), difference: formatMinor(difference, currency!),
    percent: over && limit > 0n ? percentOf(difference, limit) : null,
  };
  const amount = `${groupThousands(formatMinor(over ? difference : -difference, currency!))} ${currency}`;
  const several = payments.length > 1;
  const subject = several ? `The ${payments.length} connected payments are` : 'The only payment found is';
  const single = own.values.amount!.minor <= limit && over && several;
  return {
    status: over ? 'FINDING' : 'CLEAR',
    rule: C07,
    headline: over
      ? `${several ? `The ${payments.length} connected payments are together` : 'The only payment found is'} ${amount}${comparison.percent ? ` (${comparison.percent}%)` : ''} over the approved limit.`
      : difference === 0n ? `${subject} equal to the approved limit.` : `${subject} within the approved limit, with ${amount} left.`,
    nextStep: over
      ? single ? 'This payment alone fits the limit. Check who released the payments together.' : 'Check whether an additional approval covers the difference.'
      : `${NOTHING_TO_RESOLVE} Payments that are not connected with this issue are not included.`,
    comparison,
    evidence: [...payments.map((reading) => reading.evidence.amount!), budget.evidence.approvedLimit!],
    reasons: [],
    details: [
      `Added up: ${payments.map((reading) => reading.evidence.amount!.normalized).join(' + ')} = ${comparison.spent} ${currency}. Minus the limit ${comparison.limit}: ${comparison.difference} ${currency}, calculated in whole minor units.`,
      `The links and subtasks of this issue lead to ${count(connected.length, 'other issue')}. ${count(related.length, 'of them states', 'of them state')} a payment from the same limit.`,
      ...(repeated.length > 0 ? [`${count(repeated.length, 'issue repeats', 'issues repeat')} a payment that is already counted. It is added once.`] : []),
      ...(cancelled.length > 0 ? [`${count(cancelled.length, 'cancelled or reversed payment is', 'cancelled or reversed payments are')} not counted.`] : []),
    ],
  };
}

const count = (n: number, one: string, many = `${one}s`): string => `${n} ${n === 1 ? one : many}`;
