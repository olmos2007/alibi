// Steps 06, 09, 12 and 15 on the panel itself: the real component, the real request check, the real audit.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readPanelRequest } from '../src/panel/request';
import { deliverySite, file, operationSite, paymentSite, releaseSite, run } from './support/cases';
import { budgetRecord, expenseRecord } from './support/records';
import { PanelHost, type Invocation } from './support/panelHost';
import { FakeSite, record, SITE_URL } from './support/site';

const newSite = () => new FakeSite()
  .issue('FIN-102', record(expenseRecord())).issue('FIN-101', record(budgetRecord()))
  .page('4128771', record(budgetRecord({ approvedLimit: '130000.00' })));

/** What src/index.ts does, with the fake site in place of the live one. */
const resolver = (site: FakeSite, issueKey: string) => async ({ payload }: Invocation) => {
  const asked = readPanelRequest(payload, { extension: { issue: { key: issueKey } } }, SITE_URL);
  return asked.ok ? { ok: true, report: await site.run(asked.value) } : asked;
};
const open = (site: FakeSite, issueKey = 'FIN-102') => PanelHost.open(issueKey, resolver(site, issueKey));

test('06: each issue shows its own key, and nothing is claimed before a run', async () => {
  for (const key of ['FIN-102', 'OPS-8']) {
    const panel = await open(newSite(), key);
    assert.match(panel.text(), new RegExp(`stated in ${key} with`));
    assert.equal(panel.all('SectionMessage').length, 0);
    assert.equal(panel.button('Run Evidence Audit').props.isDisabled, true);
    assert.deepEqual(panel.invocations, []);
  }
});

test('09: a run shows the result, both amounts and links to both records', async () => {
  const panel = await open(newSite());
  await panel.type('FIN-101');
  await panel.click('Run Evidence Audit');
  const shown = panel.text();
  for (const expected of ['Spending is 25,000.00 USD (25%) over the approved limit.', 'Discrepancy found', '125,000.00 USD', '100,000.00 USD', '"spentTotal": "125000.00"']) {
    assert.ok(shown.includes(expected), expected);
  }
  assert.deepEqual(panel.all('Link').map((link) => link.props.href), [`${SITE_URL}/browse/FIN-102`, `${SITE_URL}/browse/FIN-101`]);
});

test('09: after the expense is corrected, running again removes the warning', async () => {
  const site = newSite();
  const panel = await open(site);
  await panel.type('FIN-101');
  await panel.click('Run Evidence Audit');
  site.issue('FIN-102', record(expenseRecord({ spentTotal: '100000.00' })));
  await panel.click('Run again');
  assert.match(panel.text(), /Spending equals the approved limit/);
  assert.doesNotMatch(panel.text(), /Discrepancy found|25,000/);
});

test('09: an old result disappears as soon as a new run starts or the source changes', async () => {
  const site = newSite();
  const live = resolver(site, 'FIN-102');
  let release = () => {};
  const gates = [Promise.resolve(), new Promise<void>((resolve) => { release = resolve; })];
  const panel = await PanelHost.open('FIN-102', async (call) => {
    await gates.shift();
    return live(call);
  });
  await panel.type('FIN-101');
  await panel.click('Run Evidence Audit');
  assert.match(panel.text(), /Discrepancy found/);
  await panel.click('Run again');
  assert.doesNotMatch(panel.text(), /Discrepancy found|125,000/);
  release();
  await panel.settle();
  assert.match(panel.text(), /Discrepancy found/);
  await panel.type('FIN-10');
  assert.doesNotMatch(panel.text(), /Discrepancy found|125,000/);
});

test('09: a late answer to an earlier run is ignored', async () => {
  const live = resolver(newSite(), 'FIN-102');
  let finishFirst = () => {};
  const first = new Promise<void>((resolve) => { finishFirst = resolve; });
  let calls = 0;
  const panel = await PanelHost.open('FIN-102', async (call) => {
    calls += 1;
    if (calls === 1) await first;
    return live(call);
  });
  await panel.type('FIN-101');
  await panel.click('Run Evidence Audit');
  await panel.choose('confluence');
  await panel.type('4128771');
  await panel.click('Run Evidence Audit');
  assert.match(panel.text(), /within the approved limit, with 5,000.00 USD left/);
  finishFirst();
  await panel.settle();
  assert.match(panel.text(), /within the approved limit/);
  assert.doesNotMatch(panel.text(), /Discrepancy found/);
});

test('12: a closed record shows neither amounts nor names', async () => {
  const site = newSite().issue('FIN-101', record(budgetRecord()), 'Secret budget');
  site.denied.add('FIN-101');
  const panel = await open(site);
  await panel.type('FIN-101');
  await panel.click('Run Evidence Audit');
  assert.match(panel.text(), /Check not completed/);
  assert.match(panel.text(), /The selected budget record is not available\. It may not exist, or you may not have permission/);
  assert.doesNotMatch(panel.text(), /Secret|100,000|125,000|No discrepancy/);
  assert.equal(panel.all('Link').length, 0);
});

test('a wrong reference or a failed call is reported without a result', async () => {
  const wrong = await open(newSite());
  await wrong.type('not a key');
  await wrong.click('Run Evidence Audit');
  assert.match(wrong.text(), /Enter an issue key such as FIN-101/);
  assert.equal(wrong.all('SectionMessage').length, 0);

  const failing = await PanelHost.open('FIN-102', async () => { throw new Error('timeout'); });
  await failing.type('FIN-101');
  await failing.click('Run Evidence Audit');
  assert.match(failing.text(), /The check did not run\. Nothing was compared/);
  assert.equal(failing.button('Run Evidence Audit').props.isLoading, false);
});

test('details name the rule, its version and the limits of the check', async () => {
  const panel = await open(newSite());
  await panel.type('FIN-101');
  await panel.click('Run Evidence Audit');
  assert.doesNotMatch(panel.text(), /version 1\.0\.0/);
  await panel.click('Show details');
  assert.match(panel.text(), /rule C01, version 1\.0\.0/);
  assert.match(panel.text(), /with what authority, is not checked here/);
});

test('16-19: every check runs from the panel and says what it compares', async () => {
  const cases = [
    { site: paymentSite({ paid_at: '2026-12-15T09:00:00+05:00' }), key: 'PAY-7', check: 'Payment before approval', kind: 'jira', reference: 'PAY-1',
      expected: ['1 h before the required approval', 'In Review \u2192 Approved', '15 Dec 2026, 05:00:00 UTC'] },
    { site: releaseSite([run('FAILED', '2026-12-15T17:00:00+05:00')]), key: 'REL-3', check: 'Closed with a failed test', kind: 'confluence', reference: '900',
      expected: ['last attempt of its required test had failed', 'Issue closed', 'FAILED'] },
    { site: deliverySite([file('photo.jpg')]), key: 'PAY-8', check: 'Missing required document', kind: 'confluence', reference: '901',
      expected: ['2 of 2 required documents are not attached', 'Missing document', 'Acceptance act', 'Invoice', 'photo.jpg'] },
  ];
  for (const { site, key, check, kind, reference, expected } of cases) {
    const panel = await open(site, key);
    await panel.check(check);
    await panel.choose(kind);
    await panel.type(reference);
    await panel.click('Run Evidence Audit');
    for (const words of [...expected, 'Discrepancy found']) assert.ok(panel.text().includes(words), `${check}: ${words}\n${panel.text()}`);
    assert.equal(panel.all('Link').length, panel.all('Code').length, 'every quotation has its link');
  }
});

test('17: the chronology of one issue needs no reference record', async () => {
  const panel = await open(operationSite({ completed_at: '2026-12-15T07:00:00+05:00' }), 'OPS-5');
  await panel.check('Completion before start');
  assert.match(panel.text(), /Leave this empty if the issue itself states the completion/);
  await panel.click('Run Evidence Audit');
  assert.match(panel.text(), /recorded as completed 2 h before it started/);

  // A record that is named after all is the one that counts.
  await panel.type('ACT-1');
  await panel.click('Run Evidence Audit');
  assert.match(panel.text(), /The selected completion record is not available/);
  await panel.choose('confluence');
  assert.equal(panel.all('Textfield')[0]!.props.value, '', 'an issue key is no page');
});

test('09: another check clears the result but keeps the record, except where the record is optional', async () => {
  const panel = await open(newSite());
  await panel.type('FIN-101');
  await panel.click('Run Evidence Audit');
  await panel.check('Payment before approval');
  assert.doesNotMatch(panel.text(), /Discrepancy found|125,000/);
  const entered = () => panel.all('Textfield')[0]!.props.value;
  assert.equal(entered(), 'FIN-101');
  await panel.check('Completion before start');
  assert.equal(entered(), '', 'the budget is not taken for a completion record');
  assert.equal(panel.button('Run Evidence Audit').props.isDisabled, false);
  await panel.type('ACT-1');
  await panel.check('Closed with a failed test');
  assert.equal(entered(), 'FIN-101');
  await panel.choose('confluence');
  assert.equal(entered(), '');
  assert.equal(panel.button('Run Evidence Audit').props.isDisabled, true);
});

test('29-31: a result can be challenged in the panel, and the simulation goes away with a new run', async () => {
  const budget = (limit: string) => record(budgetRecord({ approvedLimit: limit, approvedAt: '2026-12-10T09:00:00+05:00' }));
  const site = new FakeSite()
    .issue('PAY-9', record({ project: 'P-17', period: '2026-12', limitId: 'B-17', currency: 'USD', payment_id: 'PAY-9', amount: '125000.00', paid_at: '2026-12-15T10:00:00+05:00' }))
    .page('900', budget('100000.00'), 'Budget', 'current', '2026-12-15T04:00:00.000Z')
    .page('900', budget('130000.00'), 'Budget', 'current', '2026-12-15T05:01:00.000Z');
  const panel = await open(site, 'PAY-9');
  await panel.check('Payment over the limit in force at that time');
  assert.equal(panel.all('RadioGroup').length, 0, 'only a page keeps its versions');
  await panel.type('900');
  await panel.click('Run Evidence Audit');
  for (const words of ['25,000.00 USD (25%) over the limit in force', 'When it was paid: version 1', 'Today: version 2', '5,000.00 left', 'In force at the payment']) assert.ok(panel.text().includes(words), words);
  assert.deepEqual(panel.invocations.at(-1)!.payload, { check: 'C06', referenceKind: 'confluence', reference: '900' });

  await panel.click('Challenge this result');
  const [, moment, leftOut] = panel.all('Select');
  const pick = async (select: typeof moment, label: string) => {
    select!.props.onChange(select!.props.options.find((option: { label: string }) => option.label === label));
    await panel.settle();
  };
  await pick(leftOut, 'Version 1');
  assert.match(panel.text(), /Without version 1, the limit in force would not be known/);
  await pick(leftOut, 'Nothing');
  await pick(moment, 'Right after version 2 was published');
  assert.match(panel.text(), /would be within the limit, with 5,000\.00 USD left, decided by version 2/);
  assert.match(panel.text(), /25,000\.00 USD \(25%\) over the limit in force/, 'the real result stays in place');
  assert.equal(panel.invocations.length, 1, 'a simulation asks for nothing');
  await panel.click('Run again');
  assert.doesNotMatch(panel.text(), /Simulation/);
});
