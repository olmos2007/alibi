// The audit connected to the live site. The panel and the agent both call `auditOnSite`.

import { randomUUID } from 'node:crypto';
import { loadPage } from '../adapters/confluence';
import { loadWithConnected } from '../adapters/connected';
import { DEFAULT_POLICY, type HttpPolicy } from '../adapters/http';
import { loadIssue } from '../adapters/jira';
import { runAudit, type AuditReport, type AuditRequest } from '../core/runAudit';
import { confluenceClient, jiraClient } from './clients';
import { needsConsent } from './consent';
import { logEntry } from './log';

const POLICY: HttpPolicy = { ...DEFAULT_POLICY, mustPropagate: needsConsent };

export async function auditOnSite(request: AuditRequest, siteUrl: string): Promise<AuditReport> {
  const report = await runAudit(
    request,
    {
      loadIssue: (key, needs) => (needs.connected
        ? loadWithConnected(key, siteUrl, jiraClient, POLICY)
        : loadIssue(key, siteUrl, jiraClient, POLICY, needs)),
      loadPage: (pageId, versions) => loadPage(pageId, siteUrl, confluenceClient, POLICY, versions),
    },
    { now: () => Date.now(), newId: () => randomUUID() },
  );
  console.log(JSON.stringify(logEntry(report)));
  return report;
}
