// C02: a payment was made before the approval that its policy requires.
// An approval is a change to the required status in the issue's own history, made by a person the policy names.
// A comment or a field that says "approved" is not one.

import { evidenceOf } from '../core/evidence';
import { accountIds, accuracy, identifier, instant, name } from '../core/fieldSpecs';
import { formatDuration, nameForm, parseInstant, type Instant } from '../core/normalize';
import { operationType, policyObstacles, policyTerms, type PolicyTerms } from '../core/policy';
import { notYetHappened, orderUncertain, unsuitableReference } from '../core/reasons';
import { readRecord, type RecordSpec } from '../core/record';
import { moment, orderOf, type Moment } from '../core/timeOrder';
import type { Evidence, Reason, RuleInfo, RuleResult, SourceDocument, StatusChange } from '../core/types';
import { NOTHING_TO_RESOLVE, notEstablished } from './outcome';

export const C02: RuleInfo = { code: 'C02', version: '1.0.0', title: 'Payment and its required approval' };

interface PaymentRecord {
  operationId: string;
  operationType: string;
  paidAt: Instant;
  paidAtAccuracy: number;
}

interface ApprovalPolicy extends PolicyTerms {
  requiredStatus: string;
  approverIds: string[];
  approvalTimeAccuracy: number;
}

const PAYMENT_RECORD: RecordSpec<PaymentRecord> = {
  role: 'payment',
  title: 'payment record',
  fields: {
    operationId: identifier('the operation id', 'OP-42', 'operation_id'),
    operationType,
    paidAt: instant('the time of the payment', 'paid_at'),
    paidAtAccuracy: accuracy('the accuracy of the payment time', 'paid_at_accuracy'),
  },
};

const APPROVAL_POLICY: RecordSpec<ApprovalPolicy> = {
  role: 'approvalPolicy',
  title: 'approval policy',
  fields: {
    ...policyTerms<ApprovalPolicy>(),
    requiredStatus: name('the status that means approval', 'Approved', 'required_status'),
    approverIds: accountIds('the approvers', 'approvers', 'approver', 'approver_ids'),
    approvalTimeAccuracy: accuracy('the accuracy of approval times', 'approval_time_accuracy'),
  },
};

export function checkApproval(payment: SourceDocument, policyDocument: SourceDocument): RuleResult {
  const unsuitable = unsuitableReference(payment, policyDocument, 'approvalPolicy', APPROVAL_POLICY.title);
  if (unsuitable) return notEstablished(C02, [unsuitable]);

  const operation = readRecord(payment, PAYMENT_RECORD);
  const policy = readRecord(policyDocument, APPROVAL_POLICY);
  const { paidAt, paidAtAccuracy } = operation.values;
  const paid = paidAt ? { at: moment(paidAt, paidAtAccuracy), evidence: operation.evidence.paidAt! } : null;
  const planned = paid && notYetHappened(payment, paid.at, paid.evidence, 'The payment time');
  const changes = payment.facts?.statusChanges;
  const reasons: Reason[] = [
    ...operation.reasons, ...policy.reasons, ...policyObstacles('approvalPolicy', policy, operation, paid),
    ...(planned ? [planned] : []),
    ...(changes ? [] : [{
      code: 'HISTORY_NOT_CONFIRMED', role: 'payment', field: null, evidence: [],
      message: 'The complete status history of the issue is not available.',
    } satisfies Reason]),
  ];
  if (reasons.length > 0 || !paid || !changes) return notEstablished(C02, reasons);

  const { requiredStatus, approverIds, approvalTimeAccuracy = 0 } = policy.values as ApprovalPolicy;
  const cite = (change: StatusChange): Evidence => evidenceOf('payment', payment, {
    field: 'approvedAt', raw: '', fragment: `${change.from} \u2192 ${change.to}`, location: `history, change ${change.id}`,
  }, utcOf(change));

  const reached = changes.filter((change) => nameForm(change.to) === nameForm(requiredStatus));
  const steps = approvalSteps(changes, requiredStatus, new Set(approverIds), approvalTimeAccuracy);
  const first = steps[0];
  if (!first) {
    return notEstablished(C02, [reached.length === 0
      ? {
          code: 'APPROVAL_NOT_FOUND', role: 'payment', field: 'approvedAt', evidence: [paid.evidence, policy.evidence.requiredStatus!],
          message: 'A payment is recorded, but the complete history of the issue shows no change to the status that the policy requires.',
        }
      : {
          code: 'APPROVER_NOT_AUTHORIZED', role: 'payment', field: 'approvedAt', evidence: reached.map(cite),
          message: 'The issue reached the required status, but not through a person whom the policy names as an approver.',
        }]);
  }

  const details = [
    `The policy requires the status set by one of ${approverIds.length} named approver${approverIds.length === 1 ? '' : 's'}.`,
    `The issue history was read to its end: ${changes.length} status change${changes.length === 1 ? '' : 's'}.`,
    ...(reached.length > steps.filter((step) => step.approved).length
      ? ['The status was also set by someone the policy does not name. That does not count as an approval.'] : []),
    accuracyNote(paid.at, first.at),
  ];

  const order = orderOf(paid.at, first.at);
  if (order === 'UNCERTAIN') return notEstablished(C02, [orderUncertain('The payment and the approval', [paid.evidence, cite(first.change)])]);
  if (order === 'BEFORE') {
    return {
      status: 'FINDING',
      rule: C02,
      headline: `The payment was made ${formatDuration(first.at.instant.utcMs - paid.at.instant.utcMs)} before the required approval.`,
      nextStep: 'Ask the approver whether an earlier approval exists outside this issue.',
      comparison: null,
      evidence: [paid.evidence, cite(first.change)],
      reasons: [],
      details,
    };
  }

  // The payment followed the first approval. What counts now is whether an approval was in force at that moment.
  let inForce = first;
  for (const step of steps.slice(1)) {
    const position = orderOf(paid.at, step.at);
    if (position === 'BEFORE') break;
    if (position === 'UNCERTAIN') {
      return notEstablished(C02, [orderUncertain('The payment and a later change of the approval', [paid.evidence, cite(step.change)])]);
    }
    inForce = step;
  }
  if (!inForce.approved) {
    return notEstablished(C02, [{
      code: 'APPROVAL_WITHDRAWN', role: 'payment', field: 'approvedAt', evidence: [cite(first.change), cite(inForce.change), paid.evidence],
      message: 'After the approval the issue went back to an earlier status, and the payment was made after that.',
    }]);
  }
  return {
    status: 'CLEAR',
    rule: C02,
    headline: 'The payment was made after the required approval.',
    nextStep: NOTHING_TO_RESOLVE,
    comparison: null,
    evidence: [paid.evidence, cite(inForce.change)],
    reasons: [],
    details,
  };
}

interface Step {
  approved: boolean;
  change: StatusChange;
  at: Moment;
}

/** Approvals by named approvers, and the returns to a status the issue had before it was first approved. */
function approvalSteps(changes: readonly StatusChange[], required: string, approvers: ReadonlySet<string>, accuracyMs: number): Step[] {
  const target = nameForm(required);
  const earlier = new Set<string>();
  const steps: Step[] = [];
  for (const change of changes) {
    const at = moment(instantOf(change), accuracyMs);
    const [from, to] = [nameForm(change.from), nameForm(change.to)];
    if (steps.length === 0 && from !== target) earlier.add(from);
    if (to === target) {
      if (change.authorId !== null && approvers.has(change.authorId)) steps.push({ approved: true, change, at });
    } else if (steps.length === 0) {
      earlier.add(to);
    } else if (steps.at(-1)!.approved && earlier.has(to)) {
      steps.push({ approved: false, change, at });
    }
  }
  return steps;
}

/** The adapter lets no change through whose time it could not read. */
function instantOf(change: StatusChange): Instant {
  const parsed = parseInstant(change.at);
  if (!parsed.ok) throw new Error('unreadable time in the issue history');
  return parsed.value;
}

const utcOf = (change: StatusChange): string => instantOf(change).utc;

export function accuracyNote(...moments: Moment[]): string {
  const stated = moments.filter((item) => item.accuracyMs > 0).map((item) => `\u00b1 ${formatDuration(item.accuracyMs)}`);
  return stated.length > 0
    ? `The times are compared with the accuracy stated in the records: ${[...new Set(stated)].join(', ')}.`
    : 'The times are compared as finely as they are written. The records state no accuracy.';
}
