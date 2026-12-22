// The one audit used by the Jira panel and by the Rovo agent: load, validate, decide, report.
// Nothing is cached. Each run reads its records again with the current user's permissions.

import { CHECKS } from '../rules/catalog';
import type { RecordReference } from './reference';
import type {
  AuditStatus, CheckCode, IssueNeeds, Loaded, LoadFailure, Product, RuleInfo, RuleResult, SourceDocument, SourceRole,
} from './types';

export interface AuditRequest {
  check: CheckCode;
  issueKey: string;
  /** null only for a check that can read everything from the issue itself. */
  reference: RecordReference | null;
}

export interface AuditSources {
  loadIssue(key: string, needs: IssueNeeds): Promise<Loaded<SourceDocument>>;
  loadPage(pageId: string, versions: boolean): Promise<Loaded<SourceDocument>>;
}

export interface AuditClock {
  now(): number;
  newId(): string;
}

export type AuditMode = 'JIRA_ONLY' | 'JIRA_JIRA' | 'JIRA_CONFLUENCE';

export interface SourceFailure extends LoadFailure {
  role: SourceRole;
  message: string;
}

export interface AuditReport extends Omit<RuleResult, 'status'> {
  status: AuditStatus;
  auditId: string;
  mode: AuditMode;
  checkedAt: string;
  /** Present only when status is UNAVAILABLE. */
  failures: SourceFailure[];
  limitations: string[];
  timings: { loadMs: number; evaluateMs: number };
}

export async function runAudit(request: AuditRequest, sources: AuditSources, clock: AuditClock): Promise<AuditReport> {
  const check = CHECKS[request.check];
  const { reference } = request;
  if (!reference && !check.referenceOptional) throw new Error(`${request.check} needs a reference record`);

  const started = clock.now();
  const [subject, support] = await Promise.all([
    sources.loadIssue(request.issueKey, check.needs),
    reference === null ? null : reference.kind === 'jira' ? sources.loadIssue(reference.key, {}) : sources.loadPage(reference.pageId, check.pageVersions ?? false),
  ]);
  const loaded = clock.now();

  const failures = [
    ...(subject.ok ? [] : [describe(check.subject, 'jira', subject.failure)]),
    ...(!support || support.ok ? [] : [describe(check.reference, reference!.kind, support.failure)]),
  ];
  const result = subject.ok && (!support || support.ok)
    ? { ...evaluate(subject.value, support?.value ?? null), failures }
    : unavailable(check.rule, failures);

  return {
    ...result,
    auditId: clock.newId(),
    mode: reference === null ? 'JIRA_ONLY' : reference.kind === 'jira' ? 'JIRA_JIRA' : 'JIRA_CONFLUENCE',
    checkedAt: new Date(loaded).toISOString(),
    limitations: [
      ...check.limitations,
      ...(reference?.kind === 'jira' ? ['Both records are Jira issues. No separate approved document was consulted.'] : []),
    ],
    timings: { loadMs: loaded - started, evaluateMs: clock.now() - loaded },
  };

  function evaluate(issue: SourceDocument, other: SourceDocument | null): RuleResult {
    return check.referenceOptional ? check.evaluate(issue, other) : check.evaluate(issue, other!);
  }
}

/** Says that the check did not happen and nothing else: not even the half that could be read. */
function unavailable(rule: RuleInfo, failures: SourceFailure[]) {
  return {
    status: 'UNAVAILABLE' as const,
    rule,
    headline: 'The check could not be completed.',
    nextStep: failures.some((failure) => failure.kind === 'NO_ACCESS')
      ? 'Check the selected record, or ask its owner for access, then run the audit again.'
      : 'Run the audit again in a moment.',
    comparison: null,
    evidence: [],
    reasons: [],
    details: [],
    failures,
  };
}

const RECORD_NAMES: Readonly<Record<SourceRole, string>> = {
  expense: 'The expense record',
  budget: 'The selected budget record',
  payment: 'The payment record',
  approvalPolicy: 'The selected approval policy',
  operation: 'The operation record',
  completion: 'The selected completion record',
  release: 'The release record',
  testReport: 'The selected test report',
  delivery: 'The operation record',
  documentPolicy: 'The selected document policy',
};

function describe(role: SourceRole, product: Product, failure: LoadFailure): SourceFailure {
  const service = product === 'jira' ? 'Jira' : 'Confluence';
  const wait = failure.retryAfterSeconds ? ` Try again in ${failure.retryAfterSeconds} s.` : '';
  const message = {
    NO_ACCESS: `${RECORD_NAMES[role]} is not available. It may not exist, or you may not have permission to view it.${
      product === 'confluence' ? ' If Confluence is not connected on this site, choose a Jira issue instead.' : ''}`,
    RATE_LIMITED: `${service} is limiting requests at the moment.${wait}`,
    TIMEOUT: `${service} did not answer in time.`,
    PRODUCT_ERROR: `${service} reported an error.`,
    BAD_RESPONSE: `${service} returned an answer that could not be read.`,
    INCOMPLETE: `${service} returned only a part of a list that this check needs in full.`,
  }[failure.kind];
  return { ...failure, role, message };
}
