// Which of two moments came first, as far as the records can tell.
// A time is known only as finely as it was written: 09:00 means some moment within that minute. A record may also
// state how accurate its clock is. Two moments are ordered only when the intervals they may lie in do not overlap.

import type { Instant } from './normalize';

export interface Moment {
  instant: Instant;
  /** Stated accuracy, plus or minus; 0 when the record states none. */
  accuracyMs: number;
}

export type Order = 'BEFORE' | 'NOT_BEFORE' | 'UNCERTAIN';

export const moment = (instant: Instant, accuracyMs = 0): Moment => ({ instant, accuracyMs });

const earliest = ({ instant, accuracyMs }: Moment): number => instant.utcMs - accuracyMs;
const latest = ({ instant, accuracyMs }: Moment): number => instant.utcMs + instant.precisionMs - 1 + accuracyMs;

/** Whether `a` happened before `b`. */
export function orderOf(a: Moment, b: Moment): Order {
  if (latest(a) < earliest(b)) return 'BEFORE';
  if (earliest(a) >= latest(b) || isSameMoment(a, b)) return 'NOT_BEFORE';
  return 'UNCERTAIN';
}

/** Equal times written equally finely, with no stated error, are one and the same moment. */
export const isSameMoment = (a: Moment, b: Moment): boolean =>
  a.accuracyMs === 0 && b.accuracyMs === 0 &&
  a.instant.utcMs === b.instant.utcMs && a.instant.precisionMs === b.instant.precisionMs;
