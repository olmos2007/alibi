// What the issue panel may ask for. The issue under review comes from the platform context, not from
// the page, and the reference is checked before anything is requested.

import { parseReference, type RecordReference } from '../core/reference';
import type { AuditReport, AuditRequest } from '../core/runAudit';
import { CHECKS, isCheckCode } from '../rules/catalog';

export interface PanelPayload {
  check?: unknown;
  referenceKind?: unknown;
  reference?: unknown;
}

export interface PanelContext {
  siteUrl?: unknown;
  extension?: { issue?: { key?: unknown } };
}

export type PanelAnswer = { ok: true; report: AuditReport } | { ok: false; message: string };

export function readPanelRequest(
  payload: PanelPayload, context: PanelContext, siteUrl: string,
): { ok: true; value: AuditRequest } | { ok: false; message: string } {
  const issueKey = context.extension?.issue?.key;
  if (typeof issueKey !== 'string' || issueKey === '') {
    return { ok: false, message: 'Open the panel inside a Jira issue.' };
  }
  const { check } = payload;
  if (!isCheckCode(check)) return { ok: false, message: 'Choose one of the listed checks.' };

  const input = typeof payload.reference === 'string' ? payload.reference.trim() : '';
  let reference: RecordReference | null = null;
  if (input !== '' || !CHECKS[check].referenceOptional) {
    const parsed = parseReference(payload.referenceKind === 'confluence' ? 'confluence' : 'jira', input, siteUrl);
    if (!parsed.ok) return parsed;
    reference = parsed.value;
  }
  return { ok: true, value: { check, issueKey, reference } };
}
