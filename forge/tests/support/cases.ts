// The records of checks C02 to C05. Each builder returns the normal situation; tests change one fact at a time.
import { code, doc, FakeSite, record, table } from './site';

type Fields = Record<string, unknown>;

export const APPROVER = '5b10ac8d82e05b22cc7d4ef5';
export const OTHER_PERSON = '712020:aaaaaaaa-0000-4000-8000-000000000001';
/** After every event below, so that the records describe the past. */
export const LATER = '2026-12-20T10:00:00.000+0500';

// --- C02 ---
export const payment = (changes: Fields = {}) =>
  record({ operation_id: 'OP-42', operation_type: 'supplier-payment', paid_at: '2026-12-15T11:00:00+05:00', ...changes });
export const approvalPolicy = (changes: Fields = {}) => record({
  approval_policy: {
    operation_type: 'supplier-payment', policy_status: 'APPROVED', effective_from: '2026-01-01T00:00:00+05:00',
    required_status: 'Approved', approver_ids: [APPROVER], ...changes,
  },
});
/** Created, sent to review at 08:00, approved at 10:00, all UTC+5. */
export const approvedAtTen = [
  { at: '2026-12-15T07:30:00.000+0500' },
  { at: '2026-12-15T08:00:00.000+0500', from: 'To Do', to: 'In Review' },
  { at: '2026-12-15T10:00:00.000+0500', by: APPROVER, from: 'In Review', to: 'Approved' },
];
export const paymentSite = (changes: Fields = {}, policy: Fields = {}) => new FakeSite()
  .issue('PAY-7', payment(changes), undefined, { updated: LATER })
  .history('PAY-7', ...approvedAtTen)
  .issue('PAY-1', approvalPolicy(policy));

// --- C03 ---
export const operation = (changes: Fields = {}) => record({
  operation_id: 'OP-42', started_at: '2026-12-15T09:00:00+05:00', completed_at: '2026-12-15T17:00:00+05:00', ...changes,
});
export const operationSite = (changes: Fields = {}) =>
  new FakeSite().issue('OPS-5', operation(changes), undefined, { updated: LATER });

// --- C04 ---
export const RUN_HEADER = ['Build', 'Test', 'Result', 'Finished at'];
export const run = (result: string, finishedAt: string, build = '1.4.2', test = 'payments-regression') => [build, test, result, finishedAt];
export const testReport = (...rows: string[][]) => doc(table(RUN_HEADER, ...rows));
export const CLOSED = {
  status: { name: 'Done', statusCategory: { key: 'done' } },
  statuscategorychangedate: '2026-12-15T18:00:00.000+0500',
  updated: LATER,
};
export const releaseSite = (rows: string[][], fields: Fields = {}, changes: Fields = {}) => new FakeSite()
  .issue('REL-3', record({ build_id: '1.4.2', required_test: 'payments-regression', ...changes }), undefined, { ...CLOSED, ...fields })
  .page('900', testReport(...rows), 'Test report');

// --- C05 ---
export const file = (filename: string, size = 2048, id = `9${filename.length}`) => ({ id, filename, size, created: LATER });
export const delivery = (changes: Fields = {}) =>
  record({ operation_id: 'OP-42', operation_type: 'supplier-payment', completed_at: '2026-12-15T17:00:00+05:00', ...changes });
export const documentPolicy = (changes: Fields = {}) => doc(code(JSON.stringify({
  document_policy: {
    operation_type: 'supplier-payment', policy_status: 'APPROVED', effective_from: '2026-01-01T00:00:00+05:00',
    required_documents: 'Acceptance act; Invoice', documents_location: 'ISSUE_ATTACHMENTS', ...changes,
  },
})));
export const deliverySite = (attachment: unknown, policy: Fields = {}, changes: Fields = {}) => new FakeSite()
  .issue('PAY-8', delivery(changes), undefined, { attachment, updated: LATER })
  .page('901', documentPolicy(policy), 'Document policy');
