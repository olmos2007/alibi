// C01: the total spent in a period exceeds the approved limit.
// Two records in, one reproducible result out. No network, clock, model or product API.

import { formatMinor, groupThousands, percentOf } from '../core/normalize';
import type { Comparison, RuleInfo, RuleResult, SourceDocument } from '../core/types';
import { validateComparison } from '../core/validate';
import { NOTHING_TO_RESOLVE, notEstablished } from './outcome';

export const C01: RuleInfo = { code: 'C01', version: '1.0.0', title: 'Spending against the approved limit' };

export function checkBudget(expenseDocument: SourceDocument, budgetDocument: SourceDocument): RuleResult {
  const checked = validateComparison(expenseDocument, budgetDocument);
  if (!checked.ok) return notEstablished(C01, checked.reasons, 'The records cannot be compared yet.');

  const { expense, budget, spentEvidence, limitEvidence } = checked;
  const [spent, limit, currency] = [expense.spentTotal.minor, budget.approvedLimit.minor, expense.currency];
  const difference = spent - limit;
  const over = difference > 0n;
  const comparison: Comparison = {
    project: expense.project,
    period: expense.period,
    limitId: expense.limitId,
    currency,
    spent: formatMinor(spent, currency),
    limit: formatMinor(limit, currency),
    difference: formatMinor(difference, currency),
    percent: over && limit > 0n ? percentOf(difference, limit) : null,
  };
  const amount = `${groupThousands(formatMinor(over ? difference : -difference, currency))} ${currency}`;
  return {
    status: over ? 'FINDING' : 'CLEAR',
    rule: C01,
    headline: over
      ? `Spending is ${amount}${comparison.percent ? ` (${comparison.percent}%)` : ''} over the approved limit.`
      : difference === 0n
        ? 'Spending equals the approved limit.'
        : `Spending is within the approved limit, with ${amount} left.`,
    nextStep: over ? 'Check whether an additional approval covers the difference.' : NOTHING_TO_RESOLVE,
    comparison,
    evidence: [spentEvidence, limitEvidence],
    reasons: [],
    details: [
      `Project ${comparison.project}, period ${comparison.period}, limit ${comparison.limitId} match in both records.`,
      `Spent minus limit: ${comparison.spent} \u2212 ${comparison.limit} = ${comparison.difference} ${currency}, calculated in whole minor units.`,
    ],
  };
}
