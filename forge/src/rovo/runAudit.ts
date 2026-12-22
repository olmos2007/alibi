// The agent's only tool. It runs the same audit as the panel and hands over checked facts, never document
// text: titles, quoted fragments, status names and file names are left out, so an instruction hidden in a record
// has no way to the model.

import { parseIssueKey, parseReference, type RecordReference, type Reference } from '../core/reference';
import type { AuditReport, AuditRequest } from '../core/runAudit';
import { CHECKS, isCheckCode } from '../rules/catalog';

export interface AgentPayload {
  check?: unknown;
  issueKey?: unknown;
  referenceIssueKey?: unknown;
  referencePageId?: unknown;
  /** Added by the platform when the chat is opened next to an issue. */
  context?: { jira?: { issueKey?: unknown } };
}

export interface AgentAnswer {
  /** False means no audit result exists, whatever the reason. */
  completed: boolean;
  status: AuditReport['status'] | 'INPUT_NEEDED';
  message: string;
  nextStep: string;
  rule?: { code: string; version: string; title: string };
  comparison?: AuditReport['comparison'];
  /** For C06: the versions of the budget over time, and the same payment against the current version. */
  asOf?: AuditReport['asOf'];
  /** The same dependence in words, for agents that do not have the instructions of our own one. */
  dependsOn?: string;
  sources?: AgentSource[];
  problems?: string[];
  limitations?: string[];
  auditId?: string;
  checkedAt?: string;
}

export interface AgentSource {
  role: string;
  field: string;
  value: string | null;
  product: string;
  id: string;
  version: number | null;
  updatedAt: string | null;
  location: string;
  url: string;
}

const text = (value: unknown): string => (typeof value === 'string' ? value.trim() : '');

export function readAgentRequest(payload: AgentPayload, siteUrl: string): Reference<AuditRequest> {
  // A model may add the words next to the code: "C02 payment before approval".
  const asked = text(payload.check).toUpperCase();
  const codes = [...new Set(asked.match(/\bC\d+\b/g))];
  const check = asked === '' ? 'C01' : codes.length === 1 ? codes[0] : null;
  if (!isCheckCode(check)) {
    return { ok: false, message: `The check must be one of ${Object.keys(CHECKS).join(', ')}.` };
  }
  const issueInput = text(payload.issueKey) || text(payload.context?.jira?.issueKey);
  if (!issueInput) return { ok: false, message: 'The key of the issue to check is missing.' };
  const issue = parseIssueKey(issueInput, siteUrl);
  if (!issue.ok) return issue;

  const [keyInput, pageInput] = [text(payload.referenceIssueKey), text(payload.referencePageId)];
  let reference: RecordReference | null = null;
  if (keyInput && pageInput) return { ok: false, message: 'Only one reference record can be used: a Jira issue key or a Confluence page id.' };
  if (keyInput && CHECKS[check].pageVersions) {
    return { ok: false, message: 'This check needs a Confluence page, because a Jira issue does not keep its earlier versions.' };
  }
  if (keyInput || pageInput) {
    const parsed = parseReference(keyInput ? 'jira' : 'confluence', keyInput || pageInput, siteUrl);
    if (!parsed.ok) return parsed;
    reference = parsed.value;
  } else if (!CHECKS[check].referenceOptional) {
    return { ok: false, message: `The reference record is missing: ${REFERENCE_WANTED[check]}, as a Jira issue key or a Confluence page id.` };
  }
  return { ok: true, value: { check, issueKey: issue.value, reference } };
}

const REFERENCE_WANTED = {
  C01: 'the budget record',
  C02: 'the approval policy',
  C03: 'the completion record',
  C04: 'the test report',
  C05: 'the document policy',
  C06: 'the budget page',
  C07: 'the budget record',
} as const;

export async function auditForAgent(
  payload: AgentPayload, siteUrl: string, audit: (request: AuditRequest) => Promise<AuditReport>,
): Promise<AgentAnswer> {
  const request = readAgentRequest(payload, siteUrl);
  if (!request.ok) {
    return {
      completed: false,
      status: 'INPUT_NEEDED',
      message: request.message,
      nextStep: 'Ask the user for the missing value. Do not report an audit result.',
    };
  }
  return toAgentAnswer(await audit(request.value));
}

function dependence(asOf: NonNullable<AuditReport['asOf']>): string {
  const others = asOf.dependsOn.filter((item) => item.version !== asOf.inForce).length;
  return `This result depends on version ${asOf.inForce} of the budget page. If that version were missing, there would be no result.${
    others > 0 ? ' If any other version were missing, the result would stay the same.' : ''} The check looked for no other document.`;
}

/** Values the engine built itself: amounts, times, verdicts and counts. Any other value is text from a record. */
const CALCULATED = new Set([
  'spentTotal', 'approvedLimit', 'paidAt', 'approvedAt', 'startedAt', 'completedAt', 'closedAt', 'result', 'attachments',
  'amount', 'limitInForce', 'limitToday',
]);

export function toAgentAnswer(report: AuditReport): AgentAnswer {
  return {
    completed: report.status === 'FINDING' || report.status === 'CLEAR',
    status: report.status,
    message: report.headline,
    nextStep: report.nextStep,
    rule: { code: report.rule.code, version: report.rule.version, title: report.rule.title },
    comparison: report.comparison,
    ...(report.asOf ? { asOf: report.asOf, dependsOn: dependence(report.asOf) } : {}),
    sources: report.evidence.map((item) => ({
      role: item.role,
      field: item.field,
      value: CALCULATED.has(item.field) ? item.normalized : null,
      product: item.product,
      id: item.sourceId,
      version: item.version.number,
      updatedAt: item.version.updatedAt,
      location: item.location,
      url: item.url,
    })),
    problems: [...report.failures.map((failure) => failure.message), ...report.reasons.map((reason) => reason.message)],
    limitations: report.limitations,
    auditId: report.auditId,
    checkedAt: report.checkedAt,
  };
}
