// One format for every piece of evidence, whichever product and rule it comes from.
// The counterpart of `evidence_pack` in the Python project (alibi/agent.py).

import type { FieldCandidate, LayoutProblem } from './fields';
import { visibleText } from './mentions';
import type { Evidence, SourceDocument, SourceRole } from './types';

const MAX_FRAGMENT = 300;

export function evidenceOf(
  role: SourceRole,
  document: SourceDocument,
  found: FieldCandidate | (LayoutProblem & { field?: undefined }),
  normalized: string | null,
): Evidence {
  const fragment = visibleText(found.fragment);
  return {
    role,
    field: found.field ?? 'layout',
    product: document.product,
    sourceId: document.id,
    sourceTitle: document.title,
    version: document.version,
    location: found.location,
    fragment: fragment.length > MAX_FRAGMENT ? `${fragment.slice(0, MAX_FRAGMENT)}\u2026` : fragment,
    normalized,
    url: document.url,
  };
}
