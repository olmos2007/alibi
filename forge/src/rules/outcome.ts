import type { Reason, RuleInfo, RuleResult } from '../core/types';

/** The answer when a rule has no right to an answer: why, and nothing that could be read as a result. */
export const notEstablished = (
  rule: RuleInfo, reasons: Reason[], headline = 'There is not enough confirmed data for a conclusion.',
): RuleResult => ({
  status: 'INSUFFICIENT_DATA',
  rule,
  headline,
  nextStep: 'Resolve the points listed below in the source records, then run the audit again.',
  comparison: null,
  evidence: [],
  reasons,
  details: [],
});

export const NOTHING_TO_RESOLVE = 'Nothing to resolve for this rule. Run the audit again after either record changes.';
