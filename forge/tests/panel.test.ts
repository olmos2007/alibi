// Steps 06, 09 and 21: what the panel asks for and what it shows.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parseIssueKey, parsePageId } from '../src/core/reference';
import { CHECK_VIEW, evidenceValue, formatMoment, sourceLine, STATUS_VIEW } from '../src/frontend/view';
import { readPanelRequest } from '../src/panel/request';
import { CHECKS } from '../src/rules/catalog';
import { budgetRecord, expenseRecord } from './support/records';
import { FakeSite, jira, record, SITE_URL } from './support/site';

const context = (key?: string) => ({ siteUrl: SITE_URL, extension: { issue: { key } } });

test('06: the issue comes from the platform context, never from the page', () => {
  const payload = { check: 'C01', referenceKind: 'jira', reference: 'fin-101', issueKey: 'HACK-1' };
  for (const key of ['FIN-102', 'OPS-8']) {
    assert.deepEqual(readPanelRequest(payload, context(key), SITE_URL), {
      ok: true, value: { check: 'C01', issueKey: key, reference: { kind: 'jira', key: 'FIN-101' } },
    });
  }
  assert.equal(readPanelRequest(payload, context(undefined), SITE_URL).ok, false);
});

test('16-19: only listed checks run, and only C03 may do without a reference record', () => {
  const read = (payload: object) => readPanelRequest(payload, context('OPS-8'), SITE_URL);
  for (const check of ['C06', 'toString', '', undefined, 1]) assert.equal(read({ check, reference: 'FIN-101' }).ok, false, String(check));
  for (const check of ['C01', 'C02', 'C04', 'C05']) assert.equal(read({ check, referenceKind: 'jira', reference: ' ' }).ok, false, check);
  assert.deepEqual(read({ check: 'C03', referenceKind: 'confluence', reference: '' }), { ok: true, value: { check: 'C03', issueKey: 'OPS-8', reference: null } });
  assert.deepEqual(Object.keys(CHECK_VIEW), Object.keys(CHECKS));
});

test('a record can be named by its key, its id or a link from this site', () => {
  const issue = (input: string) => parseIssueKey(input, SITE_URL);
  const page = (input: string) => parsePageId(input, SITE_URL);
  assert.deepEqual(issue(' fin-101 '), { ok: true, value: 'FIN-101' });
  assert.deepEqual(issue(`${SITE_URL}/browse/FIN-101?focusedCommentId=1`), { ok: true, value: 'FIN-101' });
  assert.deepEqual(issue(`${SITE_URL}/jira/software/projects/FIN/boards/1?selectedIssue=FIN-101`), { ok: true, value: 'FIN-101' });
  assert.deepEqual(issue(`${SITE_URL}/jira/software/c/projects/FIN/issues/FIN-101/`), { ok: true, value: 'FIN-101' });
  assert.deepEqual(issue(`${SITE_URL}/jira/servicedesk/projects/FIN/queues/custom/7/FIN-101`), { ok: true, value: 'FIN-101' });
  assert.deepEqual(page('4128771'), { ok: true, value: '4128771' });
  assert.deepEqual(page(`${SITE_URL}/wiki/spaces/FIN/pages/4128771/Approved+budget`), { ok: true, value: '4128771' });
  assert.deepEqual(page(`${SITE_URL}/wiki/spaces/FIN/pages/edit-v2/4128771`), { ok: true, value: '4128771' });
  assert.deepEqual(page(`${SITE_URL}/wiki/pages/viewpage.action?pageId=4128771`), { ok: true, value: '4128771' });
});

test('the short link of a page holds its id', () => {
  /** The way Confluence builds it, written the other way round on purpose. */
  const shortLink = (id: bigint) => {
    const bytes = Buffer.alloc(8);
    bytes.writeBigUInt64LE(id);
    return `${SITE_URL}/wiki/x/${bytes.toString('base64').replace(/A*=*$/, '').replaceAll('/', '-').replaceAll('+', '_')}`;
  };
  assert.equal(shortLink(983042n), `${SITE_URL}/wiki/x/AgAP`);
  for (const id of [1n, 65536n, 983042n, 4128771n, 4294967295n, 1234567890123n, 9007199254740993n]) {
    assert.deepEqual(parsePageId(shortLink(id), SITE_URL), { ok: true, value: String(id) });
  }
});

test('links to other sites and malformed references are refused', () => {
  for (const input of ['https://evil.example/browse/FIN-101', 'https://example.atlassian.net.evil.example/browse/FIN-101', 'FIN', 'FIN-0', '../FIN-1', 'FIN-1/../../x', '', SITE_URL, `${SITE_URL}/jira/software/projects/FIN/boards/1`]) {
    assert.equal(parseIssueKey(input, SITE_URL).ok, false, input);
  }
  for (const input of ['https://evil.example/wiki/spaces/X/pages/1/T', 'https://evil.example/wiki/x/AgAP', `${SITE_URL}/wiki/x/`, `${SITE_URL}/wiki/x/AAAA`, `${SITE_URL}/wiki/x/AgAPAgAPAgAPAgAP`, '12a', '-1', '1?x=2', '']) {
    assert.equal(parsePageId(input, SITE_URL).ok, false, input);
  }
});

test('only CLEAR looks like a pass, and every status has its own words', () => {
  const passes = Object.entries(STATUS_VIEW).filter(([, view]) => view.lozenge === 'success' || view.message === 'success');
  assert.deepEqual(passes.map(([status]) => status), ['CLEAR']);
  assert.equal(new Set(Object.values(STATUS_VIEW).map((view) => view.label)).size, 4);
});

test('02: evidence is shown with its amount, source and time', async () => {
  const site = new FakeSite().issue('FIN-102', record(expenseRecord())).issue('FIN-101', record(budgetRecord()));
  const report = await site.audit('FIN-102', jira('FIN-101'));
  assert.equal(evidenceValue(report.evidence[0]!, report), '125,000.00 USD');
  assert.equal(sourceLine(report.evidence[0]!), 'FIN-102, updated 18 Dec 2026, 07:00 UTC');
  assert.equal(formatMoment(null), '');
  assert.equal(formatMoment('not a date'), '');
});
