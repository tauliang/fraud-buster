import {useEffect,useRef,useState} from 'react';
import {z} from 'zod';
import {request} from '../../api/client';
import {useResource} from '../../api/useResource';
import {caseSchema} from '../cases/contracts';
const hash=z.string().regex(/^[0-9a-f]{64}$/);
const subject=z.object({npi:z.string(),role:z.string(),program:z.string(),code:z.string()});
const windowSchema=z.object({start_month:z.string(),end_month:z.string()});
const listing=z.object({items:z.array(z.object({dossier_id:hash,bundle_id:hash,subject,window:windowSchema,review_status:z.string()})),next_after:hash.nullable()});
const detail=z.object({dossier:z.object({dossier_id:hash,bundle_id:hash,subject,window:windowSchema,review_status:z.string(),hypothesis:z.string(),calculation:z.object({baseline_months:z.array(z.string()),baseline_counts:z.array(z.number().nullable()),scoring_months:z.array(z.string()),scoring_counts:z.array(z.number().nullable()),baseline_median:z.object({display:z.string()}).nullable(),outcome:z.string()}),model_context:z.object({status:z.string(),reason:z.string()}),peer_context:z.object({status:z.string(),reason:z.string()}),limitations:z.array(z.string()),coverage:z.record(z.string(),z.unknown()),source:z.object({sha256:hash})}),source_cells:z.array(z.object({source_row_id:hash,physical_ordinal:z.number(),row_group:z.number(),row_in_group:z.number(),billing_npi:z.string(),servicing_npi:z.string().nullable(),hcpcs:z.string(),service_month:z.string(),released_lines:z.number()})),source_cells_total:z.number(),source_preview_truncated:z.boolean()});
type Action={path:string,body:string,key?:string};
export function ProviderDossiers({pinnedDossier='',canCreate=false,onCaseOpened}:{pinnedDossier?:string,canCreate?:boolean,onCaseOpened?:(id:string)=>void}){
 const [after,setAfter]=useState('');const [selected,setSelected]=useState(pinnedDossier);const [existing,setExisting]=useState('');const [opened,setOpened]=useState('');const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [retry,setRetry]=useState(false);
 const pending=useRef<Action|undefined>(undefined);const mounted=useRef(true);useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
 const releases=useResource(after,signal=>pinnedDossier?Promise.resolve(null):request('/v1/provider-dossiers?'+new URLSearchParams({after}),listing,{signal}));
 const dossier=useResource(selected,signal=>selected?request('/v1/provider-dossiers/'+encodeURIComponent(selected),detail,{signal}):Promise.resolve(null));
 async function perform(kind:'create'|'attach'|'retry'){
  if(busy)return;setBusy(true);setError('');
  try{
   if(!pending.current){
    if(kind==='attach'){
     const c=await request('/v1/cases/'+encodeURIComponent(existing),caseSchema);
     pending.current={path:'/v1/cases/'+encodeURIComponent(existing)+'/events',body:JSON.stringify({command_id:crypto.randomUUID(),type:'attach_provider',expected_version:c.version,reason:'Attach verified standalone provider dossier',evidence_refs:[],parameters:{dossier_id:selected}})};
    }else pending.current={path:'/v1/provider-cases',key:crypto.randomUUID(),body:JSON.stringify({dossier_id:selected,title:'Provider '+dossier.data!.dossier.subject.npi+' investigation'})};
   }
   const action=pending.current;const c=await request(action.path,caseSchema,{method:'POST',...(action.key?{headers:{'Idempotency-Key':action.key}}:{}),body:action.body});
   if(mounted.current){pending.current=undefined;setRetry(false);setOpened(c.case_id);if(kind!=='attach')onCaseOpened?.(c.case_id);}
  }catch(e){if(mounted.current){setError((e as Error).message);setRetry(!!pending.current);}}finally{if(mounted.current)setBusy(false);}
 }
 const d=dossier.data?.dossier;const calculation=d?.calculation;
 return <section aria-label="Provider dossiers"><h1>Provider dossiers</h1><p>Verified standalone provider observations begin unreviewed. An anomaly is a lead for investigation.</p>
 {releases.loading&&<p role="status">Loading authorized provider dossiers…</p>}{releases.error&&<p role="alert">{releases.error.message}</p>}
 {!pinnedDossier&&<button onClick={releases.retry}>Retry dossiers</button>}
 {releases.data&&<><label>Provider dossier<select value={selected} disabled={busy} onChange={e=>{setSelected(e.target.value);pending.current=undefined;setRetry(false);setError('');setOpened('');}}><option value="">Choose a provider dossier</option>{releases.data.items.map(item=><option key={item.dossier_id} value={item.dossier_id}>{item.subject.npi} · {item.subject.code} · {item.window.start_month} – {item.window.end_month} · {item.review_status}</option>)}</select></label>{!releases.data.items.length&&<p>No authorized provider dossiers are registered.</p>}{releases.data.next_after&&<button onClick={()=>setAfter(releases.data!.next_after!)}>Next dossier page</button>}{after&&<button onClick={()=>setAfter('')}>First dossier page</button>}</>}
 {dossier.loading&&selected&&<p role="status">Loading immutable provider dossier…</p>}{dossier.error&&<p role="alert">{dossier.error.message}<button onClick={dossier.retry}>Retry provider dossier</button></p>}
 {d&&calculation&&dossier.data&&<><h2>{d.subject.npi} · {d.subject.code}</h2><p>{d.subject.program} · {d.subject.role} · {d.window.start_month} – {d.window.end_month}</p><p>Dossier review status: {d.review_status}</p><p>{d.hypothesis}</p><p>Rule evaluation: {calculation.outcome}</p><table><caption>Original released-line calculation</caption><thead><tr><th>Period</th><th>Month</th><th>Released lines</th></tr></thead><tbody>{[...calculation.baseline_months,...calculation.scoring_months].map((month,i)=><tr key={month}><td>{i<6?'Baseline':'Scoring'}</td><td>{month}</td><td>{[...calculation.baseline_counts,...calculation.scoring_counts][i]??'Unknown'}</td></tr>)}</tbody></table><p>Exact baseline median display: <span>{calculation.baseline_median?.display??'Unavailable'}</span></p>
 <p>Model: {d.model_context.status} · {d.model_context.reason}</p><p>Peer context: {d.peer_context.status} · {d.peer_context.reason}</p><h3>Coverage and limitations</h3><pre>{JSON.stringify(d.coverage,null,2)}</pre><ul>{d.limitations.map((line,i)=><li key={i}>{line}</li>)}</ul><p>Dossier: {d.dossier_id}</p><p>Pinned bundle: {d.bundle_id}</p><p>Original source SHA-256: {d.source.sha256}</p>
 <h3>Publisher source cells</h3><p>{dossier.data.source_cells.length} of {dossier.data.source_cells_total} original cells shown{dossier.data.source_preview_truncated?' · preview truncated':''}.</p><table><caption>Original publisher coordinates</caption><thead><tr><th>Source row</th><th>Billing / servicing NPI</th><th>Code / month</th><th>Released lines</th><th>Row group / row / original ordinal</th></tr></thead><tbody>{dossier.data.source_cells.map(row=><tr key={row.source_row_id}><td>{row.source_row_id}</td><td>{row.billing_npi} / {row.servicing_npi??'Unknown'}</td><td>{row.hcpcs} / {row.service_month}</td><td>{row.released_lines}</td><td>{row.row_group} / {row.row_in_group} / {row.physical_ordinal}</td></tr>)}</tbody></table>
 {canCreate&&<><button disabled={busy||retry} onClick={()=>void perform('create')}>Create provider case</button><label>Existing case ID<input value={existing} onChange={e=>setExisting(e.target.value)} disabled={busy||retry}/></label><button disabled={busy||retry||!/^[0-9a-f-]{36}$/.test(existing)} onClick={()=>void perform('attach')}>Attach dossier to case</button>{retry&&<button disabled={busy} onClick={()=>void perform('retry')}>Retry dossier action</button>}</>}
 </>}{busy&&<p role="status">Recording dossier action…</p>}{error&&<p role="alert">{error}</p>}{opened&&<button onClick={()=>onCaseOpened?.(opened)}>Open attached case</button>}
 </section>;
}
