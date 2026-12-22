// A strict JSON object reader that keeps what JSON.parse throws away: the exact source text of every
// member, the digits of a number as written, and duplicate keys (JSON.parse silently keeps the last one,
// which would let a second approvedLimit replace the first without anyone noticing).

export interface JsonMember {
  /** Keys of the enclosing objects, outermost first. Members inside arrays carry '[]'. */
  path: string[];
  key: string;
  kind: 'string' | 'number' | 'boolean' | 'null' | 'list';
  /** Decoded string, or the source text of a number or boolean; empty for null. A list of strings has one per line. */
  value: string;
  /** Exact source text, for example `"approvedLimit": "100000.00"`. */
  fragment: string;
  offset: number;
}

export type JsonScan = { ok: true; end: number; members: JsonMember[] } | { ok: false; offset: number };

const NUMBER = /-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/y;
const LITERAL = /true|false|null/y;
const SPACE = /[ \t\r\n]*/y;
const MAX_DEPTH = 16;

class Malformed extends Error {
  readonly offset: number;
  constructor(offset: number) {
    super('malformed JSON');
    this.offset = offset;
  }
}

/** Reads the JSON object that starts at `start`; text after its closing brace is left alone. */
export function scanJsonObject(text: string, start: number): JsonScan {
  const members: JsonMember[] = [];
  let at = start;

  const skipSpace = () => {
    SPACE.lastIndex = at;
    at += SPACE.exec(text)![0].length;
  };
  const expect = (char: string) => {
    if (text[at] !== char) throw new Malformed(at);
    at += 1;
  };
  const match = (pattern: RegExp): string | null => {
    pattern.lastIndex = at;
    const found = pattern.exec(text);
    if (!found) return null;
    at += found[0].length;
    return found[0];
  };
  const string = (): string => {
    const from = at;
    expect('"');
    while (at < text.length && text[at] !== '"') at += text[at] === '\\' ? 2 : 1;
    expect('"');
    try {
      return JSON.parse(text.slice(from, at)) as string;
    } catch {
      throw new Malformed(from);
    }
  };

  const value = (path: string[], key: string | null, memberStart: number, depth: number): void => {
    const emit = (kind: JsonMember['kind'], decoded: string) => {
      if (key === null) return;
      members.push({ path, key, kind, value: decoded, fragment: text.slice(memberStart, at), offset: memberStart });
    };
    const inner = key === null ? path : [...path, key];
    if (text[at] === '"') return emit('string', string());
    if (text[at] === '{') return object(inner, depth + 1);
    if (text[at] === '[') {
      const strings = array([...inner, '[]'], depth + 1);
      if (strings) emit('list', strings.join('\n'));
      return;
    }
    const number = match(NUMBER);
    if (number !== null) return emit('number', number);
    const literal = match(LITERAL);
    if (literal === null) throw new Malformed(at);
    emit(literal === 'null' ? 'null' : 'boolean', literal === 'null' ? '' : literal);
  };

  const object = (path: string[], depth: number): void => {
    if (depth > MAX_DEPTH) throw new Malformed(at);
    expect('{');
    skipSpace();
    if (text[at] === '}') {
      at += 1;
      return;
    }
    for (;;) {
      skipSpace();
      const memberStart = at;
      const key = string();
      skipSpace();
      expect(':');
      skipSpace();
      value(path, key, memberStart, depth);
      skipSpace();
      if (text[at] === ',') {
        at += 1;
        continue;
      }
      expect('}');
      return;
    }
  };

  /** Returns the items when all of them are strings; anything else in a list has no single reading. */
  const array = (path: string[], depth: number): string[] | null => {
    if (depth > MAX_DEPTH) throw new Malformed(at);
    const strings: string[] = [];
    let count = 0;
    expect('[');
    skipSpace();
    if (text[at] === ']') {
      at += 1;
      return null;
    }
    for (;;) {
      skipSpace();
      count += 1;
      if (text[at] === '"') strings.push(string());
      else value(path, null, at, depth);
      skipSpace();
      if (text[at] === ',') {
        at += 1;
        continue;
      }
      expect(']');
      return strings.length === count ? strings : null;
    }
  };

  try {
    object([], 0);
    return { ok: true, end: at, members };
  } catch (error) {
    if (error instanceof Malformed) return { ok: false, offset: error.offset };
    throw error;
  }
}
