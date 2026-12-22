// A person mentioned in a document has a visible name and an account id that Jira or Confluence attached to it.
// Both travel inside the text: the name for people, the id for comparison. The three characters that hold them
// together are removed from everything people type, so text can never pose as a mention.

const MENTION = /\uE000([^\uE000-\uE002]*)\uE001([^\uE000-\uE002]*)\uE002/g;

export const typedText = (text: string): string => text.replace(/[\uE000-\uE002]/g, '');

export const mentionText = (name: string, accountId: string): string =>
  `\uE000${typedText(accountId)}\uE001${typedText(name)}\uE002`;

/** What a reader of the document sees. */
export const visibleText = (text: string): string => text.replace(MENTION, '$2');

/** The same text with every mention replaced by its account id. */
export const accountText = (text: string): string => text.replace(MENTION, ' $1 ');
