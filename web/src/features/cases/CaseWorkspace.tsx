import {useEffect,useRef,useState,type ReactElement} from 'react';
import {api,APIError,request} from '../../api/client';
import {useResource} from '../../api/useResource';
import {caseSchema,eventsSchema,type Case,type Command} from './contracts';
import {MemberReview} from '../clusters/MemberReview';
import {ClusterWorkspace} from '../clusters/ClusterWorkspace';
import {SignalDetail} from '../leads/SignalDetail';
import {ProviderDossiers} from '../providers/ProviderDossiers';
import {EvidenceRequests,type RequestEditor} from './EvidenceRequests';
import {InvestigationAssessment} from './InvestigationAssessment';
import {IndependentReview} from './IndependentReview';
import {DraftTrial} from '../playbook/DraftTrial';
import {DeepDive} from '../deepDive/DeepDive';
import {ExportPanel} from './ExportPanel';

export function CaseWorkspace({caseId,onCaseUpdated}:{caseId:string,onCaseUpdated?:()=>void}):ReactElement{
 const initial=useResource(caseId,signal=>request('/v1/cases/'+encodeURIComponent(caseId),caseSchema,{signal}));
 const identity=useResource('identity',signal=>api.session(signal));
 const [value,setValue]=useState<Case>();const [after,setAfter]=useState(0);const [auditAttempt,setAuditAttempt]=useState(0);
 const audit=useResource(JSON.stringify([caseId,after,auditAttempt]),signal=>request('/v1/cases/'+encodeURIComponent(caseId)+'/events?'+new URLSearchParams({after:String(after),limit:'100'}),eventsSchema,{signal}));
 const [note,setNote]=useState('');const [interpretation,setInterpretation]=useState('');const [evidenceRequest,setEvidenceRequest]=useState('');const [reason,setReason]=useState('');const [correction,setCorrection]=useState('');const [assignee,setAssignee]=useState('');const [attach,setAttach]=useState('');const [conclusion,setConclusion]=useState('');const [disposition,setDisposition]=useState('no_issue');const [duplicate,setDuplicate]=useState('');const [selected,setSelected]=useState('');const [priority,setPriority]=useState('normal');
 const [error,setError]=useState('');const [conflict,setConflict]=useState(false);const [latestLoaded,setLatestLoaded]=useState(false);const [busy,setBusy]=useState(false);const [invalidated,setInvalidated]=useState(false);const [notice,setNotice]=useState('');
 const [pending,setPending]=useState<Command>();const heading=useRef<HTMLHeadingElement>(null);const reapply=useRef<HTMLButtonElement>(null);
 const drafts=useRef({note,interpretation,evidenceRequest,correction});drafts.current={note,interpretation,evidenceRequest,correction};
 const sentDraft=useRef('');
 const requestEditor=useRef<RequestEditor>(null);
 useEffect(()=>{if(initial.data){setValue(initial.data);}},[initial.data]);
 useEffect(()=>{if(value)heading.current?.focus();},[value===undefined]);
 async function reload(isConflict=false){setBusy(true);setError('');try{const latest=await request('/v1/cases/'+encodeURIComponent(caseId),caseSchema);setValue(latest);onCaseUpdated?.();setAuditAttempt(n=>n+1);setLatestLoaded(isConflict);setNotice('Latest case version '+latest.version+' loaded; compare the notes and audit before reapplying.');}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 useEffect(()=>{if(latestLoaded)reapply.current?.focus();},[latestLoaded]);
 async function send(command:Command){
  setBusy(true);setError('');setPending(command);
  try{
   const {type,...upload}=command;
   const result=await request('/v1/cases/'+encodeURIComponent(caseId)+(type==='attach_supplement'?'/supplements':'/events'),caseSchema,{method:'POST',body:JSON.stringify(type==='attach_supplement'?upload:command)});
   setInvalidated(value?.state==='ready_for_external_review'&&!!value.approval_basis_hash&&!result.approval_basis_hash);setValue(result);onCaseUpdated?.();setPending(undefined);setConflict(false);setLatestLoaded(false);setNotice('Command recorded at case version '+result.version);setAuditAttempt(n=>n+1);
   if(command.type==='add_note'&&JSON.stringify(drafts.current)===sentDraft.current){setNote('');setInterpretation('');setEvidenceRequest('');setCorrection('');}
  }catch(e){const failure=e as APIError;setError(failure.message);if(failure.status===412){setConflict(true);setLatestLoaded(false);}else if(failure.status<500)setPending(undefined);}finally{setBusy(false);}
 }
 function act(type:string,parameters:Record<string,unknown>={}){
  if(type==='add_note')sentDraft.current=JSON.stringify(drafts.current);
  void send({command_id:crypto.randomUUID(),type,expected_version:value!.version,reason,evidence_refs:[...value!.signals.map(item=>item.bundle_id),...(value!.cluster_refs??[]).map(item=>item.bundle_id),...(value!.provider_refs??[]).map(item=>item.bundle_id),...(value!.supplements??[]).map(item=>item.supplement_id)],parameters});
 }
 if(initial.loading)return <p role="status">Loading case…</p>;
 if(initial.error&&!value)return <p role="alert">{initial.error.message}<button onClick={initial.retry}>Retry case</button></p>;
 if(!value)return <p role="status">Loading case projection…</p>;
 const person=identity.data?.principal;const canEdit=!!person&&person.sub===value.assignee&&person.roles.some(role=>role==='analyst'||role==='reviewer');
 const canManage=canEdit||!!person?.roles.includes('administrator');
 const canClaim=!!person&&!value.assignee&&person.roles.some(role=>role==='analyst'||role==='reviewer');
 const canApprove=!!person?.roles.includes('reviewer')&&!!value.readiness&&person.sub!==value.readiness.submitter&&value.state==='in_review';
 const canMemberReview=!!person?.roles.includes('reviewer')&&value.state==='in_review'&&!!value.cluster_refs?.length;
 const disabled=busy||!!pending||!reason.trim();
 const noteText=[note.trim()?'Factual observation: '+note:'',interpretation.trim()?'Interpretation: '+interpretation:'',evidenceRequest.trim()?'Evidence request: '+evidenceRequest:''].filter(Boolean).join('\n');
 return <section aria-label="Case workspace"><h1 ref={heading} tabIndex={-1}>Case workspace · {value.title}</h1><p data-testid="case-id">Case ID: {value.case_id}</p><p>State: {value.state}</p><p>Assignee: {value.assignee||'Unassigned'}</p><p>Operational priority: {value.priority??'normal'}</p><p>Case version: {value.version}</p><p>Disposition: {value.disposition??'Not recorded'}</p>
 {value.provider_refs?.some(p=>p.scope.cohort==='deep-dive-97530')&&<DeepDive key={'episode-'+caseId} caseId={caseId} version={value.version} onChange={()=>reload()}/>}
 {value.signals.map(item=><div key={item.signal_id}><p>Pinned snapshot: {item.snapshot_id}</p><p>Pinned bundle: {item.bundle_id}</p><p>{item.scope.program} · {item.scope.provider_role} · {item.scope.dataset} · {item.signal.start_month} – {item.signal.end_month}</p><button onClick={()=>setSelected(item.signal_id)}>Inspect attached {item.signal.subject.code} through {item.signal.end_month}</button></div>)}
 {value.cluster_refs?.map(item=><div key={item.snapshot_id}><p>Pinned cluster snapshot: {item.snapshot_id}</p><ClusterWorkspace pinnedSnapshot={item.snapshot_id}/></div>)}
 {value.provider_refs?.map(item=><ProviderDossiers key={item.dossier_id} pinnedDossier={item.dossier_id}
   onPrepareRequest={canEdit&&!busy&&!pending&&value.state!=='closed'?suggestion=>requestEditor.current?.prepare(suggestion):undefined}/>)}
 {selected&&<SignalDetail key={selected} signalId={selected}/>}
 {value.state==='in_review'&&person&&value.cluster_refs?.map(item=>(canEdit||canMemberReview)&&<MemberReview key={item.snapshot_id} snapshot={item.snapshot_id} members={item.bundle.assessment.members} facts={item.bundle.assessment.member_fact_ids} disabled={disabled} onRecord={params=>act('record_cluster_assessment',params)}/>)}
 <p>Signals can be attached to multiple cases. Check related investigations before creating a duplicate.</p>
 {identity.error&&<p role="alert">{identity.error.message}<button onClick={identity.retry}>Retry identity</button></p>}
 {notice&&<p role="status">{notice}</p>}{busy&&<p role="status">Saving or loading case…</p>}{error&&<p role="alert">{error}</p>}
 {conflict&&<><p>Your draft remains unsaved. Compare the latest case and its audit before reapplying.</p><button disabled={busy} onClick={()=>void reload(true)}>Load latest case</button>{latestLoaded&&<button ref={reapply} disabled={busy} onClick={()=>void send({...pending!,command_id:crypto.randomUUID(),expected_version:value.version})}>{pending?.type==='add_note'?'Reapply review note':'Reapply command'}</button>}</>}
 {pending&&!conflict&&<button disabled={busy} onClick={()=>void send(pending)}>Retry original command</button>}
 <button disabled={busy||!!pending} onClick={()=>void reload()}>Reload case</button>
 <EvidenceRequests editor={requestEditor} caseId={caseId} requests={value.evidence_requests??[]} supplements={value.supplements??[]} canEdit={canEdit} disabled={disabled} scopes={person?.data_scopes??[]} onCommand={act}/>
 <InvestigationAssessment value={value} canEdit={canEdit&&['in_review','ready_for_external_review'].includes(value.state)} disabled={disabled} onCommand={act}/>
 {!!value.provider_refs?.length&&<IndependentReview key={caseId} value={value} person={person} onReload={()=>reload()} refreshKey={auditAttempt}/>}
 {identity.data?.draft_trial&&canEdit&&value.state==='in_review'&&!!value.provider_refs?.length&&
    <DraftTrial key={value.case_id+':'+value.version} caseId={value.case_id} version={value.version}/>}
 <h2>Review notes</h2><p>Drafts stay in memory and become evidence only when saved. The evidence request note below is legacy free text; use tracked evidence requests for status and linked responses.</p>{value.notes.map(item=><article key={item.sequence}><p>{item.note}</p><p>Event {item.sequence} · {item.actor}{item.corrects_sequence!==null&&` · corrects event ${item.corrects_sequence}`}</p></article>)}
 {canEdit&&<><label>Review note<textarea maxLength={7000} value={note} onChange={event=>setNote(event.target.value)}/></label><label>Interpretation<textarea maxLength={1500} value={interpretation} onChange={event=>setInterpretation(event.target.value)}/></label><label>Evidence request<textarea maxLength={1000} value={evidenceRequest} onChange={event=>setEvidenceRequest(event.target.value)}/></label><label>Corrects event sequence<input type="number" min="1" max={value.last_event_sequence} value={correction} onChange={event=>setCorrection(event.target.value)}/></label></>}
 {(canEdit||canApprove||canMemberReview||canManage||canClaim)&&<label>Decision rationale<textarea maxLength={10000} value={reason} onChange={event=>setReason(event.target.value)}/></label>}
 {canClaim&&<button disabled={disabled} onClick={()=>act('claim')}>Claim case</button>}
 {canManage&&<><label>New assignee<input maxLength={256} value={assignee} onChange={event=>setAssignee(event.target.value)}/></label><button disabled={disabled||!assignee.trim()} onClick={()=>act('assign',{assignee})}>Assign case</button><button disabled={disabled||!value.assignee} onClick={()=>act('unassign')}>Unassign case</button><label>Operational priority<select value={priority} onChange={event=>setPriority(event.target.value)}>{['normal','low','high','urgent'].map(item=><option key={item}>{item}</option>)}</select></label><button disabled={disabled} onClick={()=>act('set_priority',{priority})}>Set case priority</button></>}
 {canEdit&&<><button disabled={disabled||!noteText||noteText.length>10000} onClick={()=>act('add_note',{note:noteText,corrects_sequence:correction?Number(correction):null})}>Save review note</button><label>Signal ID to attach<input value={attach} onChange={event=>setAttach(event.target.value)}/></label><button disabled={disabled||!/^[0-9a-f]{64}$/.test(attach)} onClick={()=>act('attach_signal',{signal_id:attach})}>Attach signal</button>
 {value.state==='open'&&<button disabled={disabled} onClick={()=>act('triage')}>Triage case</button>}{value.state==='triaged'&&<button disabled={disabled} onClick={()=>act('start_review')}>Start review</button>}{value.state==='closed'&&<button disabled={disabled} onClick={()=>act('reopen')}>Reopen case</button>}{value.state==='ready_for_external_review'&&<button disabled={disabled} onClick={()=>act('return_to_review')}>Return to review</button>}
 {['open','in_review','ready_for_external_review'].includes(value.state)&&<><label>Disposition<select value={disposition} onChange={event=>setDisposition(event.target.value)}>{['no_issue','data_defect','duplicate','insufficient_evidence','further_review','referred'].map(d=><option key={d}>{d}</option>)}</select></label>{disposition==='duplicate'&&<label>Duplicate case ID<input value={duplicate} onChange={event=>setDuplicate(event.target.value)}/></label>}<button disabled={disabled||(disposition==='duplicate'&&!duplicate.trim())} onClick={()=>act('close',{disposition,duplicate_case_id:disposition==='duplicate'?duplicate:null})}>Close case</button></>}
 {value.state==='in_review'&&<><label>Readiness conclusion<textarea maxLength={10000} value={conclusion} onChange={event=>setConclusion(event.target.value)}/></label><button disabled={disabled||!conclusion.trim()} onClick={()=>act('request_external_readiness',{conclusion})}>Request second review</button></>}
 </>}
 {value.readiness&&<><p>Frozen evidence basis: {value.readiness.basis_hash}</p><p>Conclusion: {value.readiness.conclusion}</p><p>{value.state==='ready_for_external_review'?(value.provider_refs?.length?'Readiness approval recorded; current qualification is shown in independent review':'Readiness approved'):'Awaiting a distinct reviewer'} · submitted by {value.readiness.submitter}</p></>}
 {canApprove&&<button disabled={disabled} onClick={()=>act('approve_readiness',{basis_hash:value.approval_basis_hash})}>Approve readiness</button>}{invalidated&&<p role="status">Readiness approval invalidated by material change</p>}<p>Readiness and referred disposition record review decisions; no external referral has been sent.</p>
 <h2>Audit history</h2>{audit.loading&&<p role="status">Loading audit…</p>}{audit.error&&<p role="alert">{audit.error.message}<button onClick={audit.retry}>Retry audit</button></p>}{audit.data&&<><table><caption>Immutable decision events</caption><thead><tr><th>Sequence</th><th>Action</th><th>Actor</th><th>Rationale</th><th>UTC time</th></tr></thead><tbody>{audit.data.items.map(item=><tr key={item.sequence}><td>{item.sequence}</td><td>{item.type}</td><td>{item.actor}</td><td>{item.reason}</td><td>{new Date(item.occurred_at).toISOString()}</td></tr>)}</tbody></table>{audit.data.next_after!==null&&<button onClick={()=>setAfter(audit.data!.next_after!)}>Next audit page</button>}{after>0&&<button onClick={()=>setAfter(0)}>First audit page</button>}</>}
 {person?.roles.some(role=>role==='analyst'||role==='reviewer')&&<ExportPanel caseId={caseId} caseVersion={value.version}/>}</section>;
}
