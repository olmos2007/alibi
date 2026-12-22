// The only file that talks to Atlassian. Every request is a GET made as the current user, so the app
// can never show a person something they could not open themselves. There is no fallback to asApp().

import api, { route } from '@forge/api';
import type { ConfluenceClient } from '../adapters/confluence';
import type { JiraClient } from '../adapters/jira';
import { needsConsent } from './consent';

const json = { headers: { Accept: 'application/json' } };

export const jiraClient: JiraClient = {
  getIssue: (key, fields) => api.asUser().requestJira(route`/rest/api/3/issue/${key}?fields=${fields}`, json),
  getChangelog: (key, startAt, maxResults) =>
    api.asUser().requestJira(route`/rest/api/3/issue/${key}/changelog?startAt=${startAt}&maxResults=${maxResults}`, json),
};

export const confluenceClient: ConfluenceClient = {
  getPage: (pageId) =>
    api.asUser().requestConfluence(route`/wiki/api/v2/pages/${pageId}?body-format=atlas_doc_format`, json),
  getVersions: (pageId, cursor) => {
    const query = new URLSearchParams({ 'body-format': 'atlas_doc_format', sort: 'modified-date', limit: '25', ...(cursor ? { cursor } : {}) });
    return api.asUser().requestConfluence(route`/wiki/api/v2/pages/${pageId}/versions?${query}`, json);
  },
};

/** The address of the site, for links to the sources. Empty when it cannot be read: links are then relative. */
export async function readSiteUrl(): Promise<string> {
  try {
    const response = await api.asUser().requestJira(route`/rest/api/3/serverInfo`, json);
    const info = response.ok ? ((await response.json()) as { baseUrl?: unknown }) : null;
    return typeof info?.baseUrl === 'string' ? info.baseUrl.replace(/\/+$/, '') : '';
  } catch (error) {
    if (needsConsent(error)) throw error;
    return '';
  }
}
