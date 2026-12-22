// The examples of README.md, read from the file itself: what it tells people to expect must be what they get.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import type { CheckCode } from '../src/core/types';
import { CHECK_VIEW } from '../src/frontend/view';
import { APPROVER } from './support/cases';
import { code, confluence, doc, FakeSite, jira, lines, paragraph, table } from './support/site';

const readme = readFileSync(new URL('../README.md', import.meta.url), 'utf8').replaceAll('\r\n', '\n');
const after = (marker: string): string => readme.split(`<!-- ${marker} -->\n`)[1] ?? assert.fail(`README has no ${marker}`);
const sample = (name: string): string[] => /^```text\n([\s\S]*?)\n```/.exec(after(`sample: ${name}`))![1]!.split('\n');
const rows = (marker: string): string[][] => after(marker).split('\n\n')[0]!.split('\n')
  .map((row) => row.split('|').slice(1, -1).map((cell) => cell.trim())).filter((row) => !row[0]!.startsWith('---'));

const you = { type: 'mention', attrs: { id: APPROVER, text: '@Olmos Turaev', accessLevel: '' } };
const withMention = (line: string) => paragraph(...line.split('@you').flatMap((part, i) => (i ? [you, part] : [part])).filter((part) => part !== ''));
const paragraphs = (text: string[]) => text.map(withMention);
const NOW = '2026-12-23T10:00:00.000+0500';
const DONE = { status: { name: 'Done', statusCategory: { key: 'done' } }, statuscategorychangedate: NOW };

function siteOf(rules: string[], runs: string[][], operation: string[], fields: Record<string, unknown> = {}) {
  return new FakeSite()
    .issue('FIN-1', doc(...paragraphs(rules), table(...runs)), 'Rules for P-17')
    .issue('FIN-2', doc(...paragraphs(operation)), 'Payment OP-42', { ...DONE, attachment: [], updated: '2026-12-23T12:00:00.000+0500', ...fields })
    .history('FIN-2', { at: NOW, by: APPROVER, from: 'To Do', to: 'Done' });
}
const checkByOption = (option: string) => (Object.keys(CHECK_VIEW) as CheckCode[]).find((check) => CHECK_VIEW[check].option === option)!;
const change = (text: string[], line: string) => {
  const name = `${line.split(':')[0]}:`;
  assert.equal(text.filter((item) => item.startsWith(name)).length, 1, name);
  return text.map((item) => (item.startsWith(name) ? line : item));
};

test('22: the README example gives the five promised discrepancies', async () => {
  const site = siteOf(sample('rules'), rows('sample: runs'), sample('operation'));
  const [, ...expected] = rows('expected: before');
  assert.equal(expected.length, 5);
  for (const [option, needsKey, headline] of expected as [string, string, string][]) {
    const report = await site.audit('FIN-2', needsKey === 'yes' ? jira('FIN-1') : null, checkByOption(option));
    assert.equal(report.status, 'FINDING', `${option}: ${report.reasons.map((reason) => reason.message)}`);
    const [start, end] = headline.split('\u2026');
    assert.ok(end === undefined ? report.headline === start : report.headline.startsWith(start!) && report.headline.endsWith(end), report.headline);
  }
});

test('22: the README corrections remove all five', async () => {
  const [, ...expected] = rows('expected: after') as [string, string][];
  const quoted = expected.map(([correction]) => [...correction.matchAll(/`([^`]+)`/g)].map((match) => match[1]!));
  let operation = sample('operation');
  for (const line of [quoted[0]![0]!, 'Paid at: 2026-12-23T11:00+05:00', quoted[2]![0]!]) operation = change(operation, line);
  const attachment = quoted[4]!.map((filename, i) => ({ id: String(i), filename, size: 10 }));
  const site = siteOf(sample('rules'), [...rows('sample: runs'), quoted[3]!], operation, { attachment });
  for (const [i, check] of (['C01', 'C02', 'C03', 'C04', 'C05'] as const).entries()) {
    const report = await site.audit('FIN-2', check === 'C03' ? null : jira('FIN-1'), check);
    assert.deepEqual([report.status, report.headline], ['CLEAR', expected[i]![1]], check);
  }
});

test('22: the README currency and Confluence examples behave as described', async () => {
  const euro = await siteOf(sample('rules'), rows('sample: runs'), change(sample('operation'), 'Currency: EUR')).audit('FIN-2', jira('FIN-1'));
  assert.deepEqual([euro.status, euro.reasons.map((reason) => reason.code)], ['INSUFFICIENT_DATA', ['CURRENCY_MISMATCH']]);

  const site = siteOf(sample('rules'), rows('sample: runs'), sample('operation'));
  site.page('900', doc(...paragraphs(change(sample('rules'), 'Approved limit: 130000.00')), table(...rows('sample: runs'))));
  const report = await site.audit('FIN-2', confluence('900'));
  assert.deepEqual([report.status, report.evidence[1]!.product, report.evidence[1]!.version.number], ['CLEAR', 'confluence', 1]);
});

test('the example can be pasted as one paragraph or into a code block too', async () => {
  const typed = sample('rules').map((line) => line.replace('@you', APPROVER));
  for (const layout of [(text: string[]) => lines(...text), (text: string[]) => code(text.join('\n'))]) {
    const site = siteOf(sample('rules'), rows('sample: runs'), sample('operation'));
    site.issue('FIN-1', doc(layout(typed), table(...rows('sample: runs'))));
    for (const check of ['C01', 'C02', 'C04', 'C05'] as const) assert.equal((await site.audit('FIN-2', jira('FIN-1'), check)).status, 'FINDING', check);
  }
});

test('what the README says about formats is what the parser does', async () => {
  const table = readme.split('| Value | Accepted | Refused |\n')[1]!.split('\n\n')[0]!.split('\n').slice(1).map((row) => row.split('|').map((cell) => cell.trim()));
  const codes = (cell: string) => [...cell.matchAll(/`([^`]+)`/g)].map((match) => match[1]!);
  const { parseInstant, parseMoney, parseCurrency } = await import('../src/core/normalize');
  const [amount, currency, time] = [table[0]!, table[1]!, table[2]!];
  for (const value of codes(amount[2]!)) assert.ok(parseMoney(value, 'USD').ok, value);
  for (const value of codes(amount[3]!)) assert.ok(!parseMoney(value, 'USD').ok, value);
  for (const value of currency[2]!.split(';')[0]!.split(', ')) assert.ok(parseCurrency(value).ok, value);
  for (const value of codes(time[2]!)) assert.ok(parseInstant(value).ok, value);
});

test('22: the README example for the limit at the time of the payment behaves as described', async () => {
  const run = (raisedAt: string) => new FakeSite()
    .issue('FIN-6', doc(...paragraphs(sample('payment'))), undefined, { updated: '2026-12-23T12:00:00.000+0500' })
    .page('901', doc(...paragraphs(sample('budgetPage'))), 'Budget BRAVO', 'current', '2026-12-23T04:59:00.000Z')
    .page('901', doc(...paragraphs(change(sample('budgetPage'), 'Approved limit: 130000.00'))), 'Budget BRAVO', 'current', raisedAt)
    .audit('FIN-6', confluence('901'), 'C06');
  const late = await run('2026-12-23T05:01:00.000Z');
  assert.deepEqual([late.status, late.asOf!.today!.difference], ['FINDING', '-5000.00']);
  assert.ok(readme.includes(late.headline), late.headline);
  assert.equal((await run('2026-12-23T04:59:30.000Z')).status, 'CLEAR');
});

test('39: the README example for connected payments behaves as described', async () => {
  const pay = (id: string, amount: string) => doc(...paragraphs(change(change(sample('payment'), `Payment ID: ${id}`), `Amount: ${amount}`)));
  const updated = { updated: '2026-12-23T12:00:00.000+0500' };
  const report = await new FakeSite().issue('FIN-7', doc(...paragraphs(sample('budgetPage'))))
    .issue('FIN-8', pay('PAY-1', '70000.00'), undefined, updated).issue('FIN-9', pay('PAY-2', '55000.00'), undefined, updated)
    .link('FIN-8', 'FIN-9').audit('FIN-8', jira('FIN-7'), 'C07');
  assert.equal(report.status, 'FINDING');
  assert.ok(readme.includes(report.headline), report.headline);
});
