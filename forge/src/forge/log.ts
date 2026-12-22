import type { AuditReport } from '../core/runAudit';

/** Codes and durations only: no keys, titles, amounts or text from the records. */
export function logEntry(report: AuditReport) {
  return {
    event: 'audit',
    auditId: report.auditId,
    rule: `${report.rule.code}@${report.rule.version}`,
    mode: report.mode,
    status: report.status,
    codes: [...report.reasons.map((reason) => reason.code), ...report.failures.map((failure) => failure.kind)],
    ...report.timings,
  };
}
