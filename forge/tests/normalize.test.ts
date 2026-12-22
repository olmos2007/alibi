// Step 03: money without floats and time without assumptions.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { formatMinor, groupThousands, parseInstant, parseMoney, percentOf } from '../src/core/normalize';

const minor = (raw: string, currency = 'USD') => {
  const parsed = parseMoney(raw, currency);
  return parsed.ok ? parsed.value.minor : parsed.code;
};
const utc = (raw: string) => {
  const parsed = parseInstant(raw);
  return parsed.ok ? parsed.value.utc : parsed.code;
};

test('money is read digit by digit', () => {
  assert.equal(minor('100000.01'), 10000001n);
  assert.equal(minor('100,000.01'), 10000001n);
  assert.equal(minor('0'), 0n);
  // As floating point numbers these two are equal.
  assert.ok(90071992547409.93 === 90071992547409.94);
  assert.equal(minor('90071992547409.93')! < minor('90071992547409.94')!, true);
  assert.equal(minor('500', 'JPY'), 500n);
  assert.equal(minor('500.00', 'JPY'), 'UNSUPPORTED_FORMAT');
});

test('amounts with two possible meanings are refused', () => {
  for (const raw of ['100,000', '100000.5', '100000.001', '100 000,01', '1e5', '$100', '100 USD', '007.00', '1,00,000.00', 'NaN', '', '.50', '5.']) {
    assert.equal(minor(raw), 'UNSUPPORTED_FORMAT', raw);
  }
  assert.equal(minor('-5.00'), 'NEGATIVE_AMOUNT');
  assert.equal(minor('5.00', 'XYZ'), 'UNSUPPORTED_CURRENCY');
});

test('amounts are written back exactly', () => {
  assert.deepEqual([1n, 100n, 12500000n, -250n].map((value) => formatMinor(value, 'USD')), ['0.01', '1.00', '125000.00', '-2.50']);
  assert.deepEqual(['1234567.89', '-1234.50', '999', '1000'].map(groupThousands), ['1,234,567.89', '-1,234.50', '999', '1,000']);
});

test('percentages are rounded half up and never shown as zero', () => {
  assert.deepEqual(
    [percentOf(1n, 4n), percentOf(1n, 3n), percentOf(2n, 3n), percentOf(5n, 100000n), percentOf(1n, 10000000n), percentOf(3n, 1n)],
    ['25', '33.33', '66.67', '0.01', '<0.01', '300'],
  );
});

test('two notations of one moment are equal and the original offset is kept', () => {
  assert.equal(utc('2026-12-18T09:00:00+05:00'), utc('2026-12-18T04:00:00Z'));
  assert.equal(utc('2026-12-18T12:00:00.000+0500'), '2026-12-18T07:00:00.000Z');
  const parsed = parseInstant('2026-12-18T09:00:00+05:00');
  assert.equal(parsed.ok && parsed.value.offsetMinutes, 300);
});

test('a time that is not a definite moment is refused', () => {
  for (const raw of ['2026-12-18T12:00:00', '2026-12-18T12:00:00-00:00']) assert.equal(utc(raw), 'UNKNOWN_OFFSET', raw);
  for (const raw of ['2026-02-30T00:00:00Z', '2026-12-18T24:00:00Z', '2026-12-18', '18.12.2026 12:00', '2026-12-18T12:00:00+15:00', '0026-12-18T12:00:00Z']) {
    assert.equal(utc(raw), 'UNSUPPORTED_FORMAT', raw);
  }
});
