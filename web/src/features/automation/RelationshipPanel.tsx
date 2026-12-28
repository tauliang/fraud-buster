import {useState} from 'react';
import {z} from 'zod';
import {request} from '../../api/client';
const item=z.object({case_id:z.string(),kind:z.string(),reason:z.string(),state:z.string(),
 evidence_refs:z.array(z.string()),limitations:z.array(z.string()),prior_disposition:z.string().nullable()});
const schema=z.object({matches:z.array(item),limitations:z.array(z.string())});
type Props={caseId:string,onSaved:()=>void,version:number};
function Match({row,caseId,onSaved,version}:Props&{row:z.infer<typeof item>}){
 const [reason,setReason]=useState('');
 const [status,setStatus]=useState('');
 async function save(decision:string){
  try{
   await request('/v1/cases/'+encodeURIComponent(caseId)+'/automation/relationships',
    z.object({decision:z.string()}),{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({decision,other:row.case_id,reason,expected_version:version})});
   setStatus('Recorded '+decision);
   onSaved();
  }catch{setStatus('Refresh and check current authority.')}
 }
 return <article><h4>{row.kind} · {row.state}</h4>
  <p>{row.case_id} · {row.reason}</p>
  <p>Prior disposition — {row.prior_disposition||'none'}</p>
  <p>{row.limitations.join(' ')}</p>
  <details><summary>Supporting pins</summary>{row.evidence_refs.join(' · ')}</details>
  <label>Relationship rationale<input value={reason} onChange={e=>setReason(e.target.value)}/></label>
  {['confirm','dismiss','correct'].map(action=><button key={action} disabled={!reason.trim()} onClick={()=>save(action)}>{action}</button>)}
  <p role="status">{status}</p></article>;
}
export function RelationshipPanel({links,...props}:Props&{links:unknown}){
 const parsed=schema.safeParse(links);
 if(!parsed.success)return <p>Relationship evidence unavailable.</p>;
 return <section><h3>Related investigations</h3><p>{parsed.data.limitations.join(' ')}</p>
  {!parsed.data.matches.length&&<p>No comparable investigation in your authorized scope.</p>}
  {parsed.data.matches.map(row=><Match key={row.case_id} {...props} row={row}/>)}
 </section>;
}
