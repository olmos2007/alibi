// The two records of step 01, read from the fixture file. Tests change copies of them.
import { readFileSync } from 'node:fs';
import { adfToBlocks } from '../../src/adapters/adf';
import type { SourceDocument } from '../../src/core/types';
import { record, SITE_URL } from './site';

type Fields = Record<string, string | undefined>;
const fixture = JSON.parse(readFileSync(new URL('../fixtures/c01-over-limit.json', import.meta.url), 'utf8')) as {
  budget: Fields; expense: Fields;
};

/** `undefined` removes a field. */
export const budgetRecord = (changes: Fields = {}): Fields => ({ ...fixture.budget, ...changes });
export const expenseRecord = (changes: Fields = {}): Fields => ({ ...fixture.expense, ...changes });

export function issueDocument(key: string, description: object): SourceDocument {
  return {
    product: 'jira', id: key, internalId: `id-${key}`, title: `Summary of ${key}`, url: `${SITE_URL}/browse/${key}`,
    version: { number: null, updatedAt: '2026-12-18T12:00:00.000+0500' }, current: true,
    blocks: adfToBlocks(description, 'description'),
  };
}

export const expenseDocument = (changes: Fields = {}) => issueDocument('FIN-102', record(expenseRecord(changes)));
export const budgetDocument = (changes: Fields = {}) => issueDocument('FIN-101', record(budgetRecord(changes)));
