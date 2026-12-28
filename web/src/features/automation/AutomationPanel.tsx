import './automation.css';
import {Brief} from './Brief';
import {Quality} from './Quality';
import {RelationshipPanel} from './RelationshipPanel';
import {PaymentPanel} from './PaymentPanel';
import {RequestPanel} from './RequestPanel';
import {HypothesisPanel} from './HypothesisPanel';
import {useState} from 'react';
import {z} from 'zod';
import {request} from '../../api/client';
import {useResource} from '../../api/useResource';
import {EvidencePanel} from './EvidencePanel';

const lines=z.number().int().nonnegative().safe();
const period=z.object({scoring:z.object({released_lines:lines,identified_lines:lines,missing_id_lines:lines})});
const pair=z.object({classification:z.literal('historical'),facts:z.array(z.object({
 kind:z.string(),data:z.unknown()}))});
const comparison=z.object({codes:z.object({'97530':period,'97110':period})});
function Comparison({packet}:{packet:unknown}){
 const record=pair.safeParse(packet);
 if(!record.success)return null;
 const data=comparison.safeParse(record.data.facts.find(f=>f.kind==='comparison')?.data);
 if(!data.success)return null;
 const rows=Object.entries(data.data.codes);
 const number=(v:number)=>v.toLocaleString('en-US');
 const sum=(field:keyof z.infer<typeof period>['scoring'])=>rows.reduce((n,[,s])=>n+s.scoring[field],0);
 return <section className="comparison-summary" aria-label="Historical comparison">
  <p>HHS Medicaid · December 2022 through February 2023</p>
  <h3><strong>{number(sum('missing_id_lines'))} of {number(sum('released_lines'))}</strong> lines lack servicing IDs</h3>
  <table><thead><tr><th>Procedure</th><th>Released lines</th><th>Usable ID</th><th>Missing ID</th></tr></thead>
   <tbody>{rows.reverse().map(([code,{scoring}])=><tr key={code}><th>{code}</th>
    <td>{number(scoring.released_lines)}</td><td>{number(scoring.identified_lines)}</td>
    <td>{number(scoring.missing_id_lines)}</td></tr>)}</tbody></table>
  <p>Published lines cannot establish who delivered a service, whether it was supported or what was paid.</p>
 </section>;
}

const windowSchema=z.object({signal_id:z.string(),start_month:z.string(),end_month:z.string(),
  reason:z.string(),action:z.string()});
const response=z.object({version:z.number().optional(),packet:z.unknown(),brief:z.unknown(),editable:z.boolean().optional(),quality:z.unknown(),links:z.unknown(),payments:z.unknown(),requests:z.unknown(),hypotheses:z.unknown(),windows:z.array(windowSchema)});
type Props={caseId:string, version:number,onSaved:()=>void};

function Correction({path,id,version,onSaved}:{path:string,id:string,version:number,onSaved:()=>void}){
 const [reason,setReason]=useState('');
 const [message,setMessage]=useState('');
 async function separate(){
  try{
   const value=await request(path+'/windows/split',z.object({case_id:z.string()}),{
    method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({signal_id:id,expected_version:version,reason})});
   setMessage('Created separate case '+value.case_id);
   onSaved();
  }catch{setMessage('Refresh the case and check your assignment before retrying.')}
 }
 return <div><label>Reason for separating this window
  <input maxLength={1000} value={reason} onChange={e=>setReason(e.target.value)}/></label>
  <button disabled={!reason.trim()||!!message} onClick={separate}>Separate alert</button>
  <p role="status">{message}</p></div>;
}

export function AutomationPanel({caseId,version,onSaved}:Props){
 const path='/v1/cases/'+encodeURIComponent(caseId);
 const {data}=useResource(path+version,signal=>request(path+'/automation',response,{signal}));
 if(!data?.packet&&!data?.windows.length)return null;
 return <section aria-label="Prepared investigation" className="prepared-case">
  <h2>Investigation packet</h2>
  <p>Preliminary evidence for human review. No finding or external action has been made.</p>
  <Comparison packet={data.packet}/>
  <details><summary>Grouped alert windows</summary>
   {data.windows.map((w,i)=><div key={i}>
    <p>{w.start_month} – {w.end_month} · {w.action} · {w.reason}</p>
    {w.action==='linked'&&data.version&&!data.windows.some(x=>x.action==='split'&&x.signal_id===w.signal_id)&&
      <Correction path={path} id={w.signal_id} version={data.version} onSaved={onSaved}/>}
   </div>)}
  </details>
  {!!data.packet&&<EvidencePanel packet={data.packet}/>}
  {!!data.hypotheses&&<HypothesisPanel hypotheses={data.hypotheses}/>}
  {!!data.requests&&<RequestPanel requests={data.requests} caseId={caseId} onSaved={onSaved}/>}
  {!!data.payments&&<PaymentPanel caseId={caseId}/>}
  {!!data.links&&<RelationshipPanel links={data.links} version={version} caseId={caseId} onSaved={onSaved}/>}
  {!!data.quality&&<Quality data={data.quality}/>}
  {!!data.brief&&<Brief data={data.brief} caseId={caseId} editable={!!data.editable}/>}
 </section>;
}
