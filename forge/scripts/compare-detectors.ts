// Compares the three detectors of src/signals/delays.ts on simulated approvals: how often each one raises a false
// alarm, and how many approvals it needs to notice a real slowdown. Run: npm run compare-detectors
//
// Pass --limits to print the alarm limits that give every detector the same rate of false alarms.

import { LIMITS, standardise, TRACKS, type Detector } from '../src/signals/delays';

const BASELINE = 30;
const CONTROL = 40;
const RUNS = 20_000;
const DETECTORS = Object.keys(TRACKS) as Detector[];

/** mulberry32: a small generator with a seed, so that every run gives the same numbers. */
function generator(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4_294_967_296;
  };
}

/** Delays around 4 hours. One in twenty is forgotten and takes ten times as long, before and after the change. */
function simulate(random: () => number, factor: number): number[] {
  const delay = (scale: number) => {
    const normal = Math.sqrt(-2 * Math.log(1 - random())) * Math.cos(2 * Math.PI * random());
    return 4 * scale * Math.exp(0.6 * normal) * (random() < 0.05 ? 10 : 1);
  };
  const baseline = Array.from({ length: BASELINE }, () => delay(1));
  return standardise(baseline, Array.from({ length: CONTROL }, () => delay(factor)));
}

/** For every simulated series and detector: the highest level reached, and the approval at which the limit was passed. */
function measure(seed: number, factor: number) {
  const random = generator(seed);
  const peaks = Object.fromEntries(DETECTORS.map((name) => [name, [] as number[]])) as Record<Detector, number[]>;
  const alarms = Object.fromEntries(DETECTORS.map((name) => [name, [] as number[]])) as Record<Detector, number[]>;
  for (let run = 0; run < RUNS; run += 1) {
    const scores = simulate(random, factor);
    for (const name of DETECTORS) {
      const track = TRACKS[name](scores);
      peaks[name].push(track.reduce((a, b) => Math.max(a, b)));
      const at = track.findIndex((level) => level > LIMITS[name]);
      if (at !== -1) alarms[name].push(at + 1);
    }
  }
  return { peaks, alarms };
}

if (process.argv.includes('--limits')) {
  const { peaks } = measure(1, 1);
  for (const name of DETECTORS) {
    const sorted = peaks[name].sort((a, b) => a - b);
    console.log(name, sorted[Math.floor(RUNS * 0.95)]!.toFixed(2));
  }
} else {
  const share = (alarms: number[]) => `${((alarms.length / RUNS) * 100).toFixed(1)} %`;
  console.log(`${RUNS} series per row; baseline ${BASELINE} approvals, then ${CONTROL} more\n`);
  console.log('| Delays after the change | Detector | Series with an alarm | Approvals until half of all series had one |\n|---|---|---|---|');
  for (const [i, factor] of [1, 1.5, 2, 3].entries()) {
    const { alarms } = measure(100 + i, factor);
    for (const name of DETECTORS) {
      const label = factor === 1 ? 'no change (false alarms)' : `${factor} times as long`;
      // Series without an alarm count too, otherwise a detector that misses the hard cases would look fast.
      const half = alarms[name].sort((a, b) => a - b)[RUNS / 2 - 1];
      console.log(`| ${label} | ${name} | ${share(alarms[name])} | ${factor === 1 ? '' : half ?? `more than ${CONTROL}`} |`);
    }
  }
}
