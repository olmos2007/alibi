// What the panel says about checks and reports, kept apart from how it is drawn so that it can be tested.

import { groupThousands } from '../core/normalize';
import type { AuditReport } from '../core/runAudit';
import type { AuditStatus, CheckCode, Evidence } from '../core/types';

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
};

const FIELD_LABELS: Readonly<Record<string, string>> = {
  spentTotal: 'Total spent',
  approvedLimit: 'Approved limit',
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

const AMOUNTS = new Set(['spentTotal', 'approvedLimit']);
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
