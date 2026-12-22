// One Confluence page -> one source document: the version that is live at the time of the check and, when a check
// looks into the past, every version published before it.

import { adfToBlocks } from './adf';
import { failed, fetchJson, type HttpPolicy, type HttpResponse } from './http';
import { parseInstant } from '../core/normalize';
import type { Loaded, SourceDocument } from '../core/types';

export interface ConfluenceClient {
  /** The page with its body in Atlassian Document Format. */
  getPage(pageId: string): Promise<HttpResponse>;
  /** Published versions with their bodies, oldest first. `cursor` continues an earlier answer. */
  getVersions(pageId: string, cursor: string | null): Promise<HttpResponse>;
}

interface PageResponse {
  id?: unknown;
  status?: unknown;
  title?: unknown;
  version?: { number?: unknown; createdAt?: unknown };
  /** The document itself arrives as a JSON string inside the JSON response. */
  body?: { atlas_doc_format?: { value?: unknown } };
}

export async function loadPage(
  pageId: string, siteUrl: string | Promise<string>, client: ConfluenceClient, policy: HttpPolicy, withVersions = false,
): Promise<Loaded<SourceDocument>> {
  const [response, history, site] = await Promise.all([
    fetchJson(() => client.getPage(pageId), policy),
    withVersions ? loadVersions(pageId, client, policy) : null,
    siteUrl,
  ]);
  if (!response.ok) return response;
  if (history && !history.ok) return history;
  const page = response.value as PageResponse | null;
  const body = page?.body?.atlas_doc_format?.value;
  if (typeof page?.id !== 'string' || typeof page.version?.number !== 'number' || typeof body !== 'string') {
    return failed('BAD_RESPONSE');
  }
  const document = parseBody(body);
  if (document === undefined) return failed('BAD_RESPONSE');
  const value: SourceDocument = {
    product: 'confluence',
    id: page.id,
    internalId: page.id,
    title: typeof page.title === 'string' ? page.title : '',
    // Addressed by id: the usual page address contains the title, which is document text.
    url: `${site}/wiki/pages/viewpage.action?pageId=${encodeURIComponent(page.id)}`,
    version: {
      number: page.version.number,
      updatedAt: typeof page.version.createdAt === 'string' ? page.version.createdAt : null,
    },
    current: page.status === 'current',
    blocks: adfToBlocks(document, 'page'),
  };
  if (history) {
    value.versions = history.value.map((version) => ({
      ...value,
      url: `${value.url}&pageVersion=${version.number}`,
      version: { number: version.number, updatedAt: version.at },
      blocks: adfToBlocks(version.document, 'page'),
    }));
  }
  return { ok: true, value };
}

/** undefined when the text is not JSON; an empty page has no document. */
function parseBody(body: string): unknown {
  try {
    return body === '' ? null : JSON.parse(body);
  } catch {
    return undefined;
  }
}

interface PublishedVersion {
  number: number;
  at: string;
  document: unknown;
}

interface VersionsResponse {
  results?: { number?: unknown; createdAt?: unknown; page?: PageResponse }[];
  _links?: { next?: unknown };
}

/** 25 versions at a time. A longer history is reported as not checked instead of being checked in part. */
const MAX_VERSION_PAGES = 10;

async function loadVersions(pageId: string, client: ConfluenceClient, policy: HttpPolicy): Promise<Loaded<PublishedVersion[]>> {
  const deadline = policy.now() + policy.totalTimeoutMs;
  const versions = new Map<number, PublishedVersion>();
  let cursor: string | null = null;
  for (let page = 0; page < MAX_VERSION_PAGES; page += 1) {
    const from = cursor;
    const response = await fetchJson(() => client.getVersions(pageId, from), { ...policy, totalTimeoutMs: deadline - policy.now() });
    if (!response.ok) return response;
    const { results, _links: links } = (response.value ?? {}) as VersionsResponse;
    if (!Array.isArray(results)) return failed('BAD_RESPONSE');
    for (const item of results) {
      const body = item?.page?.body?.atlas_doc_format?.value;
      const document = typeof body === 'string' ? parseBody(body) : undefined;
      if (typeof item?.number !== 'number' || typeof item.createdAt !== 'string' || !parseInstant(item.createdAt).ok || document === undefined) {
        return failed('BAD_RESPONSE');
      }
      versions.set(item.number, { number: item.number, at: item.createdAt, document });
    }
    if (typeof links?.next !== 'string') return { ok: true, value: [...versions.values()] };
    // Only the cursor is taken from the answer; the address of the next request is always built here.
    cursor = new URLSearchParams(links.next.split('?')[1] ?? '').get('cursor');
    if (!cursor || results.length === 0) return failed('INCOMPLETE');
  }
  return failed('INCOMPLETE');
}
