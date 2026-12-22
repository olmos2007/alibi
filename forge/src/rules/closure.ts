// C04: an issue was closed although the last attempt of its required test had failed.
// The issue states its build and its required test. The test report lists the attempts. Only attempts of the same
// test on the same build that ended before the issue was closed are considered.

import { evidenceOf } from '../core/evidence';
import { identifier } from '../core/fieldSpecs';
import { easilyConfused, parseInstant } from '../core/normalize';
import { notYetHappened, orderUncertain, unsuitableReference } from '../core/reasons';
import { readRecord, type RecordSpec } from '../core/record';
import { readRows, type TableRow } from '../core/rows';
import { moment, orderOf, type Moment } from '../core/timeOrder';
import type { Evidence, Reason, ReasonCode, RuleInfo, RuleResult, SourceDocument } from '../core/types';
import { NOTHING_TO_RESOLVE, notEstablished } from './outcome';

export const C04: RuleInfo = { code: 'C04', version: '1.0.0', title: 'Closed issue and its required test' };

interface ReleaseRecord {
  buildId: string;
  requiredTest: string;
}

const RELEASE_RECORD: RecordSpec<ReleaseRecord> = {
  role: 'release',
  title: 'release record',
  fields: {
    buildId: identifier('the build id', '1.4.2', 'build_id'),
    requiredTest: identifier('the required test', 'payments-regression', 'required_test'),
  },
};

const RUN_COLUMNS = {
  build: ['build_id', 'build'],
  test: ['test_id', 'test'],
  result: ['result'],
  finishedAt: ['finished_at', 'finished'],
} as const;
type RunRow = TableRow<keyof typeof RUN_COLUMNS>;

type Verdict = 'PASSED' | 'FAILED' | 'NONE';
interface Attempt {
  verdict: Verdict;
  at: Moment;
  evidence: Evidence;
}

export function checkClosure(release: SourceDocument, report: SourceDocument): RuleResult {
  const unsuitable = unsuitableReference(release, report, 'testReport', 'test report');
  if (unsuitable) return notEstablished(C04, [unsuitable]);

  const record = readRecord(release, RELEASE_RECORD);
  const closing = readClosing(release);
  const { buildId, requiredTest } = record.values;
  const runs = buildId !== undefined && requiredTest !== undefined ? readAttempts(report, buildId, requiredTest) : null;
  const reasons = [...record.reasons, ...(closing.ok ? [] : [closing.reason]), ...(runs?.reasons ?? [])];
  if (reasons.length > 0 || !closing.ok || !runs) return notEstablished(C04, reasons);

  const before = runs.attempts.filter((attempt) => orderOf(closing.at, attempt.at) === 'NOT_BEFORE');
  const around = runs.attempts.filter((attempt) => orderOf(closing.at, attempt.at) === 'UNCERTAIN');
  const later = runs.attempts.length - before.length - around.length;
  if (before.length + around.length === 0) {
    return notEstablished(C04, [{
      code: 'TEST_RUN_NOT_FOUND', role: 'testReport', field: null, evidence: [record.evidence.buildId!, record.evidence.requiredTest!],
      message: later > 0
        ? 'The report lists the required test for this build only after the issue was closed.'
        : 'The report lists no attempt of the required test for this build.',
    }]);
  }

  // The last attempt is the one that no other attempt may have followed. Rivals matter only if they disagree.
  const last = before.reduce<Attempt | null>((latest, item) => (!latest || item.at.instant.utcMs >= latest.at.instant.utcMs ? item : latest), null);
  const rivals = before.filter((item) => last && item.verdict !== last.verdict && orderOf(item.at, last.at) !== 'BEFORE');
  if (last && rivals.length > 0) {
    return notEstablished(C04, [{
      code: 'AMBIGUOUS_ATTEMPT', role: 'testReport', field: 'result', evidence: [...rivals, last].map((item) => item.evidence),
      message: 'Attempts with different results ended at the same time, so the last one cannot be told.',
    }]);
  }
  const disagreeing = around.filter((item) => item.verdict !== (last ?? around[0]!).verdict);
  if (disagreeing.length > 0 || (!last && around.length > 0)) {
    return notEstablished(C04, [orderUncertain('The closing of the issue and an attempt of the test', [closing.evidence, ...around.map((item) => item.evidence)])]);
  }

  const decisive = last!;
  if (decisive.verdict === 'NONE') {
    return notEstablished(C04, [{
      code: 'NO_VERDICT', role: 'testReport', field: 'result', evidence: [decisive.evidence],
      message: 'The last attempt before the closing has neither passed nor failed.',
    }]);
  }
  const considered = before.length + around.length;
  const result = {
    rule: C04,
    comparison: null,
    evidence: [closing.evidence, decisive.evidence],
    reasons: [],
    details: [
      `Attempts of the required test on this build that ended before the closing: ${considered}. The last one decides.`,
      ...(later > 0 ? [`Attempts after the closing are not counted: ${later}.`] : []),
      `Rows about other builds or tests are not counted: ${runs.others}.`,
      'The closing time is the moment Jira moved the issue into a Done status.',
    ],
  };
  return decisive.verdict === 'FAILED'
    ? {
        ...result,
        status: 'FINDING',
        headline: 'The issue was closed although the last attempt of its required test had failed.',
        nextStep: 'Repeat the test on this build, or record who accepted the failure and why.',
      }
    : {
        ...result,
        status: 'CLEAR',
        headline: 'The last attempt of the required test before the closing passed.',
        nextStep: NOTHING_TO_RESOLVE,
      };
}

type Closing = { ok: true; at: Moment; evidence: Evidence } | { ok: false; reason: Reason };

function readClosing(release: SourceDocument): Closing {
  const refuse = (code: ReasonCode, message: string): Closing =>
    ({ ok: false, reason: { code, role: 'release', field: 'closedAt', message, evidence: [] } });
  const status = release.facts?.status;
  if (!status) return refuse('CLOSING_TIME_UNKNOWN', 'Jira did not return the status of the issue.');
  if (!status.done) return refuse('ISSUE_NOT_CLOSED', 'The issue is not closed, so there is nothing to compare with the test yet.');
  const since = status.since === null ? null : parseInstant(status.since);
  if (!since?.ok) return refuse('CLOSING_TIME_UNKNOWN', 'Jira did not return the moment at which the issue was closed.');
  return {
    ok: true,
    at: moment(since.value),
    evidence: evidenceOf('release', release, {
      field: 'closedAt', raw: '', fragment: `Status: ${status.name}`, location: 'issue status',
    }, since.value.utc),
  };
}

function readAttempts(report: SourceDocument, buildId: string, requiredTest: string) {
  const table = readRows(report.blocks, RUN_COLUMNS);
  const reasons: Reason[] = [];
  const cite = (row: { fragment: string; location: string }, normalized: string | null = null): Evidence =>
    evidenceOf('testReport', report, { field: 'result', raw: '', ...row }, normalized);
  const refuse = (code: ReasonCode, message: string, evidence: Evidence[]) =>
    reasons.push({ code, role: 'testReport', field: 'result', message, evidence });

  for (const header of table.incomplete) {
    refuse('UNSUPPORTED_TABLE', 'A table of the test report needs the columns build, test, result and finished at, each once.', [cite(header)]);
  }
  if (table.tables === 0 && table.incomplete.length === 0) {
    refuse('MISSING_FIELD', 'The test report has no table with the columns build, test, result and finished at.', []);
  }

  const attempts: Attempt[] = [];
  let others = 0;
  for (const row of table.rows) {
    const relation = relationOf(row, buildId, requiredTest);
    if (relation === 'other') {
      others += 1;
      continue;
    }
    if (relation === 'similar') {
      refuse('SIMILAR_IDENTIFIER', 'A row names the build or the test almost, but not exactly, as the issue does. Write them identically.', [cite(row)]);
      continue;
    }
    const at = parseInstant(row.cells.finishedAt);
    if (!at.ok) {
      refuse(at.code, 'The time at which an attempt of the required test ended cannot be read. Expected, for example: 2026-12-18T12:00:00+05:00.', [cite(row)]);
      continue;
    }
    const planned = notYetHappened(report, moment(at.value), cite(row), 'The end of a test run');
    if (planned) {
      reasons.push(planned);
      continue;
    }
    const verdict = verdictOf(row.cells.result);
    attempts.push({ verdict, at: moment(at.value), evidence: cite(row, verdict === 'NONE' ? null : verdict) });
  }
  return { attempts, reasons, others };
}

function relationOf(row: RunRow, buildId: string, requiredTest: string): 'same' | 'similar' | 'other' {
  const relations = ([[row.cells.build, buildId], [row.cells.test, requiredTest]] as const).map(([written, wanted]) =>
    written.normalize('NFC') === wanted ? 'same' : easilyConfused(written, wanted) ? 'similar' : 'other');
  if (relations.includes('other')) return 'other';
  return relations.includes('similar') ? 'similar' : 'same';
}

function verdictOf(text: string): Verdict {
  const word = text.trim().toUpperCase();
  if (word === 'PASSED' || word === 'PASS') return 'PASSED';
  if (word === 'FAILED' || word === 'FAIL') return 'FAILED';
  return 'NONE';
}
