// What every policy record has in common: it is approved, covers one type of operation and applies from a stated
// moment. A policy that does not cover the operation proves nothing about it.

import { identifier, instant, state } from './fieldSpecs';
import type { Instant } from './normalize';
import type { FieldSpec, RecordReading } from './record';
import { moment, orderOf, type Moment } from './timeOrder';
import type { Evidence, Reason, SourceRole } from './types';

export interface PolicyTerms {
  operationType: string;
  policyStatus: string;
  effectiveFrom: Instant;
}

export const operationType = identifier('the type of operation', 'supplier-payment', 'operation_type');

export function policyTerms<V extends PolicyTerms>() {
  return {
    operationType,
    policyStatus: state('the policy status', 'APPROVED', 'policy_status'),
    effectiveFrom: instant('the moment the policy applies from', 'effective_from'),
  } as unknown as { [K in keyof PolicyTerms]: FieldSpec<V, K> };
}

const cite = (...items: (Evidence | undefined)[]): Evidence[] => items.filter((item) => item !== undefined);

/** Why the policy does not govern this operation. Fields that could not be read are reported by the reader. */
export function policyObstacles(
  role: SourceRole,
  policy: RecordReading<PolicyTerms>,
  operation: RecordReading<{ operationType: string }>,
  happened: { at: Moment; evidence: Evidence } | null,
): Reason[] {
  const reasons: Reason[] = [];
  const [wanted, covered] = [operation.values.operationType, policy.values.operationType];
  if (wanted !== undefined && covered !== undefined && wanted !== covered) {
    reasons.push({
      code: 'OPERATION_TYPE_MISMATCH', role, field: 'operationType',
      message: 'The policy covers another type of operation.',
      evidence: cite(operation.evidence.operationType, policy.evidence.operationType),
    });
  }
  const { policyStatus, effectiveFrom } = policy.values;
  if (policyStatus !== undefined && policyStatus !== 'APPROVED') {
    reasons.push({
      code: 'POLICY_NOT_APPROVED', role, field: 'policyStatus',
      message: 'The policy is not marked APPROVED, so it does not require anything yet.',
      evidence: cite(policy.evidence.policyStatus),
    });
  }
  if (effectiveFrom && happened && orderOf(happened.at, moment(effectiveFrom)) !== 'NOT_BEFORE') {
    reasons.push({
      code: 'POLICY_NOT_IN_FORCE', role, field: 'effectiveFrom',
      message: 'The policy was not yet in force when the operation took place.',
      evidence: cite(policy.evidence.effectiveFrom, happened.evidence),
    });
  }
  return reasons;
}
