// Entry points named in manifest.yml.

import Resolver from '@forge/resolver';
import { auditOnSite } from './forge/audit';
import { readSiteUrl } from './forge/clients';
import { readPanelRequest, type PanelAnswer, type PanelContext, type PanelPayload } from './panel/request';
import { auditForAgent, type AgentPayload } from './rovo/runAudit';

const resolver = new Resolver();

resolver.define('runAudit', async (request): Promise<PanelAnswer> => {
  const context = request.context as PanelContext;
  const siteUrl = typeof context.siteUrl === 'string' && context.siteUrl ? context.siteUrl : await readSiteUrl();
  const asked = readPanelRequest((request.payload ?? {}) as PanelPayload, context, siteUrl);
  return asked.ok ? { ok: true, report: await auditOnSite(asked.value, siteUrl) } : asked;
});

export const panel = resolver.getDefinitions();

export async function runAuditAction(payload: AgentPayload) {
  const siteUrl = await readSiteUrl();
  return auditForAgent(payload, siteUrl, (request) => auditOnSite(request, siteUrl));
}
