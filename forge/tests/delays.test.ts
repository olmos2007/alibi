// Step 24: approvals that take longer and longer are a signal, never a finding.
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import { LIMITS, median, MIN_BASELINE, MIN_CONTROL, reviewDelays, TRACKS, type Approval } from '../src/signals/delays';

const HOUR = 3_600_000;
const START = Date.UTC(2026, 0, 1);
const SPLIT = START + 1_000 * HOUR;
/** An ordinary spread around 4 hours, always in the same order. */
const USUAL = [4, 2.5, 6, 3.5, 5, 3, 7, 4.5, 2, 5.5];

/** One approval completed per hour, before or after the split, with the given delays in hours. */
const approvals = (from: number, hours: number[]): Approval[] => hours.map((delay, i) => {
  const approvedMs = from + (i + 1) * HOUR;
  return { id: `A-${from === START ? 'old' : 'new'}-${i + 1}`, approvedMs, requestedMs: approvedMs - delay * HOUR };
});
const usual = (count: number, factor = 1) => Array.from({ length: count }, (_, i) => USUAL[i % USUAL.length]! * factor);
const review = (control: number[], baseline = usual(30)) => reviewDelays([...approvals(SPLIT, control), ...approvals(START, baseline)], SPLIT);

test('24: a lasting growth of the delays is a signal that names the approval at which it was raised', () => {
  const report = review(usual(30, 3));
  assert.equal(report.status, 'SLOWER');
  assert.deepEqual([report.baseline, report.control], [{ count: 30, medianMs: 4.25 * HOUR }, { count: 30, medianMs: 12.75 * HOUR }]);
  const { after, id } = report.alarms.cusum!;
  assert.ok(after > 1 && after < 20, String(after));
  assert.equal(id, `A-new-${after}`);
  const growing = review(Array.from({ length: 40 }, (_, i) => USUAL[i % USUAL.length]! * (1 + i / 10)));
  assert.equal(growing.status, 'SLOWER');
});

test('24: steady or faster approvals, and a single forgotten one, are no signal', () => {
  assert.equal(review(usual(40)).status, 'STEADY');
  assert.equal(review(usual(40, 0.3)).status, 'STEADY');
  assert.equal(review(usual(40).map((delay, i) => (i === 20 ? delay * 20 : delay))).status, 'STEADY');
  // A forgotten approval in the baseline does not hide a later slowdown either.
  assert.equal(review(usual(30, 3), usual(30).map((delay, i) => (i === 3 ? 900 : delay))).status, 'SLOWER');
});

test('24: without enough history nothing is said, however large the delays are', () => {
  for (const [baseline, control] of [[MIN_BASELINE - 1, 30], [30, MIN_CONTROL - 1], [0, 0]] as const) {
    const report = review(usual(control, 50), usual(baseline));
    assert.deepEqual([report.status, report.alarms], ['NOT_ENOUGH_HISTORY', { median: null, ewma: null, cusum: null }]);
  }
  const broken = approvals(START, usual(30)).map((item) => ({ ...item, requestedMs: item.approvedMs + HOUR }));
  assert.equal(reviewDelays([...broken, ...approvals(SPLIT, usual(30, 3))], SPLIT).baseline.count, 0, 'approved before it was requested');
});

test('24: delays that are all alike do not turn a small difference into an alarm', () => {
  assert.equal(review(Array(40).fill(4.2), Array(30).fill(4)).status, 'STEADY');
  assert.equal(review(Array(40).fill(8), Array(30).fill(4)).status, 'SLOWER');
});

test('24: the detectors do what their names say', () => {
  assert.equal(median([3, 1, 2]), 2);
  assert.equal(median([4, 1, 2, 3]), 2.5);
  assert.deepEqual(TRACKS.cusum([1, -3, 2]).map((level) => +level.toFixed(2)), [0.5, 0, 1.5]);
  assert.deepEqual(TRACKS.ewma([1, 1]).map((level) => +level.toFixed(2)), [0.2, 0.36]);
  assert.deepEqual(TRACKS.median([1, 2, 3, 4, 5, 6, 7, 100]).slice(5), [-Infinity, 4, 5]);
});

test('24: the signal is no finding and the app does not use it yet', () => {
  const statuses = [review(usual(30, 3)), review(usual(30)), review([])].map((report) => report.status);
  assert.deepEqual(statuses, ['SLOWER', 'STEADY', 'NOT_ENOUGH_HISTORY']);
  const users = readdirSync(new URL('../src/', import.meta.url), { recursive: true, encoding: 'utf8' })
    .filter((name) => /\.tsx?$/.test(name) && !name.startsWith('signals'))
    .filter((name) => readFileSync(new URL(`../src/${name}`, import.meta.url), 'utf8').includes('signals/'));
  assert.deepEqual(users, []);
  assert.ok(Object.values(LIMITS).every((limit) => limit > 0));
});
