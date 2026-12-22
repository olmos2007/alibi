// Reasons not to conclude anything that several checks share.

import { parseInstant } from './normalize';
import { orderOf, type Moment } from './timeOrder';
import type { Evidence, Reason, SourceDocument, SourceRole } from './types';

/** Rules a reference record out before any of its fields are read. */
export function unsuitableReference(
  subject: SourceDocument, reference: SourceDocument, role: SourceRole, title: string,
): Reason | null {
  if (subject.product === reference.product && subject.internalId === reference.internalId) {
    return {
      code: 'SAME_SOURCE', role: null, field: null, evidence: [],
      message: `The issue under review was also chosen as the ${title}. Choose a separate ${title}.`,
    };
  }
  if (!reference.current) {
    return {
      code: 'SOURCE_NOT_CURRENT', role, field: null, evidence: [],
      message: `The page chosen as the ${title} is a draft, archived or deleted, so it no longer applies.`,
    };
  }
  return null;
}

/**
 * When something happened and when it was written down are two different times. A record that was last changed
 * before the moment it states cannot confirm it: what it holds is a plan.
 */
export function notYetHappened(document: SourceDocument, stated: Moment, cited: Evidence, label: string): Reason | null {
  const changed = document.version.updatedAt === null ? null : parseInstant(document.version.updatedAt);
  if (!changed?.ok || orderOf({ instant: changed.value, accuracyMs: 0 }, stated) !== 'BEFORE') return null;
  return {
    code: 'EVENT_AFTER_RECORD', role: cited.role, field: cited.field, evidence: [cited],
    message: `${label} is later than the last change of the record that states it. That is a plan, not something that has happened.`,
  };
}

export const orderUncertain = (what: string, evidence: Evidence[]): Reason => ({
  code: 'ORDER_UNCERTAIN', role: null, field: null, evidence,
  message: `${what} cannot be put in order: the times are too close for how precisely they are known.`,
});
