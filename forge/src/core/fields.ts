// Finds named fields in a document and remembers the exact text each value came from.
// Supported layouts: a JSON object, `name = value` / `name: value` lines, and two-column tables.
// Prose is never interpreted: a sentence that mentions an amount is not a field.

import { scanJsonObject } from './jsonFields';
import type { TextBlock } from './types';

export interface FieldCandidate<F extends string = string> {
  field: F;
  /** The value as written; for a JSON number, its source digits. */
  raw: string;
  /** The exact text the value was read from. */
  fragment: string;
  location: string;
}

export interface LayoutProblem {
  code: 'MALFORMED_JSON' | 'UNSUPPORTED_TABLE';
  fragment: string;
  location: string;
}

export interface Extraction<F extends string = string> {
  candidates: FieldCandidate<F>[];
  /** Places that name a field of this record in a layout that cannot be read reliably. */
  problems: LayoutProblem[];
}

export interface FieldSchema<F extends string> {
  /** A JSON object may wrap the record under this key: `{ "budget": { ... } }` or `{ "approval_policy": { ... } }`. */
  wrapper: string;
  /** Field -> accepted names. Case, spaces, `_` and `-` in names do not matter. */
  names: Readonly<Record<F, readonly string[]>>;
  /** Names so specific that seeing one in an unreadable layout must stop the calculation. */
  critical: readonly F[];
}

const NAMED_LINE = /^(?:[-*\u2022]\s+)?(\p{L}[\p{L}\p{N} _-]{0,40}?)\s*[:=]\s*(.+)$/u;
const JSON_KEY = /["\u201c\u201d\u00ab]([\p{L}\p{N} _-]{1,40})["\u201c\u201d\u00bb]\s*:/gu;

export const nameKey = (name: string): string => name.toLowerCase().replace(/[\s_-]+/g, '');

export function extractFields<F extends string>(blocks: readonly TextBlock[], schema: FieldSchema<F>): Extraction<F> {
  const fieldByName = new Map<string, F>();
  for (const field of Object.keys(schema.names) as F[]) {
    for (const name of schema.names[field]) fieldByName.set(nameKey(name), field);
  }
  const critical = new Set<string>(schema.critical);
  const candidates: FieldCandidate<F>[] = [];
  const problems: LayoutProblem[] = [];

  const readText = (text: string, location: string) => {
    let offset = 0;
    let lineNumber = 1;
    while (offset < text.length) {
      const newline = text.indexOf('\n', offset);
      const lineEnd = newline === -1 ? text.length : newline;
      const line = text.slice(offset, lineEnd).trim();
      const place = `${location}, line ${lineNumber}`;

      if (line.startsWith('{')) {
        const scan = scanJsonObject(text, text.indexOf('{', offset));
        if (!scan.ok) {
          const names = [...text.slice(offset).matchAll(JSON_KEY)].map((m) => nameKey(m[1]!));
          if (names.some((name) => fieldByName.has(name))) {
            problems.push({ code: 'MALFORMED_JSON', fragment: line, location: place });
          }
          return;
        }
        for (const member of scan.members) {
          const field = fieldByName.get(nameKey(member.key));
          const own = member.path.length === 0 || (member.path.length === 1 && nameKey(member.path[0]!) === nameKey(schema.wrapper));
          if (!field || !own || member.value.trim() === '') continue;
          const memberLine = lineNumber + countNewlines(text, offset, member.offset);
          candidates.push({ field, raw: member.value, fragment: member.fragment, location: `${location}, line ${memberLine}` });
        }
        // Whatever follows the closing brace on the same line is read next: it may be a second record.
        lineNumber += countNewlines(text, offset, scan.end);
        offset = scan.end;
        continue;
      }

      const named = NAMED_LINE.exec(line);
      const field = named && fieldByName.get(nameKey(named[1]!));
      if (named && field) {
        candidates.push({ field, raw: named[2]!.trim(), fragment: line, location: place });
      } else if ([...line.matchAll(JSON_KEY)].some((m) => critical.has(fieldByName.get(nameKey(m[1]!)) ?? ''))) {
        problems.push({ code: 'MALFORMED_JSON', fragment: line, location: place });
      }
      offset = lineEnd + 1;
      lineNumber += 1;
    }
  };

  const fieldOfCell = (cell: string) => fieldByName.get(nameKey(cell.trim().replace(/:$/, '')));

  const readTable = (rows: readonly string[][], location: string) => {
    rows.forEach((row, index) => {
      const cells = row.map((cell) => cell.trim());
      const place = `${location}, row ${index + 1}`;
      if (cells.length === 2) {
        const field = fieldOfCell(cells[0]!);
        if (field && cells[1]) candidates.push({ field, raw: cells[1], fragment: cells.join(' | '), location: place });
      } else if (cells.length > 2 && cells.some((cell) => critical.has(fieldOfCell(cell) ?? ''))) {
        problems.push({ code: 'UNSUPPORTED_TABLE', fragment: cells.join(' | '), location: place });
      }
    });
  };

  for (const block of blocks) {
    if (block.kind === 'table') readTable(block.rows, block.location);
    else readText(block.text, block.location);
  }
  return { candidates, problems };
}

function countNewlines(text: string, from: number, to: number): number {
  let count = 0;
  for (let i = text.indexOf('\n', from); i !== -1 && i < to; i = text.indexOf('\n', i + 1)) count += 1;
  return count;
}
