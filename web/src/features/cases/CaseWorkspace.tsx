import { AutomationPanel } from '../automation/AutomationPanel';
import { useEffect, useRef, useState, type ReactElement, type RefObject } from 'react';
import { api, APIError, request } from '../../api/client';
import { useResource } from '../../api/useResource';
import { caseSchema, eventsSchema, type Case, type Command } from './contracts';
import { MemberReview } from '../clusters/MemberReview';
import { ClusterWorkspace } from '../clusters/ClusterWorkspace';
import { SignalDetail } from '../leads/SignalDetail';
import { ProviderDossiers } from '../providers/ProviderDossiers';
import { EvidenceRequests, type RequestEditor } from './EvidenceRequests';
import { InvestigationAssessment } from './InvestigationAssessment';
import { IndependentReview } from './IndependentReview';
import { DraftTrial } from '../playbook/DraftTrial';
import { DeepDive } from '../deepDive/DeepDive';
import { ExportPanel } from './ExportPanel';

import './case-flow.css';

type Props = {
  caseId: string;
  onCaseUpdated?: () => void;
  onWorklist?: () => void;
  headingRef?: RefObject<HTMLHeadingElement | null>;
};

export function CaseWorkspace({ caseId, onCaseUpdated, onWorklist, headingRef }: Props): ReactElement {
  const localHeading = useRef<HTMLHeadingElement>(null);
  const heading = headingRef ?? localHeading;
  const reasonField = useRef<HTMLTextAreaElement>(null);
  const evidence = useRef<HTMLDivElement>(null);
  const requests = useRef<HTMLDivElement>(null);
  const assessment = useRef<HTMLDivElement>(null);
  const independent = useRef<HTMLDivElement>(null);
  const notes = useRef<HTMLHeadingElement>(null);
  const decision = useRef<HTMLHeadingElement>(null);
  const history = useRef<HTMLHeadingElement>(null);
  const exportsPanel = useRef<HTMLDivElement>(null);
  const feedback = useRef<HTMLDivElement>(null);
  const [qualified, setQualified] = useState(false);
  const initial = useResource(caseId, (signal) =>
    request('/v1/cases/' + encodeURIComponent(caseId), caseSchema, { signal }),
  );
  const identity = useResource('identity', (signal) => api.session(signal));
  const [value, setValue] = useState<Case>();
  const [after, setAfter] = useState(0);
  const [auditAttempt, setAuditAttempt] = useState(0);
  const audit = useResource(JSON.stringify([caseId, after, auditAttempt]), (signal) =>
    request(
      '/v1/cases/' +
        encodeURIComponent(caseId) +
        '/events?' +
        new URLSearchParams({ after: String(after), limit: '100' }),
      eventsSchema,
      { signal },
    ),
  );
  const [note, setNote] = useState('');
  const [interpretation, setInterpretation] = useState('');
  const [evidenceRequest, setEvidenceRequest] = useState('');
  const [reason, setReason] = useState('');
  const [correction, setCorrection] = useState('');
  const [assignee, setAssignee] = useState('');
  const [attach, setAttach] = useState('');
  const [conclusion, setConclusion] = useState('');
  const [disposition, setDisposition] = useState('');
  const [duplicate, setDuplicate] = useState('');
  const [selected, setSelected] = useState('');
  const [priority, setPriority] = useState('');
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [latestLoaded, setLatestLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [invalidated, setInvalidated] = useState(false);
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState<Command>();
  const reapply = useRef<HTMLButtonElement>(null);
  const drafts = useRef({ note, interpretation, evidenceRequest, correction });
  drafts.current = { note, interpretation, evidenceRequest, correction };
  const sentDraft = useRef('');
  const requestEditor = useRef<RequestEditor>(null);
  useEffect(() => {
    if (initial.data) {
      setValue(initial.data);
    }
  }, [initial.data]);
  useEffect(() => {
    if (value) heading.current?.focus();
  }, [value === undefined]);
  async function reload(isConflict = false) {
    setBusy(true);
    setError('');
    try {
      const latest = await request('/v1/cases/' + encodeURIComponent(caseId), caseSchema);
      setValue(latest);
      setPriority('');
      setDisposition('');
      setDuplicate('');
      onCaseUpdated?.();
      setAuditAttempt((n) => n + 1);
      setLatestLoaded(isConflict);
      setNotice('Latest case version ' + latest.version + ' loaded.');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (latestLoaded) reapply.current?.focus();
  }, [latestLoaded]);
  useEffect(() => {
    if (error) feedback.current?.focus();
  }, [error]);
  async function send(command: Command) {
    setBusy(true);
    setError('');
    setPending(command);
    try {
      const { type, ...upload } = command;
      const result = await request(
        '/v1/cases/' + encodeURIComponent(caseId) + (type === 'attach_supplement' ? '/supplements' : '/events'),
        caseSchema,
        { method: 'POST', body: JSON.stringify(type === 'attach_supplement' ? upload : command) },
      );
      setReason((current) => (current === command.reason ? '' : current));
      if (type === 'set_priority') setPriority('');
      if (type === 'assign') setAssignee('');
      if (type === 'attach_signal') setAttach('');
      if (type === 'request_external_readiness') setConclusion('');
      if (type === 'close' || type === 'reopen') {
        setDisposition('');
        setDuplicate('');
      }
      setInvalidated(
        value?.state === 'ready_for_external_review' && result.state === 'in_review' && type !== 'return_to_review',
      );
      setValue(result);
      onCaseUpdated?.();
      setPending(undefined);
      setConflict(false);
      setLatestLoaded(false);
      setNotice('Command recorded at case version ' + result.version);
      setAuditAttempt((n) => n + 1);
      if (command.type === 'add_note' && JSON.stringify(drafts.current) === sentDraft.current) {
        setNote('');
        setInterpretation('');
        setEvidenceRequest('');
        setCorrection('');
      }
    } catch (e) {
      const failure = e as APIError;
      setError(failure.message);
      if (failure.status === 412) {
        setConflict(true);
        setLatestLoaded(false);
      } else if (failure.status < 500) setPending(undefined);
    } finally {
      setBusy(false);
    }
  }
  function act(type: string, parameters: Record<string, unknown> = {}) {
    if (type === 'add_note') sentDraft.current = JSON.stringify(drafts.current);
    void send({
      command_id: crypto.randomUUID(),
      type,
      expected_version: value!.version,
      reason,
      evidence_refs: [
        ...(value!.oig_refs ?? []).map((item) => item.bundle_id),
        ...value!.signals.map((item) => item.bundle_id),
        ...(value!.cluster_refs ?? []).map((item) => item.bundle_id),
        ...(value!.provider_refs ?? []).map((item) => item.bundle_id),
        ...(value!.supplements ?? []).map((item) => item.supplement_id),
      ],
      parameters,
    });
  }
  if (initial.loading) return <p role="status">Loading case…</p>;
  if (initial.error && !value)
    return (
      <p role="alert">
        {initial.error.message}
        <button onClick={initial.retry}>Retry case</button>
      </p>
    );
  if (!value) return <p role="status">Loading case projection…</p>;
  const person = identity.data?.principal;
  const canEdit =
    !!person &&
    person.sub === value.assignee &&
    person.roles.some((role) => role === 'analyst' || role === 'reviewer');
  const canExport = person?.roles.some((role) => role === 'analyst' || role === 'reviewer');
  const canManage = canEdit || !!person?.roles.includes('administrator');
  const canClaim = !!canExport && !value.assignee;
  const canApprove =
    !!person?.roles.includes('reviewer') &&
    !!value.readiness &&
    person.sub !== value.readiness.submitter &&
    value.state === 'in_review';
  const canMemberReview =
    !!person?.roles.includes('reviewer') && value.state === 'in_review' && !!value.cluster_refs?.length;
  const disabled = busy || !!pending || !reason.trim();
  const noteText = [
    note.trim() ? 'Factual observation: ' + note : '',
    interpretation.trim() ? 'Interpretation: ' + interpretation : '',
    evidenceRequest.trim() ? 'Evidence request: ' + evidenceRequest : '',
  ]
    .filter(Boolean)
    .join('\n');

  const exclusion = !!value.oig_refs?.length;
  const provider = !!value.provider_refs?.length || exclusion;
  const episode = value.provider_refs?.some((p) => p.scope.cohort === 'deep-dive-97530');
  const findings = [value.deep_summary?.identifiers?.status, value.deep_summary?.volume?.status];
  const needsFindings =
    episode && (value.deep_verified === false || findings.some((f) => f !== 'explained' && f !== 'data_defect'));
  const needsReview = provider && !qualified;
  const canAct = canClaim || canManage || canApprove || canMemberReview;
  const currentPriority = value.priority ?? 'normal';
  const invalidDuplicate =
    disposition === 'duplicate' &&
    (!/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(duplicate) ||
      duplicate.toLowerCase() === value.case_id.toLowerCase());
  const offered = [
    'no_issue',
    'data_defect',
    'duplicate',
    'insufficient_evidence',
    'further_review',
    'referred',
  ].filter((d) => d !== 'no_issue' || !episode || findings.every((f) => f === 'explained'));
  function nextStep() {
    if (canApprove && needsReview)
      return 'Check the case-wide first passes and your verified identity before approving readiness.';
    if (canApprove)
      return 'Check the frozen evidence and conclusion before approving readiness. Withhold approval if support is missing.';
    if (canClaim) return 'Check the history, then claim the case to take ownership.';
    if (!canEdit) {
      if (canMemberReview) return 'Review the cluster members separately and record any contrary evidence.';
      if (provider && person?.roles.includes('reviewer'))
        return episode
          ? 'Check your assignment. Line opinions and case-wide first passes are separate decisions.'
          : 'Choose First passes to check your assignment and submit a private opinion if eligible.';
      return canManage
        ? 'Manage the assignment and priority. The assignee records findings.'
        : 'Review the evidence and history. Only the assignee can edit the investigation.';
    }
    switch (value!.state) {
      case 'open':
        return 'Check the pinned evidence for scope and duplicates. Triage the case if it warrants investigation.';
      case 'triaged':
        return 'Start review, then test alternative explanations and document missing records.';
      case 'closed':
        return 'Check the disposition and history. Reopen for review if new information changes the finding.';
      case 'ready_for_external_review':
        return 'Check the approved evidence before handoff. A material change requires a fresh review.';
      case 'in_review':
        if (value!.readiness)
          return 'A separate reviewer must check the frozen evidence. A material change will cancel the request.';
        if (needsFindings)
          return 'Resolve both 97530 questions and verify supporting records before closure or readiness.';
        if (needsReview)
          return 'Record the assessment and check independent review and identity requirements before requesting readiness.';
        return 'Document findings and outstanding requests. Choose a disposition or submit the evidence for a second review.';
    }
  }
  return (
    <section aria-label="Case workspace" className="case-flow">
      <h1 ref={heading} tabIndex={-1}>
        Case workspace · {value.title}
      </h1>
      <div className="case-meta">
        <p data-testid="case-id">Case ID: {value.case_id}</p>
        <p>State: {value.state}</p>
        <p>Assignee: {value.assignee || 'Unassigned'}</p>
        <p>Operational priority: {currentPriority}</p>
        <p>Case version: {value.version}</p>
        <p>Disposition: {value.disposition ?? 'Not recorded'}</p>
      </div>
      <nav aria-label="Case sections" className="case-jumps">
        {onWorklist && <button onClick={onWorklist}>Back to worklist</button>}
        <button onClick={() => heading.current?.focus()}>Overview</button>
        {canAct && (
          <button onClick={() => reasonField.current?.focus()}>
            {reason.trim() ? 'Edit rationale' : 'Enter rationale'}
          </button>
        )}
        <button onClick={() => evidence.current?.focus()}>Pinned evidence</button>
        <button onClick={() => requests.current?.focus()}>Requests</button>
        {provider && !exclusion && <button onClick={() => assessment.current?.focus()}>Assessment</button>}
        {provider && <button onClick={() => independent.current?.focus()}>First passes</button>}
        <button onClick={() => notes.current?.focus()}>Notes</button>
        <button onClick={() => decision.current?.focus()}>Decision</button>
        <button onClick={() => history.current?.focus()}>History</button>
        {canExport && <button onClick={() => exportsPanel.current?.focus()}>Exports</button>}
      </nav>
      <div className="case-guide">
        {!identity.loading && !identity.error && (
          <p>
            <strong>Next step</strong> {nextStep()}
          </p>
        )}
        {identity.error && (
          <p role="alert">
            {identity.error.message}
            <button onClick={identity.retry}>Retry identity</button>
          </p>
        )}
        {canAct && (
          <>
            <label>
              Decision rationale
              <textarea
                ref={reasonField}
                aria-describedby="reason-help"
                maxLength={10000}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
            <p id="reason-help">
              Enter a fresh reason before saving a case action, note or request.
              {provider && ' Independent reviews use their own rationale.'}
            </p>
          </>
        )}
        {canClaim && (
          <button disabled={disabled} onClick={() => act('claim')}>
            Claim case
          </button>
        )}
        {canEdit && (
          <>
            {value.state === 'open' && (
              <button disabled={disabled} onClick={() => act('triage')}>
                Triage case
              </button>
            )}
            {value.state === 'triaged' && (
              <button disabled={disabled} onClick={() => act('start_review')}>
                Start review
              </button>
            )}
            {value.state === 'closed' && (
              <button disabled={disabled} onClick={() => act('reopen')}>
                Reopen case
              </button>
            )}
            {value.state === 'ready_for_external_review' && (
              <button disabled={disabled} onClick={() => act('return_to_review')}>
                Return to review
              </button>
            )}
          </>
        )}
        <button disabled={busy || !!pending} onClick={() => void reload()}>
          Reload case
        </button>
      </div>
      <div ref={feedback} tabIndex={-1} className="case-feedback">
        {notice && <p role="status">{notice}</p>}
        {busy && <p role="status">Saving or loading case…</p>}
        {error && <p role="alert">{error}</p>}
        {conflict && (
          <>
            <p>
              Your draft remains unsaved. Compare the latest case and its audit.{' '}
              {pending?.type === 'add_note'
                ? 'Reapply the original note only if it still fits.'
                : 'Cancel the stale command and make a new decision.'}
            </p>
            <button disabled={busy} onClick={() => void reload(true)}>
              Load latest case
            </button>
            {latestLoaded && (
              <>
                {pending?.type === 'add_note' && canEdit && (
                  <button
                    ref={reapply}
                    disabled={busy}
                    onClick={() =>
                      void send({ ...pending, command_id: crypto.randomUUID(), expected_version: value.version })
                    }
                  >
                    Reapply review note
                  </button>
                )}
                <button
                  disabled={busy}
                  onClick={() => {
                    setReason('');
                    setPending(undefined);
                    setConflict(false);
                    setLatestLoaded(false);
                    setNotice('Previous command cancelled. Check the current evidence before saving.');
                  }}
                >
                  Cancel stale command
                </button>
              </>
            )}
          </>
        )}
        {pending && !conflict && (
          <button disabled={busy} onClick={() => void send(pending)}>
            Retry original command
          </button>
        )}
      </div>
      {canManage && (
        <div className="case-management">
          <label>
            New assignee
            <input maxLength={256} value={assignee} onChange={(event) => setAssignee(event.target.value)} />
          </label>
          <button
            disabled={disabled || !assignee.trim() || assignee.trim() === value.assignee}
            onClick={() => act('assign', { assignee: assignee.trim() })}
          >
            Assign case
          </button>
          <button disabled={disabled || !value.assignee} onClick={() => act('unassign')}>
            Unassign case
          </button>
          <label>
            Operational priority
            <select value={priority || currentPriority} onChange={(event) => setPriority(event.target.value)}>
              {['normal', 'low', 'high', 'urgent'].map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </label>
          <button
            disabled={disabled || !priority || priority === currentPriority}
            onClick={() => act('set_priority', { priority })}
          >
            Set case priority
          </button>
        </div>
      )}
      {!exclusion && <AutomationPanel caseId={caseId} version={value.version} onSaved={() => void reload()}/>}
      <div role="group" aria-label="Pinned case evidence" ref={evidence} tabIndex={-1}>
        <h2>Pinned evidence</h2>
        <p>Changing the analytical snapshot leaves these case records unchanged.</p>
        {episode && (
          <DeepDive key={'episode-' + caseId} caseId={caseId} version={value.version} onChange={() => reload()} />
        )}
        {value.oig_refs?.map(pin => <p key={pin.bundle_id}>OIG · {pin.tag} · {pin.roles.join(' + ')} · {pin.months.length} months · {pin.codes.join(', ')}</p>)}
        {value.signals.map((item) => (
          <div key={item.signal_id}>
            <p>Pinned snapshot: {item.snapshot_id}</p>
            <p>Pinned bundle: {item.bundle_id}</p>
            <p>
              {item.scope.program} · {item.scope.provider_role} · {item.scope.dataset} · {item.signal.start_month} –{' '}
              {item.signal.end_month}
            </p>
            <button onClick={() => setSelected(item.signal_id)}>
              Inspect attached {item.signal.subject.code} through {item.signal.end_month}
            </button>
          </div>
        ))}
        {value.cluster_refs?.map((item) => (
          <div key={item.snapshot_id}>
            <p>Pinned cluster snapshot: {item.snapshot_id}</p>
            <ClusterWorkspace pinnedSnapshot={item.snapshot_id} />
          </div>
        ))}
        {value.provider_refs?.map((item) => (
          <ProviderDossiers
            key={item.dossier_id}
            pinnedDossier={item.dossier_id}
            onPrepareRequest={
              canEdit && !busy && !pending && value.state !== 'closed'
                ? (suggestion) => requestEditor.current?.prepare(suggestion)
                : undefined
            }
          />
        ))}
        {selected && <SignalDetail key={selected} signalId={selected} />}
        {value.state === 'in_review' &&
          person &&
          value.cluster_refs?.map(
            (item) =>
              (canEdit || canMemberReview) && (
                <MemberReview
                  key={item.snapshot_id}
                  snapshot={item.snapshot_id}
                  members={item.bundle.assessment.members}
                  facts={item.bundle.assessment.member_fact_ids}
                  disabled={disabled}
                  onRecord={(params) => act('record_cluster_assessment', params)}
                />
              ),
          )}
        {canEdit && !episode && !exclusion && (
          <>
            <p>Signals can be attached to multiple cases. Check related investigations before attaching a signal.</p>
            <label>
              Signal ID to attach
              <input value={attach} onChange={(event) => setAttach(event.target.value)} />
            </label>
            <button
              disabled={
                disabled || !/^[0-9a-f]{64}$/.test(attach) || value.signals.some((s) => s.signal_id === attach)
              }
              onClick={() => act('attach_signal', { signal_id: attach })}
            >
              Attach signal
            </button>
          </>
        )}
      </div>
      <div role="group" aria-label="Case records" ref={requests} tabIndex={-1}>
        <EvidenceRequests
          editor={requestEditor}
          caseId={caseId}
          requests={value.evidence_requests ?? []}
          supplements={value.supplements ?? []}
          canEdit={canEdit}
          disabled={disabled}
          scopes={person?.data_scopes ?? []}
          onCommand={act}
        />
      </div>
      {provider && (
        <>
          {!exclusion && <div role="group" aria-label="Provider assessment" ref={assessment} tabIndex={-1}>
            <InvestigationAssessment
              value={value}
              canEdit={canEdit && ['in_review', 'ready_for_external_review'].includes(value.state)}
              disabled={disabled}
              onCommand={act}
            />
          </div>}
          <div role="group" aria-label="Case-wide review" ref={independent} tabIndex={-1}>
            <IndependentReview
              key={caseId}
              value={value}
              person={person}
              onReload={() => reload()}
              refreshKey={auditAttempt}
              onQualification={setQualified}
            />
          </div>
          {identity.data?.draft_trial && canEdit && value.state === 'in_review' && !!value.provider_refs?.length && (
            <DraftTrial key={value.case_id + ':' + value.version} caseId={value.case_id} version={value.version} />
          )}
        </>
      )}
      <h2 ref={notes} tabIndex={-1}>
        Review notes
      </h2>
      <p>
        Save before switching cases or signing out. Keep facts separate from interpretation. Use tracked requests for
        status and responses.
      </p>
      {value.notes.map((item) => (
        <article key={item.sequence}>
          <p>{item.note}</p>
          <p>
            Event {item.sequence} · {item.actor}
            {item.corrects_sequence !== null && ` · corrects event ${item.corrects_sequence}`}
          </p>
        </article>
      ))}
      {canEdit && (
        <>
          <div className="case-note-fields">
            <label>
              Review note
              <textarea maxLength={7000} value={note} onChange={(event) => setNote(event.target.value)} />
            </label>
            <label>
              Interpretation
              <textarea
                maxLength={1500}
                value={interpretation}
                onChange={(event) => setInterpretation(event.target.value)}
              />
            </label>
            <label>
              Evidence request
              <textarea
                maxLength={1000}
                value={evidenceRequest}
                onChange={(event) => setEvidenceRequest(event.target.value)}
              />
            </label>
            <label>
              Corrects event sequence
              <input
                type="number"
                min="1"
                max={value.last_event_sequence}
                value={correction}
                onChange={(event) => setCorrection(event.target.value)}
              />
            </label>
          </div>
          <button
            disabled={disabled || !noteText || noteText.length > 10000}
            onClick={() =>
              act('add_note', { note: noteText, corrects_sequence: correction ? Number(correction) : null })
            }
          >
            Save review note
          </button>
        </>
      )}
      <h2 ref={decision} tabIndex={-1}>
        Readiness and disposition
      </h2>
      <p>Readiness and a referred disposition record decisions here. Neither sends a referral.</p>
      {needsFindings && (
        <p>
          Closure and readiness require current verification and a supported explanation or data defect for both 97530
          questions. Choose no issue only when both are explained.
        </p>
      )}
      {needsReview && value.state === 'in_review' && (
        <p>
          Readiness requires a current, qualified independent review and a verified identity. Check First passes for
          details.
        </p>
      )}
      {value.readiness && (
        <>
          <p>Frozen evidence basis: {value.readiness.basis_hash}</p>
          <p>Conclusion: {value.readiness.conclusion}</p>
          <p>
            {value.state === 'ready_for_external_review'
              ? value.provider_refs?.length
                ? 'Readiness approval recorded; current qualification is shown in independent review'
                : 'Readiness approved'
              : 'Awaiting a distinct reviewer'}{' '}
            · submitted by {value.readiness.submitter}
          </p>
        </>
      )}
      {canApprove && (
        <button
          disabled={disabled || needsFindings || needsReview}
          onClick={() => act('approve_readiness', { basis_hash: value.approval_basis_hash })}
        >
          Approve readiness
        </button>
      )}
      {invalidated && <p role="status">Readiness approval invalidated by material change</p>}
      {canEdit && value.state === 'in_review' && (
        <div>
          <label>
            Readiness conclusion
            <textarea maxLength={10000} value={conclusion} onChange={(event) => setConclusion(event.target.value)} />
          </label>
          <button
            disabled={disabled || !conclusion.trim() || needsFindings || needsReview}
            onClick={() => act('request_external_readiness', { conclusion })}
          >
            {value.readiness ? 'Replace readiness request' : 'Request second review'}
          </button>
        </div>
      )}
      {canEdit && ['open', 'in_review', 'ready_for_external_review'].includes(value.state) && (
        <div>
          <label>
            Disposition
            <select value={disposition} onChange={(event) => setDisposition(event.target.value)}>
              <option value="">Choose a disposition</option>
              {offered.map((d) => (
                <option key={d} value={d}>
                  {d.replaceAll('_', ' ')}
                </option>
              ))}
            </select>
          </label>
          {disposition === 'duplicate' && (
            <>
              <label>
                Duplicate case ID
                <input value={duplicate} onChange={(event) => setDuplicate(event.target.value)} />
              </label>
              {invalidDuplicate && <p>Enter the full ID of a different case you can access.</p>}
            </>
          )}
          <button
            disabled={disabled || needsFindings || !offered.includes(disposition) || invalidDuplicate}
            onClick={() =>
              act('close', { disposition, duplicate_case_id: disposition === 'duplicate' ? duplicate : null })
            }
          >
            Close case
          </button>
        </div>
      )}
      <h2 ref={history} tabIndex={-1}>
        Audit history
      </h2>
      {audit.loading && <p role="status">Loading audit…</p>}
      {audit.error && (
        <p role="alert">
          {audit.error.message}
          <button onClick={audit.retry}>Retry audit</button>
        </p>
      )}
      {audit.data && (
        <>
          <table>
            <caption>Immutable decision events</caption>
            <thead>
              <tr>
                <th>Sequence</th>
                <th>Action</th>
                <th>Actor</th>
                <th>Rationale</th>
                <th>UTC time</th>
              </tr>
            </thead>
            <tbody>
              {audit.data.items.map((item) => (
                <tr key={item.sequence}>
                  <td>{item.sequence}</td>
                  <td>{item.type}</td>
                  <td>{item.actor}</td>
                  <td>{item.reason}</td>
                  <td>{new Date(item.occurred_at).toISOString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {audit.data.next_after !== null && (
            <button onClick={() => setAfter(audit.data!.next_after!)}>Next audit page</button>
          )}
          {after > 0 && <button onClick={() => setAfter(0)}>First audit page</button>}
        </>
      )}
      {canExport && (
        <div role="group" aria-label="Case packets" tabIndex={-1} ref={exportsPanel}>
          <ExportPanel caseId={caseId} caseVersion={value.version} />
        </div>
      )}
    </section>
  );
}
