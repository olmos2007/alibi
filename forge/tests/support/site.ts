// A small stand-in for a Jira + Confluence site. It answers with the same JSON shapes as the REST APIs,
// so tests go through the real adapters. The site has a current user who may be denied some records.

import { loadPage } from '../../src/adapters/confluence';
import { DEFAULT_POLICY, type HttpPolicy, type HttpResponse } from '../../src/adapters/http';
import { loadWithConnected } from '../../src/adapters/connected';
import { loadIssue, type JiraClient } from '../../src/adapters/jira';
import type { RecordReference } from '../../src/core/reference';
import { runAudit, type AuditReport, type AuditRequest, type AuditSources } from '../../src/core/runAudit';
import type { CheckCode } from '../../src/core/types';

export const SITE_URL = 'https://example.atlassian.net';

type Node = Record<string, unknown>;
export const text = (value: string, ...marks: string[]): Node => ({
  type: 'text', text: value, ...(marks.length ? { marks: marks.map((type) => ({ type })) } : {}),
});
export const paragraph = (...content: (Node | string)[]): Node => ({
  type: 'paragraph', content: content.map((item) => (typeof item === 'string' ? text(item) : item)),
});
export const lines = (...values: string[]): Node => paragraph(...values.flatMap((value, i) => (i ? [{ type: 'hardBreak' }, value] : [value])));
export const code = (value: string): Node => ({ type: 'codeBlock', attrs: { language: 'json' }, content: [text(value)] });
export const table = (...rows: string[][]): Node => ({
  type: 'table',
  content: rows.map((cells) => ({ type: 'tableRow', content: cells.map((cell) => ({ type: 'tableCell', content: [paragraph(cell)] })) })),
});
export const doc = (...content: Node[]): Node => ({ type: 'doc', version: 1, content });
export const record = (value: object): Node => doc(code(JSON.stringify(value, null, 2)));

export function response(status: number, body: unknown, headers: Record<string, string> = {}): HttpResponse {
  const known = new Map(Object.entries(headers).map(([name, value]) => [name.toLowerCase(), value]));
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: (name) => known.get(name.toLowerCase()) ?? null },
    json: async () => (typeof body === 'string' ? JSON.parse(body) : structuredClone(body)),
  };
}

export const FAST: HttpPolicy = { ...DEFAULT_POLICY, attemptTimeoutMs: 200, totalTimeoutMs: 1_000, sleep: async () => {} };

/** One line of the issue history. Without `from` and `to` it is some other edit, such as a new assignee. */
export interface HistoryEntry {
  at: string;
  by?: string;
  from?: string;
  to?: string;
}

interface FakeIssue {
  id: string;
  fields: Record<string, unknown>;
  history: HistoryEntry[];
}

const NOT_FOUND = { errorMessages: ['Issue does not exist or you do not have permission to see it.'] };

export class FakeSite {
  readonly requests: string[] = [];
  readonly denied = new Set<string>();
  /** Lets a test replace the answer to one page of an issue history. */
  changelogAnswer: ((key: string, startAt: number, usual: HttpResponse) => HttpResponse) | null = null;
  private readonly issues = new Map<string, FakeIssue>();
  private readonly pages = new Map<string, { title: string; status: string; versions: { number: number; at: string; body: Node }[] }>();
  /** Lets a test replace the answer with the versions of a page. */
  versionsAnswer?: (pageId: string, cursor: string | null, usual: HttpResponse) => HttpResponse;
  private revision = 0;

  /** `fields` adds what Jira itself knows: status, statuscategorychangedate, attachment, another `updated`. */
  issue(key: string, description: Node | null, summary = `Summary of ${key}`, fields: Record<string, unknown> = {}): this {
    const known = this.issues.get(key);
    this.revision += 1;
    const updated = `2026-12-18T12:00:${String(this.revision).padStart(2, '0')}.000+0500`;
    this.issues.set(key, {
      id: known?.id ?? String(10_000 + this.issues.size),
      fields: { ...known?.fields, summary, description, updated, ...fields },
      history: known?.history ?? [],
    });
    return this;
  }

  /** Links two issues; Jira shows the link in both of them. */
  link(from: string, to: string): this {
    const [a, b] = [this.issues.get(from)!, this.issues.get(to)!];
    const type = { name: 'Relates' };
    a.fields.issuelinks = [...(a.fields.issuelinks as unknown[] ?? []), { id: '1', type, outwardIssue: { id: b.id, key: to } }];
    b.fields.issuelinks = [...(b.fields.issuelinks as unknown[] ?? []), { id: '1', type, inwardIssue: { id: a.id, key: from } }];
    return this;
  }

  history(key: string, ...entries: HistoryEntry[]): this {
    this.issues.get(key)!.history = entries;
    return this;
  }

  /** Every call publishes one more version, at the given time. */
  page(id: string, body: Node, title = 'Approved budget', status = 'current', at = '2026-12-18T04:00:00.000Z'): this {
    const versions = this.pages.get(id)?.versions ?? [];
    this.pages.set(id, { title, status, versions: [...versions, { number: versions.length + 1, at, body }] });
    return this;
  }

  private readonly jira: JiraClient = {
    getIssue: async (requested, wanted) => {
      this.requests.push(`issue ${requested}`);
      // Jira answers to the numeric id as well as to the key.
      const [key, issue] = [...this.issues].find(([known, item]) => known === requested || item.id === requested) ?? [];
      if (!key || !issue || this.denied.has(key)) return response(404, NOT_FOUND);
      const fields = Object.fromEntries(wanted.split(',').filter((name) => name in issue.fields).map((name) => [name, issue.fields[name]]));
      if (wanted.includes('issuelinks')) fields.issuelinks ??= [];
      return response(200, { id: issue.id, key, fields });
    },
    getChangelog: async (requested, startAt, maxResults) => {
      this.requests.push(`history ${requested} from ${startAt}`);
      const issue = this.issues.get(requested);
      if (!issue || this.denied.has(requested)) return response(404, NOT_FOUND);
      const values = issue.history.slice(startAt, startAt + maxResults).map((entry, i) => ({
        id: String(50_000 + startAt + i),
        author: { accountId: entry.by ?? 'user-000000001', displayName: 'Secret Name', emailAddress: 'secret@example.com' },
        created: entry.at,
        items: entry.to === undefined
          ? [{ field: 'assignee', fieldId: 'assignee', from: null, fromString: null, to: '1', toString: 'Secret Name' }]
          : [{ field: 'status', fieldId: 'status', from: '1', fromString: entry.from, to: '2', toString: entry.to }],
      }));
      const total = issue.history.length;
      const usual = response(200, { startAt, maxResults, total, isLast: startAt + values.length >= total, values });
      return this.changelogAnswer?.(requested, startAt, usual) ?? usual;
    },
  };

  readonly sources: AuditSources = {
    loadIssue: (key, needs) => (needs.connected
      ? loadWithConnected(key, SITE_URL, this.jira, FAST)
      : loadIssue(key, SITE_URL, this.jira, FAST, needs)),
    loadPage: (pageId, versions) => loadPage(pageId, SITE_URL, {
      getVersions: async (requested, cursor) => {
        this.requests.push(`versions ${requested} from ${cursor ?? 'start'}`);
        const page = this.pages.get(requested);
        if (!page || this.denied.has(requested)) return response(404, { errors: [{ status: 404, title: 'Not Found' }] });
        const [from, size] = [Number(cursor ?? 0), 2];
        const usual = response(200, {
          results: page.versions.slice(from, from + size).map(({ number, at, body }) => ({
            number, createdAt: at, message: '', minorEdit: false, authorId: 'user-000000001',
            page: { id: requested, title: page.title, body: { atlas_doc_format: { representation: 'atlas_doc_format', value: JSON.stringify(body) } } },
          })),
          _links: { base: `${SITE_URL}/wiki`, ...(from + size < page.versions.length ? { next: `/wiki/api/v2/pages/${requested}/versions?cursor=${from + size}` } : {}) },
        });
        return this.versionsAnswer?.(requested, cursor, usual) ?? usual;
      },
      getPage: async (requested) => {
        this.requests.push(`page ${requested}`);
        const page = this.pages.get(requested);
        if (!page || this.denied.has(requested)) return response(404, { errors: [{ status: 404, title: 'Not Found' }] });
        const last = page.versions.at(-1)!;
        return response(200, {
          id: requested, status: page.status, title: page.title,
          version: { number: last.number, createdAt: last.at },
          body: { atlas_doc_format: { representation: 'atlas_doc_format', value: JSON.stringify(last.body) } },
        });
      },
    }, FAST, versions),
  };

  run(request: AuditRequest): Promise<AuditReport> {
    let tick = Date.UTC(2026, 11, 22, 16, 0, 0);
    return runAudit(request, this.sources, { now: () => (tick += 5), newId: () => 'audit-1' });
  }

  audit(issueKey: string, reference: RecordReference | null, check: CheckCode = 'C01'): Promise<AuditReport> {
    return this.run({ check, issueKey, reference });
  }
}

export const jira = (key: string): RecordReference => ({ kind: 'jira', key });
export const confluence = (pageId: string): RecordReference => ({ kind: 'confluence', pageId });
