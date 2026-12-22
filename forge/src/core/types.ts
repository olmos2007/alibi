// Shared vocabulary of the audit. Everything that leaves the core is plain JSON data.

export type Product = 'jira' | 'confluence';

export type CheckCode = 'C01' | 'C02' | 'C03' | 'C04' | 'C05' | 'C06' | 'C07';

/** A check reads the issue under review and one reference record. This is what each of them is called. */
export type SourceRole =
  | 'expense' | 'budget'            // C01
  | 'payment' | 'approvalPolicy'    // C02; C06 compares a payment with a budget
  | 'operation' | 'completion'      // C03
  | 'release' | 'testReport'        // C04
  | 'delivery' | 'documentPolicy';  // C05

/**
 * FINDING            a discrepancy proven by the cited records
 * CLEAR              the rule ran on complete, comparable records and found none
 * INSUFFICIENT_DATA  the records were read but do not allow a conclusion
 * UNAVAILABLE        a record could not be read, so nothing was checked
 *
 * The last two are never a pass.
 */
export type AuditStatus = 'FINDING' | 'CLEAR' | 'INSUFFICIENT_DATA' | 'UNAVAILABLE';

/** A run of document text with its place in the document, free of markup. */
export type TextBlock =
  | { kind: 'text' | 'code'; location: string; text: string }
  | { kind: 'table'; location: string; rows: string[][] };

export interface SourceVersion {
  /** Page version number; Jira issues have none. */
  number: number | null;
  /** Last change as reported by the product. */
  updatedAt: string | null;
}

/** One record as read from Jira or Confluence with the current user's permissions. */
export interface SourceDocument {
  product: Product;
  /** What a person recognises: an issue key or a page id. */
  id: string;
  /** Immutable id inside the product; it survives an issue being moved to another key. */
  internalId: string;
  title: string;
  url: string;
  version: SourceVersion;
  /** False for a draft, archived or deleted page: it can still be read but no longer applies. */
  current: boolean;
  blocks: TextBlock[];
  /** Only for issues, and only what the check asked for. */
  facts?: IssueFacts;
  /** Only for pages, and only when the check asked for them: every published version, the current one included. */
  versions?: SourceDocument[];
  /** Only for issues, and only when the check asked for them: the issues connected with this one. */
  linked?: SourceDocument[];
}

/** What Jira itself recorded about an issue, as opposed to what people wrote in its description. */
export interface IssueFacts {
  /** Ids of linked issues and subtasks as Jira lists them; null when not asked for or unreadable. */
  connectedIds?: string[] | null;
  status: { name: string; done: boolean; since: string | null } | null;
  /** Every status change, oldest first. null means the complete list is not available. */
  statusChanges: StatusChange[] | null;
  /** Every attached file. null means Jira did not return the list. */
  attachments: Attachment[] | null;
}

export interface StatusChange {
  id: string;
  at: string;
  /** Atlassian account id. It is compared with the policy and never shown or logged. */
  authorId: string | null;
  from: string;
  to: string;
}

export interface Attachment {
  id: string;
  name: string;
  size: number | null;
}

export interface IssueNeeds {
  status?: boolean;
  history?: boolean;
  attachments?: boolean;
  /** The issues connected with this one, read as records of their own. */
  connected?: boolean;
}

/** Where a value was read, the exact text it was read from and what it was understood as. */
export interface Evidence {
  role: SourceRole;
  field: string;
  product: Product;
  sourceId: string;
  sourceTitle: string;
  version: SourceVersion;
  location: string;
  fragment: string;
  normalized: string | null;
  url: string;
}

export type ReasonCode =
  // The record itself
  | 'MISSING_FIELD'
  | 'AMBIGUOUS_FIELD'
  | 'UNSUPPORTED_FORMAT'
  | 'UNKNOWN_OFFSET'
  | 'NEGATIVE_AMOUNT'
  | 'UNSUPPORTED_CURRENCY'
  | 'MALFORMED_JSON'
  | 'UNSUPPORTED_TABLE'
  // The pair of records
  | 'SAME_SOURCE'
  | 'SOURCE_NOT_CURRENT'
  | 'PROJECT_MISMATCH'
  | 'PERIOD_MISMATCH'
  | 'LIMIT_MISMATCH'
  | 'CURRENCY_MISMATCH'
  | 'LIMIT_NOT_APPROVED'
  | 'APPROVED_AFTER_REPORT'
  | 'OPERATION_MISMATCH'
  // Versions of a budget
  | 'BUDGET_NOT_PUBLISHED'
  | 'VERSION_MISSING'
  // Policies
  | 'OPERATION_TYPE_MISMATCH'
  | 'POLICY_NOT_APPROVED'
  | 'POLICY_NOT_IN_FORCE'
  // Time
  | 'ORDER_UNCERTAIN'
  | 'EVENT_AFTER_RECORD'
  // Approvals
  | 'HISTORY_NOT_CONFIRMED'
  | 'APPROVAL_NOT_FOUND'
  | 'APPROVER_NOT_AUTHORIZED'
  | 'APPROVAL_WITHDRAWN'
  // Tests
  | 'ISSUE_NOT_CLOSED'
  | 'CLOSING_TIME_UNKNOWN'
  | 'TEST_RUN_NOT_FOUND'
  | 'SIMILAR_IDENTIFIER'
  | 'NO_VERDICT'
  | 'AMBIGUOUS_ATTEMPT'
  // Documents
  | 'LIST_NOT_CONFIRMED'
  | 'DOCUMENT_UNCLEAR'
  | 'UNSUPPORTED_LOCATION';

export interface Reason {
  code: ReasonCode;
  role: SourceRole | null;
  field: string | null;
  /** Written by the engine. Text copied from a document appears only in `evidence`. */
  message: string;
  evidence: Evidence[];
}

/**
 * NO_ACCESS covers 401, 403 and 404 alike: telling them apart would reveal that a hidden record exists.
 * INCOMPLETE means that a list could not be read to its end.
 */
export type LoadFailureKind = 'NO_ACCESS' | 'RATE_LIMITED' | 'TIMEOUT' | 'PRODUCT_ERROR' | 'BAD_RESPONSE' | 'INCOMPLETE';

export interface LoadFailure {
  kind: LoadFailureKind;
  retryAfterSeconds: number | null;
}

export type Loaded<T> = { ok: true; value: T } | { ok: false; failure: LoadFailure };

export interface RuleInfo {
  code: CheckCode;
  version: string;
  title: string;
}

/** What C06 adds: the versions of the budget over time, and the same payment against the current one. */
export interface AsOf {
  paidAt: string;
  amount: string;
  currency: string;
  /** Number of the version that decided. */
  inForce: number;
  /** Oldest first. limit is null where a version states none that can be read. */
  steps: { version: number; publishedAt: string; limit: string | null }[];
  /** null when the deciding version is still the current one, or when the current one cannot be compared. */
  today: { version: number; limit: string; difference: string } | null;
  /** What the result would be if the evidence of one version were missing. Shows which version it depends on. */
  dependsOn: { version: number; resultWithout: AuditStatus }[];
}

/** The two amounts of C01 and C06. */
export interface Comparison {
  project: string;
  period: string;
  limitId: string;
  currency: string;
  spent: string;
  limit: string;
  /** Spent minus limit; negative while there is budget left. */
  difference: string;
  /** Overspend as a share of the limit; null when there is no overspend or the limit is zero. */
  percent: string | null;
}

export interface RuleResult {
  status: Exclude<AuditStatus, 'UNAVAILABLE'>;
  rule: RuleInfo;
  /** Written by the engine from checked values. It never contains document text. */
  headline: string;
  nextStep: string;
  comparison: Comparison | null;
  evidence: Evidence[];
  reasons: Reason[];
  asOf?: AsOf;
  /** How the result follows from the evidence, for a person who wants to repeat the check. */
  details: string[];
}
