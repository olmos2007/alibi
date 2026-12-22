// Turns text written in a record into comparable values, or says why it cannot.
// Money is parsed digit by digit into whole minor units; it never passes through a float.

import { accountText } from './mentions';

export type NormalizeError =
  | 'UNSUPPORTED_FORMAT'
  | 'UNKNOWN_OFFSET'
  | 'NEGATIVE_AMOUNT'
  | 'UNSUPPORTED_CURRENCY';

export type Normalized<T> = { ok: true; value: T } | { ok: false; code: NormalizeError };

const ok = <T>(value: T): Normalized<T> => ({ ok: true, value });
const fail = <T>(code: NormalizeError): Normalized<T> => ({ ok: false, code });

// --- money ---

/** Digits after the decimal point (ISO 4217). A currency that is not listed is refused, not guessed. */
const MINOR_DIGITS: Readonly<Record<string, number>> = { USD: 2, EUR: 2, GBP: 2, UZS: 2, KZT: 2, RUB: 2, JPY: 0 };

export interface Money {
  currency: string;
  /** Whole minor units: cents for USD. */
  minor: bigint;
}

export function parseCurrency(raw: string): Normalized<string> {
  const code = raw.trim().toUpperCase();
  if (!/^[A-Z]{3}$/.test(code)) return fail('UNSUPPORTED_FORMAT');
  return Object.hasOwn(MINOR_DIGITS, code) ? ok(code) : fail('UNSUPPORTED_CURRENCY');
}

/**
 * Accepts `100000`, `100000.01` and `100,000.01`. Everything a reader could take in two ways is refused:
 * `100,000` (thousands or a decimal comma?), `100000.5` (a lost digit?), `100 000,01`, `1e5`, `$100`.
 */
export function parseMoney(raw: string, currency: string): Normalized<Money> {
  const text = raw.trim();
  if (!Object.hasOwn(MINOR_DIGITS, currency)) return fail('UNSUPPORTED_CURRENCY');
  const digits = MINOR_DIGITS[currency]!;
  if (/^[-\u2212]\s*\d/.test(text)) return fail('NEGATIVE_AMOUNT');
  const fraction = digits === 0 ? '' : `(?:\\.(\\d{${digits}}))`;
  const plain = new RegExp(`^(0|[1-9]\\d{0,14})${fraction && `${fraction}?`}$`).exec(text);
  const grouped = fraction ? new RegExp(`^([1-9]\\d{0,2}(?:,\\d{3}){1,4})${fraction}$`).exec(text) : null;
  const parts = plain ?? grouped;
  if (!parts) return fail('UNSUPPORTED_FORMAT');
  const whole = parts[1]!.replaceAll(',', '');
  return ok({ currency, minor: BigInt(whole + (parts[2] ?? '0'.repeat(digits))) });
}

/** `12500000n` USD -> `125000.00`. */
export function formatMinor(minor: bigint, currency: string): string {
  const digits = MINOR_DIGITS[currency] ?? 0;
  const sign = minor < 0n ? '-' : '';
  const text = (minor < 0n ? -minor : minor).toString().padStart(digits + 1, '0');
  return digits === 0 ? sign + text : `${sign}${text.slice(0, -digits)}.${text.slice(-digits)}`;
}

/** `125000.00` -> `125,000.00`, for people. */
export function groupThousands(amount: string): string {
  const [whole = '', fraction] = amount.split('.');
  const grouped = whole.replace(/\B(?=(?:\d{3})+$)/g, ',');
  return fraction === undefined ? grouped : `${grouped}.${fraction}`;
}

/** `part` as a percentage of `whole` with at most two decimals, rounded half up. Both must be positive. */
export function percentOf(part: bigint, whole: bigint): string {
  const hundredths = (part * 20000n + whole) / (whole * 2n);
  if (hundredths === 0n) return '<0.01';
  const fraction = (hundredths % 100n).toString().padStart(2, '0').replace(/0+$/, '');
  return fraction ? `${hundredths / 100n}.${fraction}` : `${hundredths / 100n}`;
}

// --- time ---

export interface Instant {
  /** Milliseconds since the epoch: the only value used in comparisons. */
  utcMs: number;
  utc: string;
  /** The offset as written, in minutes, kept so that the original can be shown. */
  offsetMinutes: number;
  /** How finely it was written: 09:00 names a whole minute, 09:00:00 a second. */
  precisionMs: number;
}

const ISO_INSTANT =
  /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?(?:(Z)|([+-])(\d{2}):?(\d{2}))?$/;

/** ISO 8601 with a stated offset. A time without one is not a point in time, so it is refused. */
export function parseInstant(raw: string): Normalized<Instant> {
  const m = ISO_INSTANT.exec(raw.trim());
  if (!m) return fail('UNSUPPORTED_FORMAT');
  const [year, month, day, hour, minute, second] = [m[1], m[2], m[3], m[4], m[5], m[6] ?? '0'].map(Number) as [
    number, number, number, number, number, number,
  ];
  const local = Date.UTC(year, month - 1, day, hour, minute, second, Number((m[7] ?? '').padEnd(3, '0')));
  const check = new Date(local);
  const real =
    check.getUTCFullYear() === year && check.getUTCMonth() === month - 1 && check.getUTCDate() === day &&
    check.getUTCHours() === hour && check.getUTCMinutes() === minute && check.getUTCSeconds() === second;
  if (!real) return fail('UNSUPPORTED_FORMAT');

  let offsetMinutes = 0;
  if (!m[8]) {
    // RFC 3339 reserves -00:00 for "the local offset is unknown".
    if (!m[9] || (m[9] === '-' && m[10] === '00' && m[11] === '00')) return fail('UNKNOWN_OFFSET');
    const size = Number(m[10]) * 60 + Number(m[11]);
    if (Number(m[11]) > 59 || size > 14 * 60) return fail('UNSUPPORTED_FORMAT');
    offsetMinutes = m[9] === '-' ? -size : size;
  }
  const utcMs = local - offsetMinutes * 60_000;
  const precisionMs = m[7] ? 10 ** (3 - m[7].length) : m[6] ? 1_000 : 60_000;
  return ok({ utcMs, utc: new Date(utcMs).toISOString(), offsetMinutes, precisionMs });
}

const UNIT_MS: Readonly<Record<string, number>> = { S: 1_000, SEC: 1_000, MIN: 60_000, H: 3_600_000 };

/** The stated accuracy of a time: `30 s`, `2 min`, `1 h` or `PT2M`. `2` and `2 m` are refused: minutes or months? */
export function parseAccuracy(raw: string): Normalized<number> {
  const text = raw.trim().replace(/^(?:\u00b1|\+\/-)\s*/, '');
  const plain = /^(\d{1,5})\s*(s|sec|min|h)$/i.exec(text);
  const iso = /^PT(\d{1,5})([SMH])$/i.exec(text);
  if (plain) return ok(Number(plain[1]) * UNIT_MS[plain[2]!.toUpperCase()]!);
  if (iso) return ok(Number(iso[1]) * { S: 1_000, M: 60_000, H: 3_600_000 }[iso[2]!.toUpperCase() as 'S' | 'M' | 'H']);
  return fail('UNSUPPORTED_FORMAT');
}

/** `5400000` -> `1 h 30 min`: the two largest units that matter. */
export function formatDuration(ms: number): string {
  let seconds = Math.floor(Math.abs(ms) / 1_000);
  if (seconds === 0) return ms === 0 ? '0 s' : 'less than 1 s';
  const parts: string[] = [];
  for (const [unit, size] of [['d', 86_400], ['h', 3_600], ['min', 60], ['s', 1]] as const) {
    const count = Math.floor(seconds / size);
    seconds -= count * size;
    if (count > 0) parts.push(`${count} ${unit}`);
    else if (parts.length > 0) break;
  }
  return parts.slice(0, 2).join(' ');
}

// --- identifiers ---

/** Project and limit ids: one token, compared exactly as written. */
export function parseIdentifier(raw: string): Normalized<string> {
  const text = raw.trim().normalize('NFC');
  return /^[\p{L}\p{N}][\p{L}\p{N}._/-]{0,63}$/u.test(text) ? ok(text) : fail('UNSUPPORTED_FORMAT');
}

/** A calendar month, `2026-12`. */
export function parsePeriod(raw: string): Normalized<string> {
  const text = raw.trim();
  return /^\d{4}-(?:0[1-9]|1[0-2])$/.test(text) ? ok(text) : fail('UNSUPPORTED_FORMAT');
}

/** An approval state, compared without regard to case. */
export function parseState(raw: string): Normalized<string> {
  const text = raw.trim().toUpperCase();
  return text ? ok(text) : fail('UNSUPPORTED_FORMAT');
}

/** A name people chose, such as a workflow status or a document title. */
export function parseName(raw: string): Normalized<string> {
  const text = raw.normalize('NFC').trim().replace(/\s+/g, ' ');
  return text && text.length <= 100 ? ok(text) : fail('UNSUPPORTED_FORMAT');
}

/** Several values separated by commas, semicolons or new lines. One unreadable item makes the list unreadable. */
export const parseList = (parseItem: (raw: string) => Normalized<string>, separator = /[,;\n]/) => (raw: string): Normalized<string[]> => {
  const items = raw.split(separator).filter((item) => item.trim() !== '').map(parseItem);
  const values = items.flatMap((item) => (item.ok ? [item.value] : []));
  return values.length > 0 && values.length === items.length && values.length <= 50 ? ok([...new Set(values)]) : fail('UNSUPPORTED_FORMAT');
};

/** Atlassian account id: `5b10ac8d82e05b22cc7d4ef5`, `712020:4f1c...`. All of them contain digits; a word such as FinanceDirector is no id. */
const parseAccountId = (raw: string): Normalized<string> =>
  /^(?=.*\d)[A-Za-z0-9][A-Za-z0-9:_-]{9,127}$/.test(raw) ? ok(raw) : fail('UNSUPPORTED_FORMAT');

/** People, as mentions or as account ids. A name that is only typed does not identify anybody, so it is refused. */
export const parseAccountIds = (raw: string): Normalized<string[]> => parseList(parseAccountId, /[,;\s]+/)(accountText(raw));

/** Names are the same whatever their case and spacing. */
export const nameForm = (name: string): string => name.normalize('NFC').trim().replace(/\s+/g, ' ').toLowerCase();

const LOOKALIKES: Readonly<Record<string, string>> = {
  А: 'A', В: 'B', С: 'C', Е: 'E', Н: 'H', К: 'K', М: 'M', О: 'O', Р: 'P', Т: 'T', Х: 'X', У: 'Y',
  а: 'a', с: 'c', е: 'e', о: 'o', р: 'p', х: 'x', у: 'y',
};

const latin = (text: string): string => [...text].map((char) => LOOKALIKES[char] ?? char).join('');

/** True for ids that differ only because one was typed with Cyrillic letters: P-17 and Р-17. */
export const differOnlyByAlphabet = (a: string, b: string): boolean => a !== b && latin(a) === latin(b);

/** True for ids a person would read as one: they differ in case, separators or alphabet only. */
export function easilyConfused(a: string, b: string): boolean {
  const bare = (text: string) => latin(text.normalize('NFC')).toLowerCase().replace(/[\s._/-]+/g, '');
  return a !== b && bare(a) === bare(b);
}
