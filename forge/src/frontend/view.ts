// What the panel says about checks and reports, kept apart from how it is drawn so that it can be tested.

import { groupThousands } from '../core/normalize';
import type { AuditReport } from '../core/runAudit';
import type { Answer } from '../core/whatIf';
import type { AsOf, AuditStatus, CheckCode, Evidence } from '../core/types';

export interface StatusView {
  label: string;
  lozenge: 'removed' | 'success' | 'moved' | 'default';
  message: 'error' | 'success' | 'warning';
}

/** Colour is never the only signal: every status also has its own words. Only CLEAR may look like a pass. */
export const STATUS_VIEW: Readonly<Record<AuditStatus, StatusView>> = {
  FINDING: { label: 'Discrepancy found', lozenge: 'removed', message: 'error' },
  CLEAR: { label: 'No discrepancy', lozenge: 'success', message: 'success' },
  INSUFFICIENT_DATA: { label: 'Not enough data', lozenge: 'moved', message: 'warning' },
  UNAVAILABLE: { label: 'Check not completed', lozenge: 'default', message: 'warning' },
};

export interface CheckView {
  /** How the check is called in the list. */
  option: string;
  intro(issueKey: string): string;
  /** What the reference record is called. */
  reference: string;
  /** Shown when the check also works without a reference record. */
  optional?: string;
  /** The check needs the earlier versions of the record, which only a Confluence page keeps. */
  pageOnly?: true;
}

export const CHECK_VIEW: Readonly<Record<CheckCode, CheckView>> = {
  C01: {
    option: 'Spending over the approved limit',
    intro: (key) => `Compares the total spent stated in ${key} with the approved limit, and shows where both numbers come from.`,
    reference: 'Budget record',
  },
  C02: {
    option: 'Payment before approval',
    intro: (key) => `Compares the payment time stated in ${key} with the approval in its history, as the approval policy requires.`,
    reference: 'Approval policy',
  },
  C03: {
    option: 'Completion before start',
    intro: (key) => `Compares the start and the completion of the operation described in ${key}.`,
    reference: 'Completion record',
    optional: 'Leave this empty if the issue itself states the completion.',
  },
  C04: {
    option: 'Closed with a failed test',
    intro: (key) => `Compares the closing of ${key} with the last attempt of its required test on the same build.`,
    reference: 'Test report',
  },
  C05: {
    option: 'Missing required document',
    intro: (key) => `Compares the files attached to ${key} with the documents that the policy requires.`,
    reference: 'Document policy',
  },
  C06: {
    option: 'Payment over the limit in force at that time',
    intro: (key) => `Compares the payment stated in ${key} with the version of the budget page that was current when the payment was made, not with today's version.`,
    reference: 'Budget page',
    pageOnly: true,
  },
  C07: {
    option: 'Connected payments over one limit',
    intro: (key) => `Adds the payment in ${key} to the payments in the issues connected with it, and compares the sum with the approved limit.`,
    reference: 'Budget record',
  },
};

const FIELD_LABELS: Readonly<Record<string, string>> = {
  spentTotal: 'Total spent',
  approvedLimit: 'Approved limit',
  paymentId: 'Payment id',
  paymentStatus: 'Payment status',
  amount: 'Payment',
  limitInForce: 'Limit in force at the payment',
  limitToday: 'Limit in the current version',
  project: 'Project',
  period: 'Period',
  limitId: 'Limit id',
  currency: 'Currency',
  status: 'Approval status',
  asOf: 'Total as of',
  operationId: 'Operation id',
  operationType: 'Operation type',
  policyStatus: 'Policy status',
  effectiveFrom: 'Policy applies from',
  paidAt: 'Payment time',
  approvedAt: 'Approval time',
  requiredStatus: 'Status that means approval',
  approverIds: 'Approvers',
  startedAt: 'Start time',
  completedAt: 'Completion time',
  closedAt: 'Issue closed',
  buildId: 'Build id',
  requiredTest: 'Required test',
  result: 'Test result',
  requiredDocuments: 'Required documents',
  documentsLocation: 'Location of the documents',
  missingDocument: 'Missing document',
  attachedDocument: 'Attached document',
  attachments: 'Attached files',
  layout: 'Record layout',
};

export const fieldLabel = (field: string): string => FIELD_LABELS[field] ?? field;

const AMOUNTS = new Set(['spentTotal', 'approvedLimit', 'amount', 'limitInForce', 'limitToday']);
const TIMES = new Set(['asOf', 'effectiveFrom', 'paidAt', 'approvedAt', 'startedAt', 'completedAt', 'closedAt']);

export function evidenceValue(evidence: Evidence, report: AuditReport): string {
  const { field, normalized } = evidence;
  if (normalized === null) return 'Not readable';
  if (AMOUNTS.has(field)) return [groupThousands(normalized), report.comparison?.currency].filter(Boolean).join(' ');
  if (TIMES.has(field)) return formatMoment(normalized, true);
  return normalized;
}

/** `FIN-101, updated 18 Dec 2026, 07:00 UTC` or `Page 4128771, version 3, updated ...`. */
export function sourceLine(evidence: Evidence): string {
  const parts = [evidence.product === 'confluence' ? `Page ${evidence.sourceId}` : evidence.sourceId];
  if (evidence.version.number !== null) parts.push(`version ${evidence.version.number}`);
  const updated = formatMoment(evidence.version.updatedAt);
  if (updated) parts.push(`updated ${updated}`);
  return parts.join(', ');
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function formatMoment(iso: string | null, withSeconds = false): string {
  const time = iso ? new Date(iso.replace(/([+-]\d{2})(\d{2})$/, '$1:$2')) : null;
  if (!time || Number.isNaN(time.getTime())) return '';
  const two = (value: number) => String(value).padStart(2, '0');
  const clock = [time.getUTCHours(), time.getUTCMinutes(), ...(withSeconds ? [time.getUTCSeconds()] : [])].map(two).join(':');
  return `${time.getUTCDate()} ${MONTHS[time.getUTCMonth()]} ${time.getUTCFullYear()}, ${clock} UTC`;
}

export interface VerdictView {
  title: string;
  limit: string;
  verdict: string;
  lozenge: 'removed' | 'success';
}

const verdictOf = (difference: string): Pick<VerdictView, 'verdict' | 'lozenge'> => {
  const amount = groupThousands(difference.replace('-', ''));
  if (!/[1-9]/.test(difference)) return { verdict: 'Equal to the limit', lozenge: 'success' };
  return difference.startsWith('-') ? { verdict: `${amount} left`, lozenge: 'success' } : { verdict: `Over by ${amount}`, lozenge: 'removed' };
};

/** The same payment against the version that was in force and against the current one, side by side. */
export function thenAndNow(asOf: AsOf, comparison: { limit: string; difference: string }): VerdictView[] {
  const view = (title: string, limit: string, difference: string) => ({ title, limit: `${groupThousands(limit)} ${asOf.currency}`, ...verdictOf(difference) });
  return [
    view(`When it was paid: version ${asOf.inForce}`, comparison.limit, comparison.difference),
    ...(asOf.today ? [view(`Today: version ${asOf.today.version}`, asOf.today.limit, asOf.today.difference)] : []),
  ];
}

export interface TimelineRow {
  at: string;
  what: string;
  amount: string;
  kind: 'inForce' | 'payment' | 'other';
}

/** What happened to the budget around the payment, in order. */
export function timeline(asOf: AsOf): TimelineRow[] {
  const amount = (value: string | null) => (value === null ? 'No readable limit' : `${groupThousands(value)} ${asOf.currency}`);
  const time = (iso: string) => new Date(iso).getTime();
  return [
    ...asOf.steps.map((step) => ({
      ms: time(step.publishedAt), order: 0, at: formatMoment(step.publishedAt, true), what: `Version ${step.version} published`,
      amount: amount(step.limit), kind: step.version === asOf.inForce ? 'inForce' as const : 'other' as const,
    })),
    { ms: time(asOf.paidAt), order: 1, at: formatMoment(asOf.paidAt, true), what: 'Payment', amount: amount(asOf.amount), kind: 'payment' as const },
  ].sort((a, b) => a.ms - b.ms || a.order - b.order).map(({ ms: _ms, order: _order, ...row }) => row);
}

export interface SimulationView {
  title: string;
  lozenge: 'removed' | 'success' | 'moved';
  verdict: string;
}

/** Every sentence says "would": a simulation must not read like a result. */
export function simulationView(answer: Answer, currency: string): SimulationView {
  if (answer.status === 'INSUFFICIENT_DATA') {
    const reason = {
      VERSION_LEFT_OUT: `Without version ${answer.version}, the limit in force would not be known. There would be no result.`,
      NOTHING_PUBLISHED: 'No version had been published at that moment. There would be no result.',
      NO_LIMIT: `Version ${answer.version} states no limit that can be read. There would be no result.`,
      UNREADABLE_AMOUNT: 'Enter an amount such as 125000.00.',
    }[answer.because];
    return { title: reason, lozenge: 'moved', verdict: 'Not enough data' };
  }
  const amount = `${groupThousands(answer.difference.replace('-', ''))} ${currency}`;
  const limit = `${groupThousands(answer.limit)} ${currency}`;
  const by = `by version ${answer.version}, limit ${limit}`;
  if (answer.status === 'FINDING') return { title: `The payment would be ${amount} over the limit, decided ${by}.`, lozenge: 'removed', verdict: 'Discrepancy' };
  return /[1-9]/.test(answer.difference)
    ? { title: `The payment would be within the limit, with ${amount} left, decided ${by}.`, lozenge: 'success', verdict: 'No discrepancy' }
    : { title: `The payment would equal the limit, decided ${by}.`, lozenge: 'success', verdict: 'No discrepancy' };
}

/** Moments at which the payment can be imagined: its real one, and right around every publication. */
export function paymentMoments(asOf: AsOf): { value: string; label: string }[] {
  const at = (iso: string, ms: number) => new Date(new Date(iso).getTime() + ms).toISOString();
  return [
    { value: asOf.paidAt, label: 'When it was really made' },
    ...asOf.steps.map((step) => ({ value: at(step.publishedAt, 0), label: `Right after version ${step.version} was published` })),
    ...(asOf.steps[0] ? [{ value: at(asOf.steps[0].publishedAt, -1_000), label: 'Before any version was published' }] : []),
  ];
}
