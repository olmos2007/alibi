// What would the answer of C06 be if one fact were different? The question is answered on a copy of the facts of a
// finished check. The records stay as they are, and the answer is never reported as the result of an audit.

import { formatMinor, parseInstant, parseMoney } from './normalize';
import type { AsOf } from './types';

export interface Change {
  /** Another amount, written like an amount in a record. */
  amount?: string;
  /** Another moment of the payment, ISO 8601. */
  paidAt?: string;
  /** A version whose evidence is left out. */
  without?: number;
}

export type Answer =
  | { status: 'FINDING' | 'CLEAR'; version: number; limit: string; difference: string }
  | { status: 'INSUFFICIENT_DATA'; because: 'VERSION_LEFT_OUT' | 'NOTHING_PUBLISHED' | 'NO_LIMIT' | 'UNREADABLE_AMOUNT'; version: number | null };

export type Facts = Pick<AsOf, 'amount' | 'currency' | 'paidAt' | 'steps'>;

const time = (iso: string): number => {
  const parsed = parseInstant(iso);
  return parsed.ok ? parsed.value.utcMs : NaN;
};

export function answerIf(facts: Facts, change: Change = {}): Answer {
  const amount = parseMoney(change.amount ?? facts.amount, facts.currency);
  if (!amount.ok) return { status: 'INSUFFICIENT_DATA', because: 'UNREADABLE_AMOUNT', version: null };
  const paid = time(change.paidAt ?? facts.paidAt);
  const inForce = facts.steps.filter((step) => time(step.publishedAt) <= paid).at(-1);
  if (!inForce) return { status: 'INSUFFICIENT_DATA', because: 'NOTHING_PUBLISHED', version: null };
  // A version that is left out is not replaced by an older one: that one was no longer in force.
  if (inForce.version === change.without) return { status: 'INSUFFICIENT_DATA', because: 'VERSION_LEFT_OUT', version: inForce.version };
  const limit = inForce.limit === null ? null : parseMoney(inForce.limit, facts.currency);
  if (!limit?.ok) return { status: 'INSUFFICIENT_DATA', because: 'NO_LIMIT', version: inForce.version };
  const difference = amount.value.minor - limit.value.minor;
  return {
    status: difference > 0n ? 'FINDING' : 'CLEAR', version: inForce.version,
    limit: formatMinor(limit.value.minor, facts.currency), difference: formatMinor(difference, facts.currency),
  };
}
