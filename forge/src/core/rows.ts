// Reads tables whose first row names the columns, such as a list of test runs. Columns may stand in any order;
// columns that are not asked for are ignored.

import { nameKey } from './fields';
import type { TextBlock } from './types';

export interface TableRow<C extends string> {
  cells: Record<C, string>;
  fragment: string;
  location: string;
}

export interface TableReading<C extends string> {
  rows: TableRow<C>[];
  /** How many tables had all the columns. */
  tables: number;
  /** Header rows that name some of the columns, but not each of them exactly once. */
  incomplete: { fragment: string; location: string }[];
}

export function readRows<C extends string>(
  blocks: readonly TextBlock[], columns: Readonly<Record<C, readonly string[]>>,
): TableReading<C> {
  const wanted = Object.keys(columns) as C[];
  const columnByName = new Map<string, C>();
  for (const column of wanted) for (const name of columns[column]) columnByName.set(nameKey(name), column);

  const reading: TableReading<C> = { rows: [], tables: 0, incomplete: [] };
  for (const block of blocks) {
    if (block.kind !== 'table' || block.rows.length === 0) continue;
    const text = (cells: readonly string[]) => cells.map((cell) => cell.trim().replace(/\s*\n\s*/g, ' ')).join(' | ');
    const header = block.rows[0]!.map((cell) => columnByName.get(nameKey(cell.trim())));
    const named = header.filter((column) => column !== undefined);
    if (new Set(named).size !== wanted.length || named.length !== wanted.length) {
      // One matching word can be a coincidence, as in a `Build | 1.4.2` row. Two make it a broken table.
      if (named.length > 1) reading.incomplete.push({ fragment: text(block.rows[0]!), location: `${block.location}, row 1` });
      continue;
    }
    reading.tables += 1;
    block.rows.slice(1).forEach((row, index) => {
      if (row.every((cell) => cell.trim() === '')) return;
      const cells = Object.fromEntries(wanted.map((column) => [column, (row[header.indexOf(column)] ?? '').trim()])) as Record<C, string>;
      reading.rows.push({ cells, fragment: text(row), location: `${block.location}, row ${index + 2}` });
    });
  }
  return reading;
}
