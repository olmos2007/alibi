// The kinds of fields that records are made of. Each kind knows how to read a value and how to write it back.

import {
  formatDuration, parseAccountIds, parseAccuracy, parseIdentifier, parseInstant, parseList, parseName, parseState,
  type Instant,
} from './normalize';

const same = (value: string): string => value;
const joined = (values: string[]): string => values.join('; ');

export const identifier = (label: string, example: string, ...names: string[]) =>
  ({ names, label, example, parse: parseIdentifier, show: same });

export const state = (label: string, example: string, ...names: string[]) =>
  ({ names, label, example, parse: parseState, show: same });

export const name = (label: string, example: string, ...names: string[]) =>
  ({ names, label, example, parse: parseName, show: same });

export const nameList = (label: string, example: string, ...names: string[]) =>
  ({ names, label, example, parse: parseList(parseName), show: joined });

export const accountIds = (label: string, ...names: string[]) =>
  ({ names, label, example: 'an @mention of each person, or account ids', people: true, parse: parseAccountIds, show: joined });

export const instant = (label: string, ...names: string[]) =>
  ({ names, label, example: '2026-12-18T12:00:00+05:00', parse: parseInstant, show: (value: Instant) => value.utc });

/** How far a stated time may be from the real one. Records rarely know it, so it is always optional. */
export const accuracy = (label: string, ...names: string[]) =>
  ({ names, label, example: '2 min', optional: true, parse: parseAccuracy, show: formatDuration });
