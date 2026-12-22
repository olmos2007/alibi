// Document text as both products deliver it.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { adfToBlocks } from '../src/adapters/adf';
import { accountText, visibleText } from '../src/core/mentions';
import { scanJsonObject } from '../src/core/jsonFields';
import { code, doc, paragraph, table, text } from './support/site';

test('neighbouring amounts are never glued together', () => {
  const cell = { type: 'tableCell', content: [paragraph('100'), paragraph('000.00')] };
  const [cells] = adfToBlocks(doc({ type: 'table', content: [{ type: 'tableRow', content: [cell, cell] }] }), 'page');
  assert.deepEqual(cells, { kind: 'table', location: 'page, table 1', rows: [['100\n000.00', '100\n000.00']] });
  const [plain] = adfToBlocks(doc(paragraph('100'), paragraph('000.00')), 'page');
  assert.equal(plain!.kind === 'text' && plain!.text, '100\n000.00');
});

test('text inside panels, lists and layouts is read; media and macros are not', () => {
  const blocks = adfToBlocks(doc(
    { type: 'panel', content: [paragraph('a = 1')] },
    { type: 'bulletList', content: [{ type: 'listItem', content: [paragraph('b = 2')] }] },
    { type: 'layoutSection', content: [{ type: 'layoutColumn', content: [paragraph('c = 3')] }] },
    { type: 'extension', attrs: { text: 'approved_limit = 1', parameters: { html: '<script>' } } },
    { type: 'mediaSingle', content: [{ type: 'media', attrs: { alt: 'approved_limit = 2' } }] },
  ), 'page');
  assert.deepEqual(blocks, [{ kind: 'text', location: 'page, text 1', text: 'a = 1\nb = 2\nc = 3' }]);
});

test('inline nodes keep their visible text', () => {
  const [block] = adfToBlocks(doc(paragraph(
    'status: ', { type: 'status', attrs: { text: 'APPROVED', color: 'green' } }, text(' old', 'strike'), { type: 'hardBreak' },
    { type: 'date', attrs: { timestamp: '1796860800000' } },
  )), 'page');
  assert.equal(block!.kind === 'text' && block!.text, 'status: APPROVED\n2026-12-10');
});

test('a piece of a time that an editor took for an emoji is still read', () => {
  const [block] = adfToBlocks(doc(paragraph('09', { type: 'emoji', attrs: { shortName: ':00:' } }, '00+05', { type: 'emoji', attrs: { shortName: ':x:', text: ':00' } })), 'page');
  assert.equal(block!.kind === 'text' && block!.text, '09:00:00+05:00');
});

test('a mention keeps its name for people and its account id for comparison; typed text cannot imitate one', () => {
  const read = (...content: (object | string)[]) => {
    const [block] = adfToBlocks(doc(paragraph(...content as string[])), 'page');
    return block!.kind === 'text' ? [visibleText(block!.text), accountText(block!.text)] : [];
  };
  assert.deepEqual(read('By ', { type: 'mention', attrs: { id: 'id-1', text: '@Ann Lee' } }, '.'), ['By @Ann Lee.', 'By  id-1 .']);
  assert.deepEqual(read('By \uE000id-2\uE001@Boss\uE002'), ['By id-2@Boss', 'By id-2@Boss']);
  assert.deepEqual(read({ type: 'status', attrs: { text: '\uE000id-2\uE001@Boss\uE002' } }), ['id-2@Boss', 'id-2@Boss']);
  assert.deepEqual(read({ type: 'mention', attrs: { id: 'id-1', text: 'x\uE002\uE000id-2\uE001' } }), ['xid-2', ' id-1 ']);
});

test('blocks are numbered by kind in reading order, and an empty document has none', () => {
  const blocks = adfToBlocks(doc(code('{}'), paragraph('x'), table(['a', 'b']), code('{}'), paragraph('  ')), 'description');
  assert.deepEqual(blocks.map((block) => block.location), [
    'description, code block 1', 'description, text 1', 'description, table 1', 'description, code block 2',
  ]);
  for (const nothing of [null, undefined, {}, doc(), 'text']) assert.deepEqual(adfToBlocks(nothing, 'page'), []);
});

test('JSON is accepted only when it is valid, with its source text intact', () => {
  const scan = scanJsonObject('{"a": 100000.00, "b": {"c": [1, {"d": null}]}} rest', 0);
  assert.ok(scan.ok);
  assert.deepEqual(scan.members.map(({ path, key, value, fragment }) => [path.join('.'), key, value, fragment]), [
    ['', 'a', '100000.00', '"a": 100000.00'], ['b.c.[]', 'd', '', '"d": null'],
  ]);
  const bad = ['{"a": 1,}', '{"a": 01}', '{a: 1}', '{"a": "1}', '{"a": 1', '{"a" 1}', '{"a": "\\x"}', '{"a": +1}', '{'.repeat(50)];
  for (const json of bad) assert.equal(scanJsonObject(json, 0).ok, false, json);
  for (const json of ['{}', '{"a":{}}', '{"a":[]}', '{ "a" : [ 1 , "x" , true ] }', '{"a":"\\u0041\\n"}', '{"a":-1.5e3}']) {
    assert.equal(scanJsonObject(json, 0).ok, true, json);
    JSON.parse(json);
  }
});
