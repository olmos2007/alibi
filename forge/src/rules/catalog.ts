// All checks the app offers. A check names the records it reads, what it needs from Jira besides the text, and the
// rule that decides. Adding a check means adding one entry here and its words in the panel.

import type { CheckCode, IssueNeeds, RuleInfo, RuleResult, SourceDocument, SourceRole } from '../core/types';
import { C02, checkApproval } from './approval';
import { C01, checkBudget } from './budget';
import { C03, checkChronology } from './chronology';
import { C04, checkClosure } from './closure';
import { C05, checkDocuments } from './documents';

interface CheckBase {
  rule: RuleInfo;
  subject: SourceRole;
  reference: SourceRole;
  needs: IssueNeeds;
  /** What the result does not prove. */
  limitations: readonly string[];
}

export type CheckDefinition = CheckBase & (
  | { referenceOptional: false; evaluate(subject: SourceDocument, reference: SourceDocument): RuleResult }
  | { referenceOptional: true; evaluate(subject: SourceDocument, reference: SourceDocument | null): RuleResult }
);

const POLICY_AS_WRITTEN = 'The policy is taken as written in the selected record. Who approved it is not checked here.';

export const CHECKS: Readonly<Record<CheckCode, CheckDefinition>> = {
  C01: {
    rule: C01, subject: 'expense', reference: 'budget', referenceOptional: false, needs: {}, evaluate: checkBudget,
    limitations: [
      'APPROVED is taken from the budget record as written. Who approved it, and with what authority, is not checked here.',
      'The total spent is the figure stated in the expense issue. Individual payments are not added up.',
    ],
  },
  C02: {
    rule: C02, subject: 'payment', reference: 'approvalPolicy', referenceOptional: false, needs: { history: true }, evaluate: checkApproval,
    limitations: [
      POLICY_AS_WRITTEN,
      'Only the history of this issue is searched for approvals. The payment time is the one stated in the issue, not a bank record.',
    ],
  },
  C03: {
    rule: C03, subject: 'operation', reference: 'completion', referenceOptional: true, needs: {}, evaluate: checkChronology,
    limitations: ['The times are those stated in the records. Whether the records are right is not checked here.'],
  },
  C04: {
    rule: C04, subject: 'release', reference: 'testReport', referenceOptional: false, needs: { status: true }, evaluate: checkClosure,
    limitations: ['The results are those stated in the test report. The test system itself is not asked.'],
  },
  C05: {
    rule: C05, subject: 'delivery', reference: 'documentPolicy', referenceOptional: false, needs: { attachments: true }, evaluate: checkDocuments,
    limitations: [
      POLICY_AS_WRITTEN,
      'Documents are matched by file name. Their content, signatures and dates are not checked.',
    ],
  },
};

export const isCheckCode = (value: unknown): value is CheckCode => typeof value === 'string' && Object.hasOwn(CHECKS, value);
