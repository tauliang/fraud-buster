import { useState, type ReactElement } from 'react';
import { api, type Lead } from '../../api/client';
import { useResource } from '../../api/useResource';
import { DataHealth } from '../health/DataHealth';
import { StatusContext } from '../references/StatusContext';
import {RelatedCases} from '../cases/CaseWorklist';
import { SignalDetail } from './SignalDetail';
export function LeadQueue({snapshotId,onCreateCase,onCaseOpened,initialTab='growth'}:{snapshotId:string,initialTab?:string,onCreateCase?:(lead:Lead)=>void,onCaseOpened?:(id:string)=>void}):ReactElement{
 const [rule,setRule]=useState('');const [subject,setSubject]=useState('');const [cursor,setCursor]=useState('');const [selected,setSelected]=useState('');const [tab,setTab]=useState(initialTab);
 const health=useResource(snapshotId,signal=>api.health(snapshotId,signal));
 const key=JSON.stringify([snapshotId,rule,subject,cursor]);
 const queue=useResource(key,signal=>api.leads(snapshotId,{...(rule?{rule}:{}),...(subject?{subject}:{}),...(cursor?{cursor}:{}),queue:'growth'},signal));
 const blocked=health.data?.capability.status==='blocked'||health.data?.evaluation.outcome==='blocked';
 const families=new Map<string,Lead[]>();for(const lead of queue.data?.items??[])families.set(lead.lead_family_id,[...(families.get(lead.lead_family_id)??[]),lead]);
 return <section aria-label="Analyst leads"><h1>Leads</h1><p>Analytical snapshot: <span>{snapshotId}</span></p>
 <nav aria-label="Lead views"><button aria-pressed={tab==='growth'} onClick={()=>setTab('growth')}>Analytical anomalies</button><button aria-pressed={tab==='source'} onClick={()=>setTab('source')}>Source issues</button><button aria-pressed={tab==='reference'} onClick={()=>setTab('reference')}>Status reconciliation</button></nav>
 {health.loading&&<p role="status">Loading data health…</p>}{health.error&&<div role="alert">{health.error.message}<button onClick={health.retry}>Retry health</button></div>}
 {health.data&&<DataHealth health={health.data}/>}
 {tab==='reference'&&<StatusContext key={snapshotId} snapshotId={snapshotId}/>}
 {tab==='growth'&&<><label>Rule<select value={rule} onChange={event=>{setRule(event.target.value);setCursor('');setSelected('');}}><option value="">All available rules</option><option value="R001">R001 count growth</option></select></label>
 <label>Provider NPI<input value={subject} onChange={event=>{setSubject(event.target.value);setCursor('');setSelected('');}}/></label>
 {blocked&&<p role="status">Analysis blocked</p>}
 {health.data?.evaluation.outcome==='not_evaluable'&&<p>Analysis not evaluable; missing observations are not zeros.</p>}
 {health.data?.evaluation.outcome==='failed'&&<p role="alert">Analysis failed; no clean result is available.</p>}
 {queue.loading&&<p role="status">Loading leads…</p>}{queue.error&&<div role="alert">{queue.error.message}<button onClick={queue.retry}>Retry leads</button></div>}
 {health.data?.evaluation.counts&&<p>{health.data.evaluation.counts.enumerated} subject/code/end-month units; {health.data.evaluation.counts.not_evaluable} not evaluable.</p>}
 {queue.data&&!queue.data.items.length&&!blocked&&!health.error&&health.data?.evaluation.outcome==='completed_without_signals'&&<p>No signals found</p>}
 {queue.data&&!queue.data.items.length&&!blocked&&health.data?.evaluation.outcome==='completed_with_signals'&&<p>No matching leads on this page</p>}
 {[...families].map(([family,items])=><section key={family} aria-label="Lead family"><h2>{items.length} signal {items.length===1?'window':'windows'}</h2><table><caption>Actual signal windows; fixed priority order</caption><thead><tr><th>Subject / role</th><th>HCPCS</th><th>Observation window</th><th>Eligibility</th><th>Review</th></tr></thead><tbody>{items.map(lead=><tr key={lead.signal_id}><td>{lead.subject.npi} / {lead.subject.role}</td><td>{lead.subject.code}</td><td>{lead.start_month} – {lead.end_month}</td><td>{lead.eligibility}</td><td><button onClick={()=>setSelected(lead.signal_id)}>Inspect {lead.subject.npi} {lead.subject.code} through {lead.end_month}</button></td></tr>)}</tbody></table>{items.map(lead=><RelatedCases key={lead.signal_id} signalId={lead.signal_id} onCaseOpened={onCaseOpened}/>)}</section>)}
 {queue.data?.next_cursor&&<button onClick={()=>{setCursor(queue.data!.next_cursor!);setSelected('');}}>Next page</button>}
 {cursor&&<button onClick={()=>setCursor('')}>First page</button>}
 {selected&&<SignalDetail key={selected} signalId={selected} onCreateCase={onCreateCase}/>}</>}
 </section>;
}
