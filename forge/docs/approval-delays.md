# Signals about slower approvals

**This is not part of the app yet.** `src/signals/delays.ts` is a tested module that no panel, agent or rule uses.

An approval that takes longer than usual breaks no rule. It can still show a problem early: an overloaded approver, a new
step in the process, or a deputy who was never named. Such a signal is an anomaly, not a discrepancy, so it has its own
result (`SLOWER`, `STEADY`, `NOT_ENOUGH_HISTORY`) and can never appear as a finding of C01 to C05.

## How it works

1. Take the completed approvals of one type and split them by time into a baseline and a control period.
2. Describe the baseline by its median and its median deviation. One forgotten approval cannot move either of them.
3. Compare each later approval with the baseline and watch the sequence with three detectors:
   - **Median:** the median of the last 7 approvals.
   - **EWMA:** a running average in which recent approvals weigh more.
   - **CUSUM:** a running sum of everything above the usual level.
4. With fewer than 20 approvals in the baseline or 5 in the control period, give no signal.

## Which detector is better

Simulated approvals of about 4 hours; one in twenty is forgotten and takes ten times as long. The alarm limits were set so
that all three detectors raise a false alarm equally often, in about 5 of 100 steady series. Only then can their speed be
compared. 20,000 series per row, baseline of 30 approvals, then 40 more:

| Delays after the change | Detector | Series with an alarm | Approvals until half of all series had one |
|---|---|---|---|
| no change (false alarms) | median | 5.2 % | |
| no change (false alarms) | ewma | 5.1 % | |
| no change (false alarms) | cusum | 5.2 % | |
| 1.5 times as long | median | 30.1 % | more than 40 |
| 1.5 times as long | ewma | 26.5 % | more than 40 |
| 1.5 times as long | cusum | 47.7 % | more than 40 |
| 2 times as long | median | 61.4 % | 25 |
| 2 times as long | ewma | 53.9 % | 35 |
| 2 times as long | cusum | 86.1 % | 20 |
| 3 times as long | median | 91.4 % | 7 |
| 3 times as long | ewma | 86.1 % | 12 |
| 3 times as long | cusum | 99.4 % | 11 |

- CUSUM misses the fewest slowdowns, so it decides the result.
- The simple median is faster when delays triple.
- EWMA is the weakest of the three here: a single forgotten approval pulls it up, so its limit has to be high.
- A slowdown by half is missed by every detector more often than it is found within 40 approvals.

The numbers describe simulated data. They say nothing yet about real approvals. To repeat them, run
`npm run compare-detectors` (about a second); `-- --limits` prints the alarm limits.
