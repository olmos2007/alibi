// C05: a document that the policy requires is not attached to the issue of a completed operation.
// The policy itself says where the documents must be, so an attachment missing from the complete list is a fact.
// A file is matched by its name only; what is inside it is not read.

import { evidenceOf } from '../core/evidence';
import { identifier, instant, nameList, state } from '../core/fieldSpecs';
import { nameForm, type Instant } from '../core/normalize';
import { operationType, policyObstacles, policyTerms, type PolicyTerms } from '../core/policy';
import { notYetHappened, unsuitableReference } from '../core/reasons';
import { readRecord, type RecordSpec } from '../core/record';
import { moment } from '../core/timeOrder';
import type { Attachment, Evidence, Reason, RuleInfo, RuleResult, SourceDocument } from '../core/types';
import { NOTHING_TO_RESOLVE, notEstablished } from './outcome';

export const C05: RuleInfo = { code: 'C05', version: '1.0.0', title: 'Documents that the policy requires' };

interface DeliveryRecord {
  operationId: string;
  operationType: string;
  completedAt: Instant;
}

interface DocumentPolicy extends PolicyTerms {
  requiredDocuments: string[];
  documentsLocation: string;
}

const DELIVERY_RECORD: RecordSpec<DeliveryRecord> = {
  role: 'delivery',
  title: 'operation record',
  fields: {
    operationId: identifier('the operation id', 'OP-42', 'operation_id'),
    operationType,
    completedAt: instant('the time of the completion', 'completed_at'),
  },
};

const DOCUMENT_POLICY: RecordSpec<DocumentPolicy> = {
  role: 'documentPolicy',
  title: 'document policy',
  fields: {
    ...policyTerms<DocumentPolicy>(),
    requiredDocuments: nameList('the required documents', 'Acceptance act; Invoice', 'required_documents'),
    documentsLocation: state('where the documents must be', 'ISSUE_ATTACHMENTS', 'documents_location'),
  },
};

export function checkDocuments(delivery: SourceDocument, policyDocument: SourceDocument): RuleResult {
  const unsuitable = unsuitableReference(delivery, policyDocument, 'documentPolicy', DOCUMENT_POLICY.title);
  if (unsuitable) return notEstablished(C05, [unsuitable]);

  const operation = readRecord(delivery, DELIVERY_RECORD);
  const policy = readRecord(policyDocument, DOCUMENT_POLICY);
  const { completedAt } = operation.values;
  const completed = completedAt ? { at: moment(completedAt), evidence: operation.evidence.completedAt! } : null;
  const planned = completed && notYetHappened(delivery, completed.at, completed.evidence, 'The completion time');
  const attachments = delivery.facts?.attachments;
  const reasons: Reason[] = [
    ...operation.reasons, ...policy.reasons, ...policyObstacles('documentPolicy', policy, operation, completed),
    ...(planned ? [planned] : []),
    ...otherLocation(policy.values.documentsLocation, policy.evidence.documentsLocation),
    ...(attachments ? [] : [{
      code: 'LIST_NOT_CONFIRMED', role: 'delivery', field: 'attachments', evidence: [],
      message: 'Jira did not return the list of attached files, so nothing can be said about a missing document.',
    } satisfies Reason]),
  ];
  if (reasons.length > 0 || !attachments) return notEstablished(C05, reasons);

  const { requiredDocuments } = policy.values as DocumentPolicy;
  const requirement = policy.evidence.requiredDocuments!;
  const found = requiredDocuments.map((document) => ({ document, ...findDocument(document, attachments) }));
  const missing = found.filter((item) => item.state === 'absent');
  const unclear = found.filter((item) => item.state === 'unclear');
  const listed = evidenceOf('delivery', delivery, {
    field: 'attachments', raw: '', location: 'attachments',
    fragment: attachments.map((file) => file.name).join('; ') || 'No files are attached',
  }, String(attachments.length));
  const details = [
    `The complete list of attached files was read: ${attachments.length}.`,
    'A file counts when its name begins with the name of the document and it is not empty. Its content is not read.',
  ];

  if (missing.length > 0) {
    return {
      status: 'FINDING',
      rule: C05,
      headline: `${missing.length} of ${requiredDocuments.length} required document${requiredDocuments.length === 1 ? '' : 's'} ${
        missing.length === 1 ? 'is' : 'are'} not attached to the issue.`,
      nextStep: 'Attach the missing document, or correct the policy if it does not apply here.',
      comparison: null,
      evidence: [...missing.map((item): Evidence => ({ ...requirement, field: 'missingDocument', normalized: item.document })), listed],
      reasons: unclear.map((item) => unclearDocument(item, delivery)),
      details,
    };
  }
  if (unclear.length > 0) return notEstablished(C05, unclear.map((item) => unclearDocument(item, delivery)));
  return {
    status: 'CLEAR',
    rule: C05,
    headline: requiredDocuments.length === 1
      ? 'The required document is attached to the issue.'
      : `All ${requiredDocuments.length} required documents are attached to the issue.`,
    nextStep: NOTHING_TO_RESOLVE,
    comparison: null,
    evidence: [requirement, ...found.map((item) => citeFile(item.files[0]!, delivery))],
    reasons: [],
    details,
  };
}

interface Found {
  state: 'attached' | 'unclear' | 'absent';
  files: Attachment[];
}

const words = (name: string): string[] => nameForm(name).split(/[\s_.,()[\]-]+/).filter(Boolean);

/** `Acceptance_act_OP-42.pdf` is an "Acceptance act"; `Draft acceptance act.pdf` may or may not be one. */
function findDocument(document: string, attachments: readonly Attachment[]): Found {
  const wanted = words(document);
  const at = (file: Attachment) => {
    const name = words(file.name);
    return name.findIndex((_, start) => wanted.every((word, i) => name[start + i] === word));
  };
  const attached = attachments.filter((file) => at(file) === 0 && file.size !== 0);
  if (attached.length > 0) return { state: 'attached', files: attached };
  const similar = attachments.filter((file) => at(file) >= 0);
  return similar.length > 0 ? { state: 'unclear', files: similar } : { state: 'absent', files: [] };
}

const citeFile = (file: Attachment, delivery: SourceDocument): Evidence =>
  evidenceOf('delivery', delivery, { field: 'attachedDocument', raw: '', fragment: file.name, location: `attachments, file ${file.id}` }, file.name);

const unclearDocument = (item: Found, delivery: SourceDocument): Reason => ({
  code: 'DOCUMENT_UNCLEAR', role: 'delivery', field: 'attachments',
  message: item.files.some((file) => file.size === 0)
    ? 'A file with the name of a required document is empty.'
    : 'A file name contains the name of a required document but does not begin with it. Check the file and rename it.',
  evidence: item.files.map((file) => citeFile(file, delivery)),
});

function otherLocation(location: string | undefined, evidence: Evidence | undefined): Reason[] {
  if (location === undefined || location === 'ISSUE_ATTACHMENTS') return [];
  return [{
    code: 'UNSUPPORTED_LOCATION', role: 'documentPolicy', field: 'documentsLocation', evidence: evidence ? [evidence] : [],
    message: 'The policy keeps the documents somewhere this check cannot read. Supported: ISSUE_ATTACHMENTS.',
  }];
}
