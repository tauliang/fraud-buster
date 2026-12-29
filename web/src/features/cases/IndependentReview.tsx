import {useEffect,useState,type ReactElement} from 'react';
import {z} from 'zod';
import {request,APIError,type Principal} from '../../api/client';
import {useResource} from '../../api/useResource';
import type {Case} from './contracts';
import {Followup} from '../playbook/Followup';
const outcome=z.enum(['supported_concern','explained','data_defect','unresolved']);
const opinion=z.object({record_id:z.string().uuid(),outcome,rationale:z.string(),evidence_refs:z.array(z.string())});
const round=z.object({round_id:z.string().uuid(),question:z.string(),status:z.string(),qualified:z.boolean(),stale:z.boolean(),viewer_action:z.enum(['submit','adjudicate']).optional(),block_reasons:z.array(z.string()),agreement:z.boolean().optional(),submissions:z.array(opinion.extend({slot:z.number()})).optional(),resolutions:z.array(opinion.extend({status:z.enum(['resolved','unresolved'])})).optional()});
export const independentSchema=z.object({contract_version:z.literal(1),policy:z.literal('case_scope_after_both_v1'),case_id:z.string().uuid(),case_version:z.number(),human_identity_eligible:z.boolean(),rounds:z.array(round)});
const receipt=z.object({contract_version:z.literal(1),case_id:z.string().uuid(),round_id:z.string().uuid(),record_id:z.string().uuid(),case_version:z.number(),status:z.string()});
type Pending={path:string,body:Record<string,unknown>};

type ReviewProps={
 value:Case;
 person:Principal|undefined;
 onReload:()=>Promise<void>;
 onQualification?:(qualified:boolean)=>void;
 refreshKey?:number;
};

export function IndependentReview(props:ReviewProps):ReactElement{
 // A switch of signed-in reviewer must also clear in-memory drafts and retries.
 return <ProtectedReview key={JSON.stringify([props.value.case_id,props.person])} {...props}/>;
}

function ProtectedReview({value,person,onReload,onQualification,refreshKey=0}:ReviewProps):ReactElement{
 const base='/v1/cases/'+encodeURIComponent(value.case_id)+'/independent-reviews';
 const [attempt,setAttempt]=useState(0);const view=useResource(JSON.stringify([base,value.version,refreshKey,attempt]),signal=>request(base,independentSchema,{signal}));
 const [first,setFirst]=useState('');const [second,setSecond]=useState('');const [conclusion,setConclusion]=useState('unresolved');const [rationale,setRationale]=useState('');const [evidence,setEvidence]=useState<string[]>([]);const [resolution,setResolution]=useState('unresolved');
 const requiredPackets=value.provider_refs?.filter(item=>item.bundle?.origin==='review_observation')??[];
 const timed=requiredPackets.length>0;
 const missingPacket=requiredPackets.some(item=>!evidence.includes(item.bundle_id));
 const [seconds,setSeconds]=useState('');
 const invalidTime=timed&&(!Number.isInteger(Number(seconds))||Number(seconds)<1||Number(seconds)>86400);
 const timing=timed?{review_seconds:Number(seconds)}:{};
 const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [pending,setPending]=useState<Pending>();const [conflict,setConflict]=useState(false);const [latest,setLatest]=useState(false);const [notice,setNotice]=useState('');
 const active=view.data?.rounds[0];
 const current=view.data?.case_id===value.case_id&&view.data.case_version===value.version;
 const qualified=current&&!!view.data?.human_identity_eligible&&!!active?.qualified&&!active.stale;
 useEffect(()=>{onQualification?.(qualified);},[onQualification,qualified]);

 const reviewer=person?.roles.includes('reviewer');
 const canStart=person?.sub===value.assignee&&value.state==='in_review'&&(reviewer||person.roles.includes('analyst'));
 const eligible=current&&reviewer&&view.data?.human_identity_eligible&&value.state==='in_review'&&active&&!active.stale;
 const canSubmit=eligible&&active.viewer_action==='submit'&&!active.submissions;
 const canAdjudicate=eligible&&active.viewer_action==='adjudicate'&&active.agreement===false&&active.resolutions?.at(-1)?.status!=='resolved';
 const canDecide=canSubmit||canAdjudicate;
 const canReapply=current&&pending&&(pending.path===base?canStart:
   canDecide&&pending.path===base+'/'+active.round_id+(canSubmit?'/submissions':'/resolutions'));
 const choices=[...(value.oig_refs??[]).map(o=>({id:o.bundle_id,label:'OIG · '+o.tag})),...value.signals.map(s=>({id:s.bundle_id,label:s.signal.subject.code})),...(value.provider_refs??[]).map(s=>({id:s.bundle_id,label:s.subject.npi+' '+s.subject.code})),...(value.supplements??[]).map(s=>({id:s.supplement_id,label:s.title}))];
 async function send(item:Pending){
  setBusy(true);setError('');setPending(item);
  try{await request(item.path,receipt,{method:'POST',body:JSON.stringify(item.body)});setPending(undefined);setConflict(false);setLatest(false);setRationale('');setSeconds('');setConclusion('unresolved');setEvidence([]);setResolution('unresolved');setFirst('');setSecond('');setNotice('Independent review recorded.');await onReload();setAttempt(n=>n+1);}
  catch(e){const failure=e as APIError;setError(failure.message);setConflict(failure.status===412);setLatest(false);if(failure.status<500&&failure.status!==412)setPending(undefined);}
  finally{setBusy(false);}
 }
 function act(path:string,body:Record<string,unknown>){void send({path,body:{command_id:crypto.randomUUID(),expected_version:value.version,...body}});}
 async function load(){await onReload();setAttempt(n=>n+1);setLatest(true);}
 function discard(){
  setPending(undefined);setConflict(false);setLatest(false);setError('');
  setRationale('');setEvidence([]);setSeconds('');setConclusion('unresolved');setResolution('unresolved');
  setFirst('');setSecond('');
 }
 const disabled=busy||!!pending;
 const incomplete=disabled||invalidTime||missingPacket||!rationale.trim()||!evidence.length||evidence.length>100;
 return <section aria-label="Independent first-pass review"><h2>Independent first-pass review</h2><p>Two accounts must be attested as two different people by the configured identity authority. This screen does not establish reviewer availability.</p>
 {view.loading&&<p role="status">Loading protected review…</p>}{view.error&&<p role="alert">{view.error.message}<button onClick={view.retry}>Retry protected review</button></p>}
 {view.data&&!view.data.human_identity_eligible&&<p>Human identity blocked: no current trusted person mapping. Demonstration accounts cannot qualify independent review.</p>}
 {view.data&&!current&&<p role="status">Reload the case to see the current independent review. <button disabled={busy} onClick={()=>void load()}>Refresh case and review</button></p>}
 {notice&&<p role="status">{notice}</p>}{error&&<p role="alert">{error}</p>}
 {conflict&&<><p>Your private draft remains in memory. Load the latest case before explicitly reapplying.</p><button disabled={busy} onClick={()=>void load()}>Load latest review basis</button>{latest&&canReapply&&<button disabled={busy} onClick={()=>void send({...pending!,body:{...pending!.body,command_id:crypto.randomUUID(),expected_version:value.version}})}>Reapply private draft</button>}
  <button disabled={busy} onClick={discard}>Discard private draft</button></>}
 {pending&&!conflict&&<button disabled={busy} onClick={()=>void send(pending)}>Retry protected command</button>}
 {canStart&&<>
  {active&&!active.stale&&<p>A fresh round replaces the current round and resets readiness. Earlier reviews stay in the history.</p>}
  <label>First reviewer account<input maxLength={256} value={first} onChange={e=>setFirst(e.target.value)}/></label><label>Second reviewer account<input maxLength={256} value={second} onChange={e=>setSecond(e.target.value)}/></label><button disabled={disabled||!first.trim()||!second.trim()||first===second} onClick={()=>act(base,{reviewers:[first,second]})}>Start fresh independent round</button></>}
 {current&&view.data?.rounds.map(r=><article key={r.round_id}>
  <h3>{r.question}</h3>
  <p>{r.status.replaceAll('_',' ')} · {r.qualified?'Qualified independent review':'Not qualified'}</p>
  {r.stale&&<p>Historical opinions are stale and cannot qualify current readiness.</p>}
  {r.block_reasons.length>0&&<p>{r.block_reasons.map(reason=>reason.replaceAll('_',' ')).join(' · ')}</p>}
  {!r.submissions&&<p>Pending comparison. All opinions, including your own saved first pass, remain concealed.</p>}
  {r.agreement!==undefined&&<p>{r.agreement?'Agreement on declared outcome':r.resolutions?.at(-1)?.status==='resolved'?'Disagreement resolved by adjudication':'Disagreement remains until supported adjudication'}</p>}
  {r.submissions?.map(s=><article key={s.record_id}><h4>First pass {s.slot+1}: {s.outcome}</h4><p>{s.rationale}</p><p>Evidence: {s.evidence_refs.join(', ')}</p></article>)}
  {r.resolutions?.map(s=><article key={s.record_id}><h4>Adjudication: {s.status} · {s.outcome}</h4><p>{s.rationale}</p></article>)}
 </article>)}
 {current&&!active&&!canStart&&<p>The case owner can start a round during review by naming two reviewers.</p>}
 {current&&active&&!active.stale&&!active.qualified&&!canDecide&&<p>No independent decision is available for your account in this round.</p>}
 {canDecide&&<>
 <p>{canSubmit?'Record your own conclusion and cite the evidence. You cannot edit a submitted first pass.':'Compare the two opinions and cite evidence for your decision. Leave the disagreement unresolved if the evidence is insufficient.'}</p>
 <label>Independent outcome<select value={conclusion} onChange={e=>setConclusion(e.target.value)}>{outcome.options.map(o=><option key={o}>{o}</option>)}</select></label><label>Private independent rationale<textarea maxLength={10000} value={rationale} onChange={e=>setRationale(e.target.value)}/></label>{choices.map(c=><label key={c.id}><input type="checkbox" checked={evidence.includes(c.id)} onChange={e=>setEvidence(ids=>e.target.checked?[...ids,c.id]:ids.filter(id=>id!==c.id))}/>{'Independent evidence: '+c.label}</label>)}
 {missingPacket&&<p>Cite the selected review observation and enter the active review time.</p>}
 {evidence.length>100&&<p>Select up to 100 pieces of evidence.</p>}
 {timed&&<label>Active review time in seconds<input type="number" min="1" max="86400" step="1" value={seconds} onChange={e=>setSeconds(e.target.value)}/></label>}
 {canSubmit&&<button disabled={incomplete} onClick={()=>act(base+'/'+active.round_id+'/submissions',{outcome:conclusion,rationale,evidence_refs:evidence,...timing})}>Submit concealed first pass</button>}
 {canAdjudicate&&<><label>Adjudication status<select value={resolution} onChange={e=>setResolution(e.target.value)}><option>unresolved</option><option>resolved</option></select></label><button disabled={incomplete||(resolution==='resolved'&&conclusion==='unresolved')} onClick={()=>act(base+'/'+active.round_id+'/resolutions',{status:resolution,outcome:conclusion,rationale,evidence_refs:evidence,...timing})}>Record third-person adjudication</button></>}
 </>}
 {current&&view.data?.human_identity_eligible&&active?.submissions&&!active.stale&&(reviewer||person?.roles.includes('analyst'))&&
   <Followup key={JSON.stringify([person,active.round_id,value.version,refreshKey])} base={base+'/'+active.round_id+'/followup'}/>}
 </section>;
}
