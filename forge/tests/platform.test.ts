// The entry points of manifest.yml with the real @forge/api and @forge/resolver. Only the platform's own fetch is
// replaced, so these tests see the exact requests that would reach Jira and Confluence.
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { afterEach, test } from 'node:test';
import type { PanelAnswer } from '../src/panel/request';
import { APPROVER, LATER, payment } from './support/cases';
import { budgetRecord, expenseRecord } from './support/records';
import { record, SITE_URL } from './support/site';

interface Sent {
  args: { type: string; provider: string; remote: string };
  path: string;
  init: { method?: string; body?: unknown; headers?: Record<string, string> } | undefined;
}

let sent: Sent[] = [];
let answers: Record<string, unknown> = {};
const logged: string[] = [];
const consoleLog = console.log;

Object.assign(globalThis, {
  __forge_fetch__: async (args: Sent['args'], path: string, init: Sent['init']) => {
    sent.push({ args, path, init });
    const body = answers[path.split('?')[0]!];
    if (body === 'consent') return new Response('', { status: 401, headers: { 'forge-proxy-error': 'NEEDS_AUTHENTICATION_ERR' } });
    return body === undefined ? new Response('{}', { status: 404 }) : new Response(JSON.stringify(body), { status: 200 });
  },
});

const { panel, runAuditAction } = await import('../src/index');
type Handler = (request: object, runtime: object) => Promise<PanelAnswer>;
const press = (payload: object, key = 'FIN-102', siteUrl: string | undefined = SITE_URL) => (panel as unknown as Handler)(
  { call: { functionKey: 'runAudit', payload }, context: { siteUrl, extension: { type: 'jira:issuePanel', issue: { key } } } },
  { principal: { accountId: APPROVER } },
);
const listen = () => { console.log = (line: unknown) => void logged.push(String(line)); };
const issue = (key: string, description: object) => ({ id: key.replace(/\D+/, '10'), key, fields: { summary: `Secret ${key}`, description, updated: LATER } });
const page = (id: string, body: object) => ({
  id, status: 'current', title: 'Secret page', version: { number: 3, createdAt: LATER },
  body: { atlas_doc_format: { representation: 'atlas_doc_format', value: JSON.stringify(body) } },
});

afterEach(() => {
  console.log = consoleLog;
  sent = [];
  answers = {};
  logged.length = 0;
});

test('07, 10: the panel reads the issue and the page as the current user and only reads', async () => {
  answers = {
    '/rest/api/3/issue/FIN-102': issue('FIN-102', record(expenseRecord())),
    '/wiki/api/v2/pages/4128771': page('4128771', record(budgetRecord())),
  };
  listen();
  const answer = await press({ check: 'C01', referenceKind: 'confluence', reference: `${SITE_URL}/wiki/spaces/FIN/pages/4128771/Budget` });
  assert.ok(answer.ok);
  assert.deepEqual([answer.report.status, answer.report.comparison?.difference, answer.report.evidence[1]!.version.number], ['FINDING', '25000.00', 3]);
  assert.deepEqual(sent.map(({ args, path }) => [args.provider, args.remote, path]), [
    ['user', 'jira', '/rest/api/3/issue/FIN-102?fields=summary%2Cdescription%2Cupdated'],
    ['user', 'confluence', '/wiki/api/v2/pages/4128771?body-format=atlas_doc_format'],
  ]);
  assert.ok(sent.every(({ init }) => (init?.method ?? 'GET') === 'GET' && init?.body === undefined));
});

test('16: the history of the issue is asked for in pages', async () => {
  answers = {
    '/rest/api/3/issue/PAY-7': issue('PAY-7', payment()),
    '/rest/api/3/issue/PAY-7/changelog': { total: 1, isLast: true, values: [{
      id: '1', author: { accountId: APPROVER }, created: '2026-12-15T10:00:00.000+0500',
      items: [{ field: 'status', fieldId: 'status', fromString: 'In Review', toString: 'Approved' }],
    }] },
  };
  listen();
  const answer = await press({ check: 'C02', referenceKind: 'jira', reference: 'PAY-1' }, 'PAY-7');
  assert.deepEqual([answer.ok && answer.report.status], ['UNAVAILABLE'], 'the policy does not exist');
  assert.deepEqual(sent.map(({ path }) => path), [
    '/rest/api/3/issue/PAY-7?fields=summary%2Cdescription%2Cupdated',
    '/rest/api/3/issue/PAY-7/changelog?startAt=0&maxResults=100',
    '/rest/api/3/issue/PAY-1?fields=summary%2Cdescription%2Cupdated',
  ]);
});

test('39: connected payments are read as the current user, by the ids that Jira lists', async () => {
  const linked = (id: string, amount: string) => record({ project: 'P-17', period: '2026-12', limitId: 'B-17', currency: 'USD', payment_id: id, amount, paid_at: '2026-12-15T10:00:00+05:00' });
  const first = issue('PAY-7', linked('A', '70000.00'));
  answers = {
    '/rest/api/3/issue/PAY-7': { ...first, fields: { ...first.fields, issuelinks: [{ id: '1', outwardIssue: { id: '108', key: 'PAY-8' } }], subtasks: [] } },
    '/rest/api/3/issue/108': issue('PAY-8', linked('B', '55000.00')),
    '/rest/api/3/issue/FIN-101': issue('FIN-101', record(budgetRecord())),
  };
  listen();
  const answer = await press({ check: 'C07', referenceKind: 'jira', reference: 'FIN-101' }, 'PAY-7');
  assert.ok(answer.ok);
  assert.deepEqual([answer.report.status, answer.report.comparison?.spent], ['FINDING', '125000.00']);
  assert.deepEqual(sent.map(({ path }) => path).sort(), [
    '/rest/api/3/issue/108?fields=summary%2Cdescription%2Cupdated',
    '/rest/api/3/issue/FIN-101?fields=summary%2Cdescription%2Cupdated',
    '/rest/api/3/issue/PAY-7?fields=summary%2Cdescription%2Cupdated%2Cissuelinks%2Csubtasks',
  ]);
  assert.ok(sent.every(({ args, init }) => args.provider === 'user' && (init?.method ?? 'GET') === 'GET'));
});

test('13: the action learns the address of the site and gives links that work', async () => {
  answers = {
    '/rest/api/3/serverInfo': { baseUrl: `${SITE_URL}/` },
    '/rest/api/3/issue/FIN-102': issue('FIN-102', record(expenseRecord())),
    '/rest/api/3/issue/FIN-101': issue('FIN-101', record(budgetRecord())),
  };
  listen();
  const answer = await runAuditAction({ referenceIssueKey: 'FIN-101', context: { jira: { issueKey: 'FIN-102' } } });
  assert.deepEqual([answer.status, answer.sources?.map((source) => source.url)], ['FINDING', [`${SITE_URL}/browse/FIN-102`, `${SITE_URL}/browse/FIN-101`]]);
  assert.ok(sent.every(({ args }) => args.provider === 'user'));
  assert.doesNotMatch(JSON.stringify(answer), /Secret/);
});

test('20: a missing consent leaves both entry points, so that Forge can ask for it', async () => {
  answers = { '/rest/api/3/issue/FIN-102': 'consent', '/rest/api/3/serverInfo': 'consent' };
  await assert.rejects(press({ check: 'C01', referenceKind: 'jira', reference: 'FIN-101' }), { name: 'NEEDS_AUTHENTICATION_ERR' });
  for (const issueKey of ['FIN-102', `${SITE_URL}/browse/FIN-102`]) {
    await assert.rejects(runAuditAction({ issueKey, referenceIssueKey: 'FIN-101' }), { name: 'NEEDS_AUTHENTICATION_ERR' }, issueKey);
  }
});

test('20: the function log names the check and its duration, never a record', async () => {
  answers = {
    '/rest/api/3/issue/FIN-102': issue('FIN-102', record(expenseRecord())),
    '/rest/api/3/issue/FIN-101': issue('FIN-101', record(budgetRecord())),
  };
  listen();
  await press({ check: 'C01', referenceKind: 'jira', reference: 'FIN-101' });
  assert.equal(logged.length, 1);
  assert.deepEqual(Object.keys(JSON.parse(logged[0]!)), ['event', 'auditId', 'rule', 'mode', 'status', 'codes', 'loadMs', 'evaluateMs']);
  assert.doesNotMatch(logged[0]!, /FIN-|Secret|P-17|125000|100000|example\.atlassian/);
});

test('12: nothing in the app can act as the app instead of the user', () => {
  const sources = readdirSync(new URL('../src/', import.meta.url), { recursive: true, encoding: 'utf8' })
    .filter((name) => /\.tsx?$/.test(name))
    .map((name) => [name.replaceAll('\\', '/'), readFileSync(new URL(`../src/${name}`, import.meta.url), 'utf8').replace(/\/\/.*$/gm, '')] as const);
  assert.ok(sources.length > 20);
  assert.deepEqual(sources.filter(([, code]) => /asApp|storage|fetch\(['"`]http/.test(code)).map(([name]) => name), []);
  assert.deepEqual(sources.filter(([, code]) => code.includes("'@forge/api'")).map(([name]) => name), ['forge/clients.ts']);
});
