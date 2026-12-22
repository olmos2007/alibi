// One Confluence page -> one source document, always the version that is live at the time of the check.

import { adfToBlocks } from './adf';
import { failed, fetchJson, type HttpPolicy, type HttpResponse } from './http';
import type { Loaded, SourceDocument } from '../core/types';

export interface ConfluenceClient {
  /** The page with its body in Atlassian Document Format. */
  getPage(pageId: string): Promise<HttpResponse>;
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
  pageId: string, siteUrl: string | Promise<string>, client: ConfluenceClient, policy: HttpPolicy,
): Promise<Loaded<SourceDocument>> {
  const [response, site] = await Promise.all([fetchJson(() => client.getPage(pageId), policy), siteUrl]);
  if (!response.ok) return response;
  const page = response.value as PageResponse | null;
  const body = page?.body?.atlas_doc_format?.value;
  if (typeof page?.id !== 'string' || typeof page.version?.number !== 'number' || typeof body !== 'string') {
    return failed('BAD_RESPONSE');
  }
  let document: unknown;
  try {
    document = body === '' ? null : JSON.parse(body);
  } catch {
    return failed('BAD_RESPONSE');
  }
  return {
    ok: true,
    value: {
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
    },
  };
}
