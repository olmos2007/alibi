// Understands how people point at a record: an issue key, a page id, or a link copied from the browser.
// A link is only parsed for the id it contains and must belong to this site; it is never requested.

export type Reference<T> = { ok: true; value: T } | { ok: false; message: string };

export type RecordReference = { kind: 'jira'; key: string } | { kind: 'confluence'; pageId: string };

const ISSUE_KEY = /^[A-Z][A-Z0-9_]{1,99}-[1-9]\d{0,17}$/;
const PAGE_ID = /^[1-9]\d{0,19}$/;

export function parseIssueKey(input: string, siteUrl: string): Reference<string> {
  const text = input.trim();
  const link = siteLink(text, siteUrl);
  if (link && !link.ok) return link;
  const key = link
    ? link.value.searchParams.get('selectedIssue') ?? link.value.pathname.split('/').filter(Boolean).at(-1) ?? ''
    : text;
  const normalized = key.toUpperCase();
  return ISSUE_KEY.test(normalized)
    ? { ok: true, value: normalized }
    : { ok: false, message: 'Enter an issue key such as FIN-101, or a link to the issue.' };
}

export function parsePageId(input: string, siteUrl: string): Reference<string> {
  const text = input.trim();
  const link = siteLink(text, siteUrl);
  if (link && !link.ok) return link;
  const id = link
    ? link.value.searchParams.get('pageId') ?? /\/pages\/(?:edit(?:-v2)?\/)?(\d+)(?:\/|$)/.exec(link.value.pathname)?.[1] ?? idOfShortLink(link.value) ?? ''
    : text;
  return PAGE_ID.test(id)
    ? { ok: true, value: id }
    : { ok: false, message: 'Enter a page id, or the full address of the page copied from the browser.' };
}

/**
 * `/wiki/x/AwA_` is what Confluence copies when a page is shared. The part after /x/ is the page id itself: its bytes,
 * lowest first, in base64 with `-` for `/`, `_` for `+` and the trailing zeros left out. Nothing has to be requested.
 */
function idOfShortLink(link: URL): string | null {
  const short = /^\/wiki\/x\/([\w-]{1,11})\/?$/.exec(link.pathname)?.[1];
  if (!short) return null;
  const bytes = atob(`${short.replaceAll('-', '/').replaceAll('_', '+').padEnd(11, 'A')}=`);
  return [...bytes].reduceRight((id, byte) => id * 256n + BigInt(byte.charCodeAt(0)), 0n).toString();
}

export function parseReference(kind: RecordReference['kind'], input: string, siteUrl: string): Reference<RecordReference> {
  if (kind === 'confluence') {
    const page = parsePageId(input, siteUrl);
    return page.ok ? { ok: true, value: { kind, pageId: page.value } } : page;
  }
  const key = parseIssueKey(input, siteUrl);
  return key.ok ? { ok: true, value: { kind, key: key.value } } : key;
}

/** null when the text is not a link at all. */
function siteLink(text: string, siteUrl: string): Reference<URL> | null {
  if (!/^https?:\/\//i.test(text)) return null;
  try {
    const url = new URL(text);
    if (url.origin === new URL(siteUrl).origin) return { ok: true, value: url };
  } catch {
    // Falls through to the same answer as a link to another site.
  }
  return { ok: false, message: 'The link must lead to a record on this site.' };
}
