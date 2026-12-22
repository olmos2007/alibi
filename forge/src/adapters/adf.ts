// Atlassian Document Format -> plain text blocks. Jira descriptions and Confluence pages both arrive in
// this format, so one reader serves both products. Only text is taken: links, media, macros and other
// active content are dropped, and struck-through text is treated as deleted.

import { mentionText, typedText } from '../core/mentions';
import type { TextBlock } from '../core/types';

interface AdfNode {
  type?: unknown;
  text?: unknown;
  attrs?: Record<string, unknown> | null;
  marks?: { type?: unknown }[] | null;
  content?: AdfNode[] | null;
}

const INLINE_CONTAINERS = new Set(['paragraph', 'heading', 'taskItem', 'decisionItem', 'caption']);

const children = (node: AdfNode): AdfNode[] => (Array.isArray(node.content) ? node.content : []);
const attribute = (node: AdfNode, name: string): string => {
  const value = node.attrs?.[name];
  return typeof value === 'string' || typeof value === 'number' ? typedText(String(value)) : '';
};

function inlineText(node: AdfNode): string {
  switch (node.type) {
    case 'text':
      return typeof node.text === 'string' && !node.marks?.some((mark) => mark.type === 'strike') ? typedText(node.text) : '';
    case 'hardBreak':
      return '\n';
    case 'status':
      return attribute(node, 'text');
    case 'mention':
      return mentionText(attribute(node, 'text'), attribute(node, 'id'));
    case 'emoji':
      return attribute(node, 'text') || attribute(node, 'shortName');
    case 'inlineCard':
      return attribute(node, 'url');
    case 'date': {
      const time = new Date(Number(attribute(node, 'timestamp')));
      return Number.isNaN(time.getTime()) ? '' : time.toISOString().slice(0, 10);
    }
    default:
      return children(node).map(inlineText).join('');
  }
}

/** Text of a table cell; its paragraphs stay on separate lines so that neighbouring amounts never merge. */
function cellText(node: AdfNode): string {
  if (INLINE_CONTAINERS.has(String(node.type)) || node.type === 'codeBlock') return inlineText(node);
  return children(node).map(cellText).join('\n');
}

export function adfToBlocks(document: unknown, place: string): TextBlock[] {
  const blocks: TextBlock[] = [];
  const count = { text: 0, code: 0, table: 0 };
  let lines: string[] = [];

  const flush = () => {
    if (lines.some((line) => line.trim() !== '')) {
      count.text += 1;
      blocks.push({ kind: 'text', location: `${place}, text ${count.text}`, text: lines.join('\n') });
    }
    lines = [];
  };

  const walk = (node: AdfNode): void => {
    if (node === null || typeof node !== 'object') return;
    if (node.type === 'codeBlock') {
      flush();
      count.code += 1;
      blocks.push({ kind: 'code', location: `${place}, code block ${count.code}`, text: inlineText(node) });
    } else if (node.type === 'table') {
      flush();
      count.table += 1;
      const rows = children(node).filter((row) => row.type === 'tableRow').map((row) => children(row).map(cellText));
      blocks.push({ kind: 'table', location: `${place}, table ${count.table}`, rows });
    } else if (INLINE_CONTAINERS.has(String(node.type))) {
      lines.push(inlineText(node));
    } else {
      children(node).forEach(walk);
    }
  };

  walk(document as AdfNode);
  flush();
  return blocks;
}
