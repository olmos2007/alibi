// One Jira issue -> one source document. The client is injected and always acts as the current user.

import { adfToBlocks } from './adf';
import { failed, fetchJson, type HttpPolicy, type HttpResponse } from './http';
import { parseInstant } from '../core/normalize';
import type { Attachment, IssueFacts, IssueNeeds, Loaded, SourceDocument, StatusChange } from '../core/types';

export interface JiraClient {
  getIssue(key: string, fields: string): Promise<HttpResponse>;
  /** One page of the issue history. */
  getChangelog(key: string, startAt: number, maxResults: number): Promise<HttpResponse>;
}

interface IssueResponse {
  id?: unknown;
  /** The current key: Jira also answers to the old key of a moved issue. */
  key?: unknown;
  fields?: {
    summary?: unknown;
    description?: unknown;
    updated?: unknown;
    status?: { name?: unknown; statusCategory?: { key?: unknown } } | null;
    /** When the issue entered its present status category: for a closed issue, when it was closed. */
    statuscategorychangedate?: unknown;
    attachment?: unknown;
    issuelinks?: unknown;
    subtasks?: unknown;
  };
}

export async function loadIssue(
  key: string, siteUrl: string | Promise<string>, client: JiraClient, policy: HttpPolicy, needs: IssueNeeds = {},
): Promise<Loaded<SourceDocument>> {
  const fields = [
    'summary', 'description', 'updated',
    ...(needs.status ? ['status', 'statuscategorychangedate'] : []),
    ...(needs.attachments ? ['attachment'] : []),
    ...(needs.connected ? ['issuelinks', 'subtasks'] : []),
  ].join(',');
  const [response, history, site] = await Promise.all([
    fetchJson(() => client.getIssue(key, fields), policy),
    needs.history ? loadStatusChanges(key, client, policy) : null,
    siteUrl,
  ]);
  if (!response.ok) return response;
  if (history && !history.ok) return history;
  const issue = response.value as IssueResponse | null;
  if (typeof issue?.id !== 'string' || typeof issue.key !== 'string' || !issue.fields) return failed('BAD_RESPONSE');
  const { summary, description, updated } = issue.fields;
  return {
    ok: true,
    value: {
      product: 'jira',
      id: issue.key,
      internalId: issue.id,
      title: typeof summary === 'string' ? summary : '',
      url: `${site}/browse/${encodeURIComponent(issue.key)}`,
      version: { number: null, updatedAt: typeof updated === 'string' ? updated : null },
      current: true,
      blocks: adfToBlocks(description, 'description'),
      ...(Object.values(needs).some(Boolean) ? { facts: readFacts(issue.fields, history?.value ?? null, needs) } : {}),
    },
  };
}

function readFacts(fields: NonNullable<IssueResponse['fields']>, statusChanges: StatusChange[] | null, needs: IssueNeeds): IssueFacts {
  const { status, statuscategorychangedate: since } = fields;
  return {
    status: needs.status && typeof status?.name === 'string' && typeof status.statusCategory?.key === 'string'
      ? { name: status.name, done: status.statusCategory.key === 'done', since: typeof since === 'string' ? since : null }
      : null,
    statusChanges,
    attachments: needs.attachments ? readAttachments(fields.attachment) : null,
    ...(needs.connected ? { connectedIds: readConnected(fields.issuelinks, fields.subtasks) } : {}),
  };
}

/** Jira returns all attachments of an issue at once. A list with an unreadable entry is not a confirmed list. */
function readAttachments(list: unknown): Attachment[] | null {
  if (!Array.isArray(list)) return null;
  const attachments: Attachment[] = [];
  for (const item of list as ({ id?: unknown; filename?: unknown; size?: unknown } | null)[]) {
    if (typeof item?.id !== 'string' || typeof item.filename !== 'string') return null;
    attachments.push({ id: item.id, name: item.filename, size: typeof item.size === 'number' ? item.size : null });
  }
  return attachments;
}

/** Jira returns all links and subtasks at once, but only those that the user may see. */
function readConnected(links: unknown, subtasks: unknown): string[] | null {
  if (!Array.isArray(links) || (subtasks !== undefined && !Array.isArray(subtasks))) return null;
  type Linked = { id?: unknown } | null | undefined;
  const issues: Linked[] = [
    ...(links as ({ inwardIssue?: Linked; outwardIssue?: Linked } | null)[]).map((link) => link?.inwardIssue ?? link?.outwardIssue),
    ...((subtasks ?? []) as Linked[]),
  ];
  const ids = issues.map((issue) => issue?.id).filter((id): id is string => typeof id === 'string');
  return ids.length === issues.length ? ids : null;
}

const PAGE_SIZE = 100;
/** 2,000 changes. A longer history is reported as not checked instead of being checked in part. */
const MAX_PAGES = 20;

interface ChangelogResponse {
  total?: unknown;
  values?: { id?: unknown; created?: unknown; author?: { accountId?: unknown } | null; items?: Record<string, unknown>[] }[];
}

/** Every status change of the issue, oldest first, or a failure: never a part presented as the whole. */
async function loadStatusChanges(key: string, client: JiraClient, policy: HttpPolicy): Promise<Loaded<StatusChange[]>> {
  const deadline = policy.now() + policy.totalTimeoutMs;
  const seen = new Set<string>();
  const changes: (StatusChange & { ms: number })[] = [];
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const response = await fetchJson(
      () => client.getChangelog(key, seen.size, PAGE_SIZE),
      { ...policy, totalTimeoutMs: deadline - policy.now() },
    );
    if (!response.ok) return response;
    const { total, values } = (response.value ?? {}) as ChangelogResponse;
    if (typeof total !== 'number' || !Array.isArray(values)) return failed('BAD_RESPONSE');
    const known = seen.size;
    for (const entry of values) {
      const at = typeof entry?.created === 'string' ? parseInstant(entry.created) : null;
      if (typeof entry?.id !== 'string' || !at?.ok || !Array.isArray(entry.items)) return failed('BAD_RESPONSE');
      // A change made between two requests can shift the pages, so an entry may arrive twice.
      if (seen.has(entry.id)) continue;
      seen.add(entry.id);
      for (const item of entry.items) {
        if (item.fieldId !== 'status' && item.field !== 'status') continue;
        // Jira really names these fields fromString and toString; the latter also exists on every object.
        const [from, to] = [item.fromString, item.toString as unknown];
        if (typeof from !== 'string' || typeof to !== 'string') return failed('BAD_RESPONSE');
        const authorId = typeof entry.author?.accountId === 'string' ? entry.author.accountId : null;
        changes.push({ id: entry.id, at: entry.created as string, authorId, from, to, ms: at.value.utcMs });
      }
    }
    if (seen.size >= total) {
      changes.sort((a, b) => a.ms - b.ms || Number(a.id) - Number(b.id));
      return { ok: true, value: changes.map(({ ms: _ms, ...change }) => change) };
    }
    if (seen.size === known) return failed('INCOMPLETE');
  }
  return failed('INCOMPLETE');
}
