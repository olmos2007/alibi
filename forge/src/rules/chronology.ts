// C03: an operation is recorded as completed before it started.
// The start is stated in the issue. The completion is stated in the same issue or in a separate record of the
// same operation, for example a signed act; when a separate record is chosen, only that record counts.

import { accuracy, identifier, instant } from '../core/fieldSpecs';
import { formatDuration, type Instant } from '../core/normalize';
import { notYetHappened, orderUncertain, unsuitableReference } from '../core/reasons';
import { readRecord, type RecordReading, type RecordSpec } from '../core/record';
import { isSameMoment, moment, orderOf } from '../core/timeOrder';
import type { Reason, RuleInfo, RuleResult, SourceDocument } from '../core/types';
import { accuracyNote } from './approval';
import { NOTHING_TO_RESOLVE, notEstablished } from './outcome';

export const C03: RuleInfo = { code: 'C03', version: '1.0.0', title: 'Start and completion of one operation' };

interface StartRecord {
  operationId: string;
  startedAt: Instant;
  startedAtAccuracy: number;
}

interface CompletionRecord {
  operationId: string;
  completedAt: Instant;
  completedAtAccuracy: number;
}

const operationId = identifier('the operation id', 'OP-42', 'operation_id');

const START_RECORD: RecordSpec<StartRecord> = {
  role: 'operation',
  title: 'operation record',
  fields: {
    operationId,
    startedAt: instant('the time of the start', 'started_at'),
    startedAtAccuracy: accuracy('the accuracy of the start time', 'started_at_accuracy'),
  },
};

const completionFields: RecordSpec<CompletionRecord>['fields'] = {
  operationId,
  completedAt: instant('the time of the completion', 'completed_at'),
  completedAtAccuracy: accuracy('the accuracy of the completion time', 'completed_at_accuracy'),
};

export function checkChronology(operation: SourceDocument, separate: SourceDocument | null): RuleResult {
  const unsuitable = separate && unsuitableReference(operation, separate, 'completion', 'completion record');
  if (unsuitable) return notEstablished(C03, [unsuitable]);

  const start = readRecord(operation, START_RECORD);
  const completion = separate
    ? readRecord<CompletionRecord>(separate, { role: 'completion', title: 'completion record', fields: completionFields })
    : withoutRepeats(readRecord<CompletionRecord>(operation, { role: 'operation', title: 'operation record', fields: completionFields }), start.reasons);
  const { startedAt, startedAtAccuracy } = start.values;
  const { completedAt, completedAtAccuracy } = completion.values;
  const started = startedAt ? { at: moment(startedAt, startedAtAccuracy), evidence: start.evidence.startedAt! } : null;
  const completed = completedAt ? { at: moment(completedAt, completedAtAccuracy), evidence: completion.evidence.completedAt! } : null;
  const planned = [
    started && notYetHappened(operation, started.at, started.evidence, 'The start time'),
    completed && notYetHappened(separate ?? operation, completed.at, completed.evidence, 'The completion time'),
  ].filter((reason) => reason !== null);
  const reasons = [...start.reasons, ...completion.reasons, ...otherOperation(start, completion), ...planned];
  if (reasons.length > 0 || !started || !completed) return notEstablished(C03, reasons);

  const evidence = [started.evidence, completed.evidence];
  const order = orderOf(completed.at, started.at);
  if (order === 'UNCERTAIN') return notEstablished(C03, [orderUncertain('The start and the completion', evidence)]);
  const gap = formatDuration(completed.at.instant.utcMs - started.at.instant.utcMs);
  const result = {
    rule: C03,
    comparison: null,
    evidence,
    reasons: [],
    details: [
      'Both times are converted to UTC before they are compared. The original offsets are shown in the quoted text.',
      'The time a record was last changed is shown next to its link. It is not the time of the event and is not used as one.',
      accuracyNote(started.at, completed.at),
    ],
  };
  if (order === 'BEFORE') {
    return {
      ...result,
      status: 'FINDING',
      headline: `The operation is recorded as completed ${gap} before it started.`,
      nextStep: 'Check both times against the original documents and correct the wrong one.',
    };
  }
  return {
    ...result,
    status: 'CLEAR',
    headline: isSameMoment(completed.at, started.at)
      ? 'The operation started and was completed at the same moment.'
      : `The operation was completed ${gap} after it started.`,
    nextStep: NOTHING_TO_RESOLVE,
  };
}

function otherOperation(start: RecordReading<StartRecord>, completion: RecordReading<CompletionRecord>): Reason[] {
  const [a, b] = [start.values.operationId, completion.values.operationId];
  if (a === undefined || b === undefined || a === b) return [];
  return [{
    code: 'OPERATION_MISMATCH', role: null, field: 'operationId',
    message: 'The two records describe different operations.',
    evidence: [start.evidence.operationId!, completion.evidence.operationId!],
  }];
}

/** One issue read twice must not report the same problem twice. */
function withoutRepeats<V>(reading: RecordReading<V>, reported: readonly Reason[]): RecordReading<V> {
  const known = new Set(reported.map((reason) => `${reason.code} ${reason.message}`));
  return { ...reading, reasons: reading.reasons.filter((reason) => !known.has(`${reason.code} ${reason.message}`)) };
}
