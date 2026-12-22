// A signal, not a finding: approvals of one type have started to take longer than they used to.
// Nothing here is wrong with any single approval, and no rule is broken. That is why this module has no FINDING:
// its result must never be shown as a discrepancy. The app does not use it yet.
//
// Delays are compared as logarithms, because they grow by factors: 2 h -> 4 h is the same change as 1 d -> 2 d.
// The baseline is described by its median and its median deviation, which one forgotten approval cannot move.

export interface Approval {
  id: string;
  requestedMs: number;
  approvedMs: number;
}

export type Detector = 'median' | 'ewma' | 'cusum';

export interface DelayReport {
  status: 'SLOWER' | 'STEADY' | 'NOT_ENOUGH_HISTORY';
  baseline: { count: number; medianMs: number | null };
  control: { count: number; medianMs: number | null };
  /** For each detector, the approval at which it raised the alarm: 1 is the first one of the control period. */
  alarms: Record<Detector, { after: number; id: string } | null>;
}

/** Fewer approvals do not show what is usual, so no signal is given at all. */
export const MIN_BASELINE = 20;
export const MIN_CONTROL = 5;

/**
 * Alarm limits. Each was set by simulation so that on 40 steady approvals after a baseline of 30 the detector
 * raises a false alarm in about 5 of 100 cases; `scripts/compare-detectors.ts` repeats the measurement.
 */
export const LIMITS: Readonly<Record<Detector, number>> = { median: 1.75, ewma: 1.94, cusum: 14.7 };

/** At the same rate of false alarms it notices slowdowns that the other two miss: see docs/approval-delays.md. */
const DECIDING: Detector = 'cusum';

const MEDIAN_WINDOW = 7;
const EWMA_WEIGHT = 0.2;
/** CUSUM ignores drifts smaller than this many deviations. */
const CUSUM_SLACK = 0.5;
/** Delays that are all alike have no spread; differences under about 10 % are never a signal. */
const MIN_SPREAD = 0.1;

export function median(values: readonly number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = sorted.length >> 1;
  return sorted.length % 2 ? sorted[middle]! : (sorted[middle - 1]! + sorted[middle]!) / 2;
}

/** How far each detector stands from its alarm after every approval; the inputs are standardised delays. */
export const TRACKS: Readonly<Record<Detector, (scores: readonly number[]) => number[]>> = {
  median: (scores) => scores.map((_, i) => (i + 1 < MEDIAN_WINDOW ? -Infinity : median(scores.slice(i + 1 - MEDIAN_WINDOW, i + 1)))),
  ewma: (scores) => {
    let level = 0;
    return scores.map((score) => (level += EWMA_WEIGHT * (score - level)));
  },
  cusum: (scores) => {
    let sum = 0;
    return scores.map((score) => (sum = Math.max(0, sum + score - CUSUM_SLACK)));
  },
};

/** `baseline` and `control` are standardised with the baseline alone, so a slow control period cannot hide itself. */
export function standardise(baseline: readonly number[], control: readonly number[]): number[] {
  const logs = baseline.map(Math.log);
  const centre = median(logs);
  const spread = Math.max(MIN_SPREAD, 1.4826 * median(logs.map((value) => Math.abs(value - centre))));
  return control.map((value) => (Math.log(value) - centre) / spread);
}

/** Splits the completed approvals of one type at `splitMs` by the time of their completion. */
export function reviewDelays(approvals: readonly Approval[], splitMs: number): DelayReport {
  const usable = approvals
    .filter(({ requestedMs, approvedMs }) => Number.isFinite(requestedMs) && Number.isFinite(approvedMs) && approvedMs > requestedMs)
    .sort((a, b) => a.approvedMs - b.approvedMs);
  const delay = ({ requestedMs, approvedMs }: Approval) => approvedMs - requestedMs;
  const before = usable.filter((item) => item.approvedMs < splitMs);
  const after = usable.filter((item) => item.approvedMs >= splitMs);
  const describe = (items: Approval[]) => ({ count: items.length, medianMs: items.length ? median(items.map(delay)) : null });
  const report: DelayReport = {
    status: 'NOT_ENOUGH_HISTORY',
    baseline: describe(before),
    control: describe(after),
    alarms: { median: null, ewma: null, cusum: null },
  };
  if (before.length < MIN_BASELINE || after.length < MIN_CONTROL) return report;

  const scores = standardise(before.map(delay), after.map(delay));
  for (const detector of Object.keys(TRACKS) as Detector[]) {
    const at = TRACKS[detector](scores).findIndex((level) => level > LIMITS[detector]);
    if (at !== -1) report.alarms[detector] = { after: at + 1, id: after[at]!.id };
  }
  report.status = report.alarms[DECIDING] ? 'SLOWER' : 'STEADY';
  return report;
}
