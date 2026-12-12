import {useState} from 'react';
import {z} from 'zod';
import {request} from '../../api/client';
import {useResource} from '../../api/useResource';
export const caseListSchema=z.object({items:z.array(z.object({case_id:z.string().uuid(),version:z.number().int().positive(),title:z.string(),state:z.string(),assignee:z.string(),priority:z.enum(['normal','low','high','urgent']),disposition:z.string().nullable()})),total:z.number().int().nonnegative(),next_cursor:z.string().nullable()});
type Summary=z.infer<typeof caseListSchema>['items'][number];
function CaseLinks({items,onCaseOpened}:{items:Summary[],onCaseOpened?:(id:string)=>void}){
 return <ul>{items.map(item=><li key={item.case_id}><a href={'#cases/'+item.case_id} onClick={event=>{if(event.button===0&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey)onCaseOpened?.(item.case_id);}}>{item.title}</a> · {item.state} · {item.assignee||'Unassigned'} · priority {item.priority} · version {item.version}{item.disposition&&' · '+item.disposition}</li>)}</ul>;
}
export function RelatedCases({signalId,dossierId,onCaseOpened}:{signalId?:string,dossierId?:string,onCaseOpened?:(id:string)=>void}){
 const [cursor,setCursor]=useState('');const params=new URLSearchParams({...signalId?{signal_id:signalId}:{dossier_id:dossierId!},...cursor?{cursor}:{}});
 const related=useResource(params.toString(),signal=>request('/v1/related-cases?'+params,caseListSchema,{signal}));
 return <section aria-label="Related cases"><h3>Related cases</h3>{related.loading&&<p role="status">Loading related cases…</p>}{related.error&&<p role="alert">{related.error.message}<button onClick={related.retry}>Retry related cases</button></p>}{related.data&&<><p>{related.data.total} related authorized cases</p>{!related.data.items.length&&<p>No related authorized cases.</p>}<CaseLinks items={related.data.items} onCaseOpened={onCaseOpened}/>{related.data.next_cursor&&<button onClick={()=>setCursor(related.data!.next_cursor!)}>More related cases</button>}</>}</section>;
}
const empty={view:'mine',state:'',assignee:'',priority:'',disposition:'',billing_npi:'',code:'',end_month:''};
export function CaseWorklist({onCaseOpened}:{onCaseOpened?:(id:string)=>void}){
 const [draft,setDraft]=useState(empty);const [filters,setFilters]=useState<Record<string,string>>({view:'mine'});const [cursor,setCursor]=useState('');
 const params=new URLSearchParams({...filters,...cursor?{cursor}:{}});
 const work=useResource(params.toString(),signal=>request('/v1/cases?'+params,caseListSchema,{signal}));
 function field(key:keyof typeof empty,value:string){setDraft(previous=>({...previous,[key]:value,...key==='view'&&(value==='mine'||value==='unassigned')?{assignee:''}:{}}));}
 return <section aria-label="Case worklist"><h1>Case worklist</h1><p>Work priority records administrative urgency. Analytical ranking remains in the lead queue.</p><form onSubmit={event=>{event.preventDefault();setCursor('');setFilters(Object.fromEntries(Object.entries(draft).filter(([,value])=>value!=='')));}}>
 <label>Worklist view<select value={draft.view} onChange={e=>field('view',e.target.value)}><option value="mine">Assigned to me</option><option value="unassigned">Unassigned</option><option value="awaiting-review">Awaiting review</option><option value="">All authorized cases</option></select></label>
 <label>Case state<select value={draft.state} onChange={e=>field('state',e.target.value)}><option value="">All states</option>{['open','triaged','in_review','ready_for_external_review','closed'].map(value=><option key={value}>{value}</option>)}</select></label>
 <label>Case assignee<input maxLength={256} disabled={['mine','unassigned'].includes(draft.view)} value={draft.assignee} onChange={e=>field('assignee',e.target.value)}/></label>
 <label>Work priority<select value={draft.priority} onChange={e=>field('priority',e.target.value)}><option value="">All priorities</option>{['normal','low','high','urgent'].map(value=><option key={value}>{value}</option>)}</select></label>
 <label>Case disposition<select value={draft.disposition} onChange={e=>field('disposition',e.target.value)}><option value="">All dispositions</option>{['no_issue','data_defect','duplicate','insufficient_evidence','further_review','referred'].map(value=><option key={value}>{value}</option>)}</select></label>
 <p>Individual lead provider/code/window filters apply to pinned signals and provider dossiers. Cluster-only cases remain discoverable through the general state, assignee, priority and disposition filters.</p>
 <label>Billing NPI<input value={draft.billing_npi} onChange={e=>field('billing_npi',e.target.value)} pattern="[12][0-9]{9}"/></label><label>HCPCS code<input value={draft.code} onChange={e=>field('code',e.target.value)} pattern="[A-Z0-9]{1,10}"/></label><label>Window end month<input value={draft.end_month} onChange={e=>field('end_month',e.target.value)} pattern="[0-9]{4}-(0[1-9]|1[0-2])" placeholder="YYYY-MM"/></label><button>Apply case filters</button></form>
 {work.loading&&<p role="status">Loading authorized case worklist…</p>}{work.error&&<p role="alert">{work.error.message}<button onClick={work.retry}>Retry worklist</button></p>}{work.data&&<><p>{work.data.total} authorized cases</p>{!work.data.items.length&&<p>No authorized cases match these filters.</p>}<CaseLinks items={work.data.items} onCaseOpened={onCaseOpened}/>{work.data.next_cursor&&<button onClick={()=>setCursor(work.data!.next_cursor!)}>Next case page</button>}{cursor&&<button onClick={()=>setCursor('')}>First case page</button>}</>}</section>;
}
