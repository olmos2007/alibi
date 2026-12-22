import React, { useRef, useState } from 'react';
import { invoke } from '@forge/bridge';
import ForgeReconciler, {
  Box, Button, Code, ErrorMessage, Heading, HelperMessage, Inline, Label, Link, LoadingButton, Lozenge, RadioGroup,
  SectionMessage, Select, Stack, Strong, Text, Textfield, useProductContext,
} from '@forge/react';
import type { AuditReport } from '../core/runAudit';
import type { AsOf, CheckCode, Comparison, Evidence } from '../core/types';
import { answerIf } from '../core/whatIf';
import type { PanelAnswer } from '../panel/request';
import {
  CHECK_VIEW, evidenceValue, fieldLabel, formatMoment, paymentMoments, simulationView, sourceLine, STATUS_VIEW, thenAndNow, timeline,
} from './view';

type ReferenceKind = 'jira' | 'confluence';

interface CheckOption {
  value: CheckCode;
  label: string;
}

const CHECK_OPTIONS: CheckOption[] = (Object.keys(CHECK_VIEW) as CheckCode[]).map((value) => ({ value, label: CHECK_VIEW[value].option }));

const App = () => {
  const context = useProductContext();
  const issueKey = (context?.extension as { issue?: { key?: string } } | undefined)?.issue?.key;
  if (!issueKey) return <Text>Loading the issue…</Text>;
  // A new key makes a new panel: nothing found for one issue can stay on screen for another.
  return <AuditPanel key={issueKey} issueKey={issueKey} />;
};

const AuditPanel = ({ issueKey }: { issueKey: string }) => {
  const [check, setCheck] = useState<CheckCode>('C01');
  const [chosenKind, setKind] = useState<ReferenceKind>('jira');
  const [page, setPage] = useState('');
  const [reference, setReference] = useState('');
  const [optionalReference, setOptionalReference] = useState('');
  const [running, setRunning] = useState(false);
  const [report, setReport] = useState<AuditReport | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const run = useRef(0);
  const view = CHECK_VIEW[check];
  const kind = view.pageOnly ? 'confluence' : chosenKind;
  // One record may hold several policies, so its key stays when the check changes. A check that can do without a
  // reference record, or that needs a page, has a field of its own.
  const [entered, setEntered] = view.optional ? [optionalReference, setOptionalReference]
    : view.pageOnly ? [page, setPage] : [reference, setReference];

  /** Drops the shown result and any answer still on its way. */
  const reset = () => {
    run.current += 1;
    setReport(null);
    setProblem(null);
    setRunning(false);
  };

  const audit = async () => {
    reset();
    const current = run.current;
    setRunning(true);
    try {
      const answer = (await invoke('runAudit', { check, referenceKind: kind, reference: entered })) as PanelAnswer;
      if (run.current !== current) return;
      if (answer.ok) setReport(answer.report);
      else setProblem(answer.message);
    } catch {
      if (run.current === current) setProblem('The check did not run. Nothing was compared. Try again.');
    }
    if (run.current === current) setRunning(false);
  };

  return (
    <Stack space="space.200">
      <Stack space="space.100">
        <Label labelFor="check">Check</Label>
        <Select
          inputId="check"
          name="check"
          isSearchable={false}
          options={CHECK_OPTIONS}
          value={CHECK_OPTIONS.find((option) => option.value === check)}
          onChange={(option: CheckOption) => {
            reset();
            setCheck(option.value);
          }}
        />
        <Text>{view.intro(issueKey)}</Text>
      </Stack>
      <Stack space="space.100">
        {!view.pageOnly && <Label id="reference-kind-label" labelFor="reference-kind">{view.reference}</Label>}
        {!view.pageOnly && (
          <RadioGroup
            name="reference-kind"
            aria-labelledby="reference-kind-label"
            value={kind}
            options={[
              { name: 'reference-kind', value: 'jira', label: 'In a Jira issue' },
              { name: 'reference-kind', value: 'confluence', label: 'On a Confluence page' },
            ]}
            onChange={(event) => {
              reset();
              setKind(event.target.value === 'confluence' ? 'confluence' : 'jira');
              setReference('');
              setOptionalReference('');
            }}
          />
        )}
        <Label labelFor="reference">
          {kind === 'jira' ? 'Issue key or link' : view.pageOnly ? `${view.reference}: id or link` : 'Page id or link'}
        </Label>
        <Textfield
          id="reference"
          name="reference"
          value={entered}
          placeholder={kind === 'jira' ? 'FIN-101' : 'https://your-site.atlassian.net/wiki/spaces/…/pages/…'}
          onChange={(event) => {
            reset();
            setEntered(String(event.target.value ?? ''));
          }}
        />
        {view.optional && <HelperMessage>{view.optional}</HelperMessage>}
        {problem && <ErrorMessage>{problem}</ErrorMessage>}
        <Inline>
          <LoadingButton appearance="primary" isLoading={running} isDisabled={!view.optional && entered.trim() === ''} onClick={audit}>
            {report ? 'Run again' : 'Run Evidence Audit'}
          </LoadingButton>
        </Inline>
      </Stack>
      {report && <Result report={report} />}
    </Stack>
  );
};

const Result = ({ report }: { report: AuditReport }) => {
  const [details, setDetails] = useState(false);
  const view = STATUS_VIEW[report.status];
  return (
    <Stack space="space.200">
      <SectionMessage appearance={view.message} title={report.headline}>
        <Stack space="space.100">
          <Inline space="space.100" alignBlock="center">
            <Lozenge appearance={view.lozenge}>{view.label}</Lozenge>
            <Text>{report.rule.code}</Text>
          </Inline>
          {report.failures.map((failure) => <Text key={failure.role}>{failure.message}</Text>)}
          <Text>{report.nextStep}</Text>
        </Stack>
      </SectionMessage>

      {report.asOf && report.comparison && <OverTime asOf={report.asOf} comparison={report.comparison} />}
      {report.asOf && <Simulation key={report.auditId} asOf={report.asOf} />}

      {report.evidence.map((item, index) => <EvidenceCard key={index} item={item} report={report} />)}

      {report.reasons.map((reason, index) => (
        <Stack key={index} space="space.100">
          <Text><Strong>{reason.message}</Strong></Text>
          {reason.evidence.map((item, i) => <EvidenceCard key={i} item={item} report={report} />)}
        </Stack>
      ))}

      <Inline>
        <Button appearance="subtle" spacing="compact" onClick={() => setDetails(!details)}>
          {details ? 'Hide details' : 'Show details'}
        </Button>
      </Inline>
      {details && <Details report={report} />}
    </Stack>
  );
};

const OverTime = ({ asOf, comparison }: { asOf: AsOf; comparison: Comparison }) => (
  <Stack space="space.150">
    <Inline space="space.150" shouldWrap>
      {thenAndNow(asOf, comparison).map((view) => (
        <Box key={view.title} padding="space.150" backgroundColor="elevation.surface.sunken">
          <Stack space="space.050">
            <Text><Strong>{view.title}</Strong></Text>
            <Text>Limit {view.limit}</Text>
            <Inline><Lozenge appearance={view.lozenge}>{view.verdict}</Lozenge></Inline>
          </Stack>
        </Box>
      ))}
    </Inline>
    <Stack space="space.050">
      <Heading size="xsmall">What happened, in order</Heading>
      {timeline(asOf).map((row) => (
        <Inline key={`${row.at} ${row.what}`} space="space.100" alignBlock="center" shouldWrap>
          <Box><Text>{row.at}</Text></Box>
          <Box><Text>{row.kind === 'other' ? `${row.what}: ${row.amount}` : <Strong>{row.what}: {row.amount}</Strong>}</Text></Box>
          {row.kind === 'inForce' && <Lozenge appearance="inprogress">In force at the payment</Lozenge>}
        </Inline>
      ))}
    </Stack>
  </Stack>
);

interface NumberOption {
  value: number;
  label: string;
}

const NOTHING: NumberOption = { value: 0, label: 'Nothing' };

/** Lets a reviewer try to break the result. It works on a copy of the facts and changes no record. */
const Simulation = ({ asOf }: { asOf: AsOf }) => {
  const [open, setOpen] = useState(false);
  const [amount, setAmount] = useState(asOf.amount);
  const moments = paymentMoments(asOf);
  const [moment, setMoment] = useState(moments[0]!);
  const versions: NumberOption[] = [NOTHING, ...asOf.steps.map((step) => ({ value: step.version, label: `Version ${step.version}` }))];
  const [without, setWithout] = useState(NOTHING);
  if (!open) {
    return (
      <Inline>
        <Button spacing="compact" onClick={() => setOpen(true)}>Challenge this result</Button>
      </Inline>
    );
  }
  const answer = answerIf(asOf, { amount, paidAt: moment.value, ...(without.value ? { without: without.value } : {}) });
  const view = simulationView(answer, asOf.currency);
  return (
    <Box padding="space.150" backgroundColor="color.background.discovery">
      <Stack space="space.100">
        <Heading size="xsmall">Simulation: change one fact and see what still holds</Heading>
        <Inline space="space.100" alignBlock="center" shouldWrap>
          <Lozenge appearance="new">Simulation</Lozenge>
          <Lozenge appearance={view.lozenge}>{view.verdict}</Lozenge>
        </Inline>
        <Text><Strong>{view.title}</Strong></Text>
        <Label labelFor="simulated-amount">Amount of the payment</Label>
        <Textfield id="simulated-amount" name="simulated-amount" value={amount} onChange={(event) => setAmount(String(event.target.value ?? ''))} />
        <Label labelFor="simulated-moment">Moment of the payment</Label>
        <Select inputId="simulated-moment" name="simulated-moment" isSearchable={false} options={moments} value={moment}
          onChange={(option: { value: string; label: string }) => setMoment(option)} />
        <Label labelFor="left-out">Evidence to leave out</Label>
        <Select inputId="left-out" name="left-out" isSearchable={false} options={versions} value={without}
          onChange={(option: NumberOption) => setWithout(option)} />
        <HelperMessage>The records are not changed, and this is not a result of the audit.</HelperMessage>
        <Inline>
          <Button spacing="compact" appearance="subtle" onClick={() => {
            setAmount(asOf.amount);
            setMoment(moments[0]!);
            setWithout(NOTHING);
            setOpen(false);
          }}>Close the simulation</Button>
        </Inline>
      </Stack>
    </Box>
  );
};

const EvidenceCard = ({ item, report }: { item: Evidence; report: AuditReport }) => (
  <Box padding="space.150" backgroundColor="elevation.surface.sunken">
    <Stack space="space.050">
      {/* Boxes, because Jira puts a space above a text that directly follows another one. */}
      <Inline space="space.100" spread="space-between" alignBlock="baseline">
        <Box><Text>{fieldLabel(item.field)}</Text></Box>
        <Box><Text><Strong>{evidenceValue(item, report)}</Strong></Text></Box>
      </Inline>
      <Text><Code>{item.fragment}</Code></Text>
      <Text>
        <Link href={item.url} openNewTab>{sourceLine(item)}</Link> · {item.location}
      </Text>
    </Stack>
  </Box>
);

const Details = ({ report }: { report: AuditReport }) => (
  <Stack space="space.100">
    <Heading size="xsmall">How this was checked</Heading>
    <Text>{report.rule.title}: rule {report.rule.code}, version {report.rule.version}.</Text>
    {report.details.map((line) => <Text key={line}>{line}</Text>)}
    <Text>
      Checked {formatMoment(report.checkedAt)}. Reading the records took {report.timings.loadMs} ms, the calculation {report.timings.evaluateMs} ms.
    </Text>
    <Heading size="xsmall">Limits of this check</Heading>
    {report.limitations.map((limitation) => <Text key={limitation}>{limitation}</Text>)}
    <Text>Check id: {report.auditId}</Text>
  </Stack>
);

ForgeReconciler.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
