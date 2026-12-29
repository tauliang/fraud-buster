import {useEffect,useRef,useState} from 'react';
import {z} from 'zod';
import {APIError,request,scopeSchema} from '../../api/client';
import {useResource} from '../../api/useResource';
const hash=z.string().regex(/^[0-9a-f]{64}$/);
const proposalSchema=z.object({proposal_id:hash,proposal_hash:hash,current_view_version:z.number().int().min(0).max(1000000),activation:z.enum(['fixture','live']),evidence_hash:hash,scope:scopeSchema,observations:z.array(z.object({record_id:hash,observed_at:z.string().regex(/^\d{4}-\d{2}-\d{2}$/),npi_raw:z.string().max(128).nullable(),name:z.string().max(256).nullable(),address:z.string().max(256).nullable()})).length(2)});
const resultSchema=z.object({proposal_id:hash,choice:z.enum(['accept','reject']),view_version:z.number().int().min(1),view_hash:hash,activation:z.literal('fixture')});
type Proposal=z.infer<typeof proposalSchema>;
function Review({proposal:p,canReview,onPending}:{proposal:Proposal,canReview:boolean,onPending:(value:boolean)=>void}){
 const [reason,setReason]=useState('');const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [recorded,setRecorded]=useState<z.infer<typeof resultSchema>>();
 const pending=useRef<{body:string,choice:'accept'|'reject'}|undefined>(undefined);const live=useRef(true);
 useEffect(()=>{live.current=true;return()=>{live.current=false;};},[]);
 async function submit(choice:'accept'|'reject'){
  if(busy||recorded||!canReview||p.activation!=='fixture')return;
  if(!pending.current){if(!reason.trim())return;pending.current={choice,body:JSON.stringify({proposal_hash:p.proposal_hash,decision:{command_id:crypto.randomUUID(),expected_view_version:p.current_view_version,choice,reason}})};onPending(true);}
  const command=pending.current;setBusy(true);setError('');
  try{const result=await request('/v1/link-proposals/'+p.proposal_id+'/decisions',resultSchema,{method:'POST',body:command.body});
   if(result.proposal_id!==p.proposal_id||result.choice!==command.choice||result.view_version!==p.current_view_version+1)throw new APIError('invalid_response',503);
   if(live.current){pending.current=undefined;onPending(false);setRecorded(result);}
  }catch(e){if(live.current){if(e instanceof APIError&&[400,403,409,422].includes(e.status)){pending.current=undefined;onPending(false);}setError((e as Error).message);}}finally{if(live.current)setBusy(false);}
 }
 const disabled=!canReview||p.activation!=='fixture'||busy||!!recorded||!!pending.current||!reason.trim();
 return <section aria-label="Link proposal evidence"><h2>Proposal evidence</h2><p>{p.activation==='fixture'?'Fictional review fixture':'Live linkage is not qualified'}</p>
 <p>{p.scope.program} · {p.scope.provider_role} · {p.scope.cohort}</p><p>Identity view version: {p.current_view_version}</p>
 <table><caption>Dated observations</caption><thead><tr><th>Name</th><th>Original NPI</th><th>Address</th><th>Observed</th></tr></thead><tbody>{p.observations.map(row=><tr key={row.record_id}><td>{row.name??'Name unavailable'}</td><td>{row.npi_raw??'Missing source NPI'}</td><td>{row.address??'Address unavailable'}</td><td>{row.observed_at}</td></tr>)}</tbody></table>
 <p>Evidence reference: {p.evidence_hash}</p><p>Review records a separate identity view and retains the original source identifiers.</p>
 <label>Review reason<textarea maxLength={4096} value={reason} disabled={busy||!!pending.current||!!recorded||!canReview} onChange={event=>setReason(event.target.value)}/></label>
 <button disabled={disabled} onClick={()=>void submit('accept')}>Accept link</button><button disabled={disabled} onClick={()=>void submit('reject')}>Reject link</button>
 {busy&&<p role="status">Recording decision…</p>}{error&&<p role="alert">{error}</p>}
 {error&&pending.current&&<button disabled={busy||!canReview} onClick={()=>void submit(pending.current!.choice)}>Retry decision</button>}
 {recorded&&<p role="status">Recorded {recorded.choice} at identity view version {recorded.view_version}. Evidence remains pinned.</p>}
 </section>;
}
export function LinkReview({canReview}:{canReview:boolean}){
 const [draft,setDraft]=useState('');const [id,setId]=useState('');const [unresolved,setUnresolved]=useState(false);
 const resource=useResource(id,async signal=>{if(!id)return null;const value=await request('/v1/link-proposals/'+id,proposalSchema,{signal});if(value.proposal_id!==id)throw new APIError('invalid_response',503);return value;});
 return <section><h1>Link review</h1><p>Live candidate generation is blocked pending verified enrichment and reviewed linkage policy.</p>
 <form onSubmit={event=>{event.preventDefault();if(unresolved)return;if(draft===id)resource.retry();else setId(draft);}}><label>Proposal ID<input required pattern="[0-9a-f]{64}" maxLength={64} disabled={unresolved} value={draft} onChange={event=>setDraft(event.target.value)}/></label><button disabled={unresolved}>Open proposal</button></form>
 {id&&resource.loading&&<p role="status">Loading proposal…</p>}{resource.error&&<p role="alert">{resource.error.message}<button onClick={resource.retry}>Retry proposal</button></p>}
 {resource.data&&<Review key={resource.data.proposal_id+resource.data.proposal_hash+resource.data.current_view_version} proposal={resource.data} canReview={canReview} onPending={setUnresolved}/>}
 </section>;
}
