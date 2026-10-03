import {useRef,useState} from 'react';
import {z} from 'zod';
import {request,scopeSchema} from '../../api/client';
import {useResource} from '../../api/useResource';
const rows=z.array(z.record(z.string(),z.unknown()));
const previewSchema=z.object({original:rows,normalized:rows,scope:scopeSchema,preview_rows:z.number().int().nonnegative(),evidence_rows:z.number().int().nonnegative(),truncated:z.boolean(),limit:z.number().int().nonnegative()});
const jobSchema=z.object({request_id:z.string(),status:z.string()});
const resultSchema=z.object({items:rows,rows:z.number().int().nonnegative(),bytes:z.number().int().nonnegative(),truncated:z.boolean(),limits:z.record(z.string(),z.unknown())});
export function RowTable({caption,items}:{caption:string,items:Record<string,unknown>[]}){
 const columns=[...new Set(items.flatMap(row=>Object.keys(row)))];
 return <div className="scroll"><table><caption>{caption}</caption><thead><tr>{columns.map(key=><th key={key}>{key}</th>)}</tr></thead><tbody>{items.map((row,i)=><tr key={i}>{columns.map(key=><td key={key}>{row[key]===null||row[key]===undefined?'Unavailable':typeof row[key]==='object'?JSON.stringify(row[key]):String(row[key])}</td>)}</tr>)}</tbody></table>{!items.length&&<p>No rows in this bounded result</p>}</div>;
}
export function EvidenceRows({signalId,snapshotId,npi,role,dataset}:{signalId:string,snapshotId:string,npi:string,role:string,dataset:string}){
 const [show,setShow]=useState(false);const [job,setJob]=useState<z.infer<typeof jobSchema>&{template:string}>();const [result,setResult]=useState<z.infer<typeof resultSchema>>();const [error,setError]=useState('');const [busy,setBusy]=useState(false);const neighborhood=job?.template==='relationship_neighborhood';
 const pending=useRef<{key:string,body:string,template:string}|undefined>(undefined);
 const preview=useResource(show?signalId:'',signal=>show?request('/v1/signals/'+encodeURIComponent(signalId)+'/preview?limit=100',previewSchema,{signal},snapshotId):Promise.resolve(null));
 async function submit(kind:'contributing_cells'|'relationship_neighborhood'){
  setBusy(true);setError('');setResult(undefined);setJob(undefined);
  pending.current??={key:crypto.randomUUID(),template:kind,body:JSON.stringify({template_id:kind,snapshot_id:snapshotId,parameters:kind==='contributing_cells'?{signal_id:signalId}:{npi,role,dataset}})};
  try{setJob({...await request('/v1/query-jobs',jobSchema,{method:'POST',headers:{'Idempotency-Key':pending.current.key},body:pending.current.body}),template:pending.current.template});pending.current=undefined;}catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 async function refresh(){setBusy(true);setError('');try{const latest=await request('/v1/query-jobs/'+encodeURIComponent(job!.request_id),jobSchema);setJob({...latest,template:job!.template});if(['complete','partial'].includes(latest.status))setResult(await request('/v1/query-jobs/'+encodeURIComponent(latest.request_id)+'/result',resultSchema,{},snapshotId));}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 let visible=result?.items.slice(0,100)??[];
 if(neighborhood&&result){const nodes=new Set<string>();visible=[];for(const row of result.items){const proposed=[String(row.billing_npi),String(row.servicing_npi)];if(new Set([...nodes,...proposed]).size<=100&&visible.length<500){proposed.forEach(n=>nodes.add(n));visible.push(row);}}}
 return <section aria-label="Source extracts"><h3>Source extracts and bounded queries</h3><p>Amounts are unqualified source diagnostics, including nonfinite values.</p><button onClick={()=>setShow(true)}>Show source preview</button>
 {show&&preview.loading&&<p role="status">Loading preview…</p>}{preview.error&&<p role="alert">{preview.error.message}<button onClick={preview.retry}>Retry preview</button></p>}
 {preview.data&&<><p>Showing at most {preview.data.limit} rows; {preview.data.truncated?'truncated':'complete'}; {preview.data.evidence_rows} contributing source rows.</p><RowTable caption="Original publisher fields and physical locators" items={preview.data.original}/><RowTable caption="Normalized fields and quality flags" items={preview.data.normalized}/></>}
 <button disabled={busy||!!pending.current} onClick={()=>void submit('contributing_cells')}>View contributing rows</button><button disabled={busy||!!pending.current} onClick={()=>void submit('relationship_neighborhood')}>View role co-occurrence</button>
 {busy&&<p role="status">Query request in progress…</p>}{error&&<p role="alert">{error}</p>}{pending.current&&<button disabled={busy} onClick={()=>void submit(pending.current!.template as 'contributing_cells'|'relationship_neighborhood')}>Retry query</button>}
 {job&&<><p>Query {job.status}</p><p>Durable request ID: {job.request_id}</p><button disabled={busy} onClick={()=>void refresh()}>Refresh query</button>{['failed','blocked','cancelled'].includes(job.status)&&<p role="alert">Query {job.status}; no complete result is available.</p>}</>}
 {result&&<><p>{result.truncated?'Partial query result':'Complete bounded query result'} · {result.rows} returned rows · {result.bytes} bytes</p><p>Limits: {JSON.stringify(result.limits)}</p>{neighborhood&&<p>Role co-occurrence; no ownership inference. At most 100 nodes and 500 edges; {result.items.length-visible.length} hidden edges.</p>}<RowTable caption={neighborhood?'Provider co-occurrence table':'Contributing rows, first 100 returned rows'} items={visible}/></>}
 </section>;
}
