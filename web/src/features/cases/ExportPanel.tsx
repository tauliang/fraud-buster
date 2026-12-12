import {useRef,useState} from 'react';
import {z} from 'zod';
import {APIError,authenticatedFetch,request} from '../../api/client';
const artifactSchema=z.object({sha256:z.string().regex(/^[0-9a-f]{64}$/),bytes:z.number().int().min(1).max(100*1024**2)});
const exportSchema=z.object({job_id:z.string().uuid(),case_version:z.number().int().positive(),current_case_version:z.number().int().positive().optional(),state:z.enum(['queued','running','complete','failed']),artifact:artifactSchema.nullable(),summary_artifact:artifactSchema.nullable().optional(),error_code:z.string().nullable()}).refine(value=>value.state!=='complete'||value.artifact!==null);
export function ExportPanel({caseId,caseVersion}:{caseId:string,caseVersion:number}){
 const [job,setJob]=useState<z.infer<typeof exportSchema>>();const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [notice,setNotice]=useState('');const pending=useRef<number|undefined>(undefined);
 async function submit(){setBusy(true);setError('');setNotice('');pending.current??=caseVersion;setJob(undefined);try{setJob(await request('/v1/cases/'+encodeURIComponent(caseId)+'/exports',exportSchema,{method:'POST',body:JSON.stringify({expected_version:pending.current})}));pending.current=undefined;}catch(e){setError((e as Error).message);if((e as APIError).status<500)pending.current=undefined;}finally{setBusy(false);}}
 async function refresh(){setBusy(true);setError('');try{setJob(await request('/v1/exports/'+encodeURIComponent(job!.job_id),exportSchema));}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function download(summary=false){setBusy(true);setError('');let url:string|undefined;try{
  const response=await authenticatedFetch('/v1/exports/'+encodeURIComponent(job!.job_id)+(summary?'/summary':'/download'));
  const expected=summary?job!.summary_artifact!:job!.artifact!;if(!response.body)throw new APIError('integrity_failure',409);
  const reader=response.body.getReader();const chunks:Uint8Array[]=[];let size=0;
  try{for(;;){const chunk=await reader.read();if(chunk.done)break;size+=chunk.value.length;if(size>expected.bytes){await reader.cancel();throw new APIError('integrity_failure',409);}chunks.push(chunk.value);}}finally{reader.releaseLock();}
  if(size!==expected.bytes)throw new APIError('integrity_failure',409);
  const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length;}
  const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),n=>n.toString(16).padStart(2,'0')).join('');
  if(digest!==expected.sha256)throw new APIError('integrity_failure',409);
  url=URL.createObjectURL(new Blob([bytes],{type:summary?'text/html':'application/json'}));const anchor=document.createElement('a');anchor.href=url;anchor.download='case-export-'+job!.job_id+(summary?'.html':'.json');anchor.click();setNotice(summary?'Readable summary verified and downloaded':'Export verified and downloaded');
 }catch(e){setError(e instanceof APIError?e.message:'Export download is unavailable');}finally{if(url)URL.revokeObjectURL(url);setBusy(false);}}
 return <section aria-label="Frozen exports"><h2>Frozen exports</h2><p>Each export pins one case version and its attached bundles. Download access is authenticated per request; no public link or expiry is issued.</p><button disabled={busy||pending.current!==undefined} onClick={()=>void submit()}>Request pinned export</button>{pending.current!==undefined&&<button disabled={busy} onClick={()=>void submit()}>Retry export request</button>}
 {busy&&<p role="status">Export request in progress…</p>}{error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
 {job&&<><p>Export {job.state}</p><p>Export case version: {job.case_version}</p><p>Export job: {job.job_id}</p>{Math.max(caseVersion,job.current_case_version??caseVersion)>job.case_version&&<p>This export represents an earlier version. Request a new export for the current case.</p>}<button disabled={busy} onClick={()=>void refresh()}>Refresh export</button>{job.state==='failed'&&<p role="alert">Export failed: {job.error_code??'unavailable'}. Restore the evidence and update the case before requesting a new version.</p>}{job.state==='complete'&&<><p>SHA-256: {job.artifact!.sha256} · {job.artifact!.bytes} bytes</p><button disabled={busy} onClick={()=>void download()}>Download verified export</button>{job.summary_artifact&&<><p>Readable summary SHA-256: {job.summary_artifact.sha256} · {job.summary_artifact.bytes} bytes</p><button disabled={busy} onClick={()=>void download(true)}>Download verified readable summary</button></>}</>}</>}
 </section>;
}
