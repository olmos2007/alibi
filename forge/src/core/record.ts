// Reads one record against its specification: every field stated, once, in a format that has one meaning.
// Anything else becomes a reason not to calculate. Nothing is guessed or filled in.

import { evidenceOf } from './evidence';
import { extractFields } from './fields';
import { visibleText } from './mentions';
import type { NormalizeError, Normalized } from './normalize';
import type { Evidence, Reason, ReasonCode, SourceDocument, SourceRole } from './types';

export interface FieldSpec<V, K extends keyof V> {
  /** Accepted names in the document. */
  names: readonly string[];
  /** How messages call it: "the approved limit". */
  label: string;
  /** A value in the expected format. */
  example: string;
  /** See FieldSchema.critical. */
  critical?: boolean;
  /** A field the check can do without. If it is stated, it must still be readable. */
  optional?: boolean;
  /** The value names people, so `parse` also gets the account ids of the mentions in it. */
  people?: boolean;
  /** `known` holds the fields listed before this one; null means one it depends on is missing. */
  parse(raw: string, known: Partial<V>): Normalized<V[K]> | null;
  /** Canonical text of a value; two readings are the same fact when their canonical texts are equal. */
  show(value: V[K]): string;
}

export interface RecordSpec<V> {
  role: SourceRole;
  /** How messages call the record: "expense record". */
  title: string;
  fields: { readonly [K in keyof V & string]: FieldSpec<V, K> };
}

export interface RecordReading<V> {
  values: Partial<V>;
  evidence: Partial<Record<keyof V & string, Evidence>>;
  reasons: Reason[];
}

const FORMAT_MESSAGES: Readonly<Record<NormalizeError, (label: string, title: string, example: string) => string>> = {
  UNSUPPORTED_FORMAT: (label, title, example) =>
    `${label} in the ${title} is not in a format that can be read without guessing. Expected, for example: ${example}.`,
  UNKNOWN_OFFSET: (label, title, example) =>
    `${label} in the ${title} has no UTC offset, so it is not a definite moment. Expected, for example: ${example}.`,
  NEGATIVE_AMOUNT: (label, title) => `${label} in the ${title} is negative.`,
  UNSUPPORTED_CURRENCY: (label, title) => `${label} in the ${title} is not a currency this rule supports.`,
};

export function readRecord<V>(document: SourceDocument, spec: RecordSpec<V>): RecordReading<V> {
  type Field = keyof V & string;
  const fields = Object.keys(spec.fields) as Field[];
  const names = Object.fromEntries(fields.map((field) => [field, spec.fields[field].names])) as Record<Field, readonly string[]>;
  const extraction = extractFields<Field>(document.blocks, {
    wrapper: spec.role,
    names,
    critical: fields.filter((field) => spec.fields[field].critical),
  });

  const values: Partial<V> = {};
  const evidence: Partial<Record<Field, Evidence>> = {};
  const reasons: Reason[] = [];
  const refuse = (code: ReasonCode, field: Field | null, message: string, cited: Evidence[]) =>
    reasons.push({ code, role: spec.role, field, message, evidence: cited });

  for (const problem of extraction.problems) {
    refuse(
      problem.code,
      null,
      problem.code === 'MALFORMED_JSON'
        ? `The ${spec.title} contains a JSON block that cannot be parsed. Check its quotes and commas, and keep it in a code block.`
        : `The ${spec.title} states a required field in a table that does not have exactly two columns, field and value.`,
      [evidenceOf(spec.role, document, problem, null)],
    );
  }

  for (const field of fields) {
    const { label, example, parse, show, optional, people } = spec.fields[field];
    const found = extraction.candidates.filter((candidate) => candidate.field === field);
    if (found.length === 0) {
      if (!optional) refuse('MISSING_FIELD', field, `The ${spec.title} does not state ${label}.`, []);
      continue;
    }
    const readings = found.map((candidate) => ({ candidate, parsed: parse(people ? candidate.raw : visibleText(candidate.raw), values) }));
    if (readings.some((reading) => reading.parsed === null)) continue;

    const unreadable = readings.filter((reading) => !reading.parsed!.ok);
    if (unreadable.length > 0) {
      const first = unreadable[0]!.parsed as { ok: false; code: NormalizeError };
      refuse(
        first.code,
        field,
        FORMAT_MESSAGES[first.code](capitalise(label), spec.title, example),
        unreadable.map(({ candidate }) => evidenceOf(spec.role, document, candidate, null)),
      );
      continue;
    }

    const cited = readings.map(({ candidate, parsed }) => {
      const value = (parsed as { ok: true; value: V[Field] }).value;
      return { value, evidence: evidenceOf(spec.role, document, candidate, show(value)) };
    });
    if (new Set(cited.map((item) => item.evidence.normalized)).size > 1) {
      refuse(
        'AMBIGUOUS_FIELD',
        field,
        `The ${spec.title} states ${label} more than once with different values.`,
        cited.map((item) => item.evidence),
      );
      continue;
    }
    values[field] = cited[0]!.value;
    evidence[field] = cited[0]!.evidence;
  }
  return { values, evidence, reasons };
}

const capitalise = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);
