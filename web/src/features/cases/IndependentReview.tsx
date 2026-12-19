import {useState,type ReactElement} from 'react';
import {z} from 'zod';
import {request,APIError,type Principal} from '../../api/client';
import {useResource} from '../../api/useResource';
import type {Case} from './contracts';
import {Followup} from '../playbook/Followup';
const outcome=z.enum(['supported_concern','explained','data_defect','unresolved']);
const opinion=z.object({record_id:z.string().uuid(),outcome,rationale:z.string(),evidence_refs:z.array(z.string())});
const round=z.object({round_id:z.string().uuid(),question:z.string(),status:z.string(),qualified:z.boolean(),stale:z.boolean(),block_reasons:z.array(z.string()),agreement:z.boolean().optional(),submissions:z.array(opinion.extend({slot:z.number()})).optional(),resolutions:z.array(opinion.extend({status:z.enum(['resolved','unresolved'])})).optional()});
export const independentSchema=z.object({contract_version:z.literal(1),policy:z.literal('case_scope_after_both_v1'),case_id:z.string().uuid(),case_version:z.number(),human_identity_eligible:z.boolean(),rounds:z.array(round)});
const receipt=z.object({contract_version:z.literal(1),case_id:z.string().uuid(),round_id:z.string().uuid(),record_id:z.string().uuid(),case_version:z.number(),status:z.string()});
type Pending={path:string,body:Record<string,unknown>};

export function IndependentReview({value,person,onReload,refreshKey=0}:{value:Case,person:Principal|undefined,onReload:()=>Promise<void>,refreshKey?:number}):ReactElement{
 const base='/v1/cases/'+encodeURIComponent(value.case_id)+'/independent-reviews';
 const [attempt,setAttempt]=useState(0);const view=useResource(JSON.stringify([base,value.version,refreshKey,attempt]),signal=>request(base,independentSchema,{signal}));
 const [first,setFirst]=useState('');const [second,setSecond]=useState('');const [conclusion,setConclusion]=useState('unresolved');const [rationale,setRationale]=useState('');const [evidence,setEvidence]=useState<string[]>([]);const [resolution,setResolution]=useState('unresolved');
 const timed=value.provider_refs?.some(item=>item.bundle?.origin==='review_observation');
 const [seconds,setSeconds]=useState('');
 const invalidTime=timed&&(!Number.isInteger(Number(seconds))||Number(seconds)<1||Number(seconds)>86400);
 const timing=timed?{review_seconds:Number(seconds)}:{};
 const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [pending,setPending]=useState<Pending>();const [conflict,setConflict]=useState(false);const [latest,setLatest]=useState(false);const [notice,setNotice]=useState('');
 const active=view.data?.rounds[0];const reviewer=person?.roles.includes('reviewer');const canStart=person?.sub===value.assignee&&value.state==='in_review';
 const choices=[...value.signals.map(s=>({id:s.bundle_id,label:s.signal.subject.code})),...(value.provider_refs??[]).map(s=>({id:s.bundle_id,label:s.subject.npi+' '+s.subject.code})),...(value.supplements??[]).map(s=>({id:s.supplement_id,label:s.title}))];
 async function send(item:Pending){
  setBusy(true);setError('');setPending(item);
  try{await request(item.path,receipt,{method:'POST',body:JSON.stringify(item.body)});setPending(undefined);setConflict(false);setLatest(false);setRationale('');setSeconds('');setConclusion('unresolved');setEvidence([]);setNotice('Independent review recorded. Opinions remain concealed until both first passes are accepted.');await onReload();setAttempt(n=>n+1);}
  catch(e){const failure=e as APIError;setError(failure.message);setConflict(failure.status===412);setLatest(false);if(failure.status<500&&failure.status!==412)setPending(undefined);}
  finally{setBusy(false);}
 }
 function act(path:string,body:Record<string,unknown>){void send({path,body:{command_id:crypto.randomUUID(),expected_version:value.version,...body}});}
 async function load(){await onReload();setAttempt(n=>n+1);setLatest(true);}
 const disabled=busy||!!pending;const canDecide=reviewer&&view.data?.human_identity_eligible&&value.state==='in_review'&&active&&!active.stale;
 return <section aria-label="Independent first-pass review"><h2>Independent first-pass review</h2><p>Two accounts must be attested as two different people by the configured identity authority. This screen does not establish reviewer availability.</p>
 {view.loading&&<p role="status">Loading protected review…</p>}{view.error&&<p role="alert">{view.error.message}<button onClick={view.retry}>Retry protected review</button></p>}
 {view.data&&!view.data.human_identity_eligible&&<p>Human identity blocked: no current trusted person mapping. Demonstration accounts cannot qualify independent review.</p>}
 {notice&&<p role="status">{notice}</p>}{error&&<p role="alert">{error}</p>}
 {conflict&&<><p>Your private draft remains in memory. Load the latest case before explicitly reapplying.</p><button disabled={busy} onClick={()=>void load()}>Load latest review basis</button>{latest&&<button disabled={busy} onClick={()=>void send({...pending!,body:{...pending!.body,command_id:crypto.randomUUID(),expected_version:value.version}})}>Reapply private draft</button>}</>}
 {pending&&!conflict&&<button disabled={busy} onClick={()=>void send(pending)}>Retry protected command</button>}
 {canStart&&<><label>First reviewer account<input maxLength={256} value={first} onChange={e=>setFirst(e.target.value)}/></label><label>Second reviewer account<input maxLength={256} value={second} onChange={e=>setSecond(e.target.value)}/></label><button disabled={disabled||!first.trim()||!second.trim()||first===second} onClick={()=>act(base,{reviewers:[first,second]})}>Start fresh independent round</button></>}
 {view.data?.rounds.map(r=><article key={r.round_id}><h3>{r.question}</h3><p>{r.status} · {r.qualified?'Qualified independent review':'Not qualified'}</p>{r.stale&&<p>Historical opinions are stale and cannot qualify current readiness.</p>}<p>{r.block_reasons.join(' · ')}</p>{!r.submissions&&<p>Pending comparison. All opinions, including your own saved first pass, remain concealed.</p>}{r.agreement!==undefined&&<p>{r.agreement?'Agreement on declared outcome':'Disagreement remains until supported adjudication'}</p>}{r.submissions?.map(s=><article key={s.record_id}><h4>First pass {s.slot+1}: {s.outcome}</h4><p>{s.rationale}</p><p>Evidence: {s.evidence_refs.join(', ')}</p></article>)}{r.resolutions?.map(s=><article key={s.record_id}><h4>Adjudication: {s.status} · {s.outcome}</h4><p>{s.rationale}</p></article>)}</article>)}
 {canDecide&&<><label>Independent outcome<select value={conclusion} onChange={e=>setConclusion(e.target.value)}>{outcome.options.map(o=><option key={o}>{o}</option>)}</select></label><label>Private independent rationale<textarea maxLength={10000} value={rationale} onChange={e=>setRationale(e.target.value)}/></label>{choices.map(c=><label key={c.id}><input type="checkbox" checked={evidence.includes(c.id)} onChange={e=>setEvidence(ids=>e.target.checked?[...ids,c.id]:ids.filter(id=>id!==c.id))}/>{'Independent evidence: '+c.label}</label>)}
 {timed&&<label>Active review time in seconds<input type="number" min="1" max="86400" step="1" value={seconds} onChange={e=>setSeconds(e.target.value)}/></label>}
 {!active.submissions&&<button disabled={disabled||invalidTime||!rationale.trim()||!evidence.length} onClick={()=>act(base+'/'+active.round_id+'/submissions',{outcome:conclusion,rationale,evidence_refs:evidence,...timing})}>Submit concealed first pass</button>}
 {active.agreement===false&&<><label>Adjudication status<select value={resolution} onChange={e=>setResolution(e.target.value)}><option>unresolved</option><option>resolved</option></select></label><button disabled={disabled||invalidTime||!rationale.trim()||!evidence.length||(resolution==='resolved'&&conclusion==='unresolved')} onClick={()=>act(base+'/'+active.round_id+'/resolutions',{status:resolution,outcome:conclusion,rationale,evidence_refs:evidence,...timing})}>Record third-person adjudication</button></>}
 </>}
 {view.data?.human_identity_eligible&&active?.submissions&&!active.stale&&(reviewer||person?.roles.includes('analyst'))&&
   <Followup key={JSON.stringify([person,active.round_id,value.version,refreshKey])} base={base+'/'+active.round_id+'/followup'}/>}
 </section>;
}
