// One issue together with the issues connected with it: its linked issues and its subtasks, as Jira lists them.

import { failed, type HttpPolicy } from './http';
import { loadIssue, type JiraClient } from './jira';
import type { Loaded, SourceDocument } from '../core/types';

/** Each connected issue is one more request within the 25 seconds of a Forge function. */
const MAX_CONNECTED = 30;

export async function loadWithConnected(
  key: string, siteUrl: string | Promise<string>, client: JiraClient, policy: HttpPolicy,
): Promise<Loaded<SourceDocument>> {
  const deadline = policy.now() + policy.totalTimeoutMs;
  const issue = await loadIssue(key, siteUrl, client, policy, { connected: true });
  if (!issue.ok) return issue;
  const listed = issue.value.facts?.connectedIds;
  if (!listed) return failed('BAD_RESPONSE');

  const ids = [...new Set(listed)].filter((id) => id !== issue.value.internalId);
  if (ids.length > MAX_CONNECTED) return failed('INCOMPLETE');
  const rest = { ...policy, totalTimeoutMs: deadline - policy.now() };
  const documents = await Promise.all(ids.map((id) => loadIssue(id, siteUrl, client, rest)));
  // A connected record that cannot be read may hold a payment. Which one it is, is not said.
  const linked = documents.flatMap((document) => (document.ok ? document.value : []));
  return linked.length === ids.length ? { ok: true, value: { ...issue.value, linked } } : failed('INCOMPLETE');
}
