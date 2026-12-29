import {useId,useImperativeHandle,useRef,useState,type Ref,type ReactElement} from 'react';
import {APIError,authenticatedFetch} from '../../api/client';
import type {EvidenceRequest,Supplement} from './contracts';

type Scope={dataset:string,program:string,provider_role:string,cohort:string};
type RecordCommand=(kind:string,parameters:Record<string,unknown>)=>void;
type RequestStatus=EvidenceRequest['status'];

// Keep these choices in sync with apply_record_command in cases/records.py.
// All states also allow editing the owner, due date and response links.
const transitions:Record<RequestStatus,RequestStatus[]>={
 draft:['requested','unavailable'],
 requested:['received','unavailable'],
 received:['resolved','unavailable'],
 unavailable:['requested'],
 resolved:['requested'],
};
const guidance:Record<RequestStatus,string>={
 draft:'After requesting the records, select requested. If the records cannot be obtained, select unavailable.',
 requested:'When the records arrive, link a response and select received.',
 received:'Check whether the response answers the question before marking it resolved.',
 unavailable:'If the records become available to request again, select requested.',
 resolved:'Select requested to reopen this question if new evidence is needed.',
};

function RequestRow({item,supplements,disabled,onCommand}:{item:EvidenceRequest,supplements:Supplement[],disabled:boolean,onCommand?:RecordCommand}):ReactElement{
 const [status,setStatus]=useState(item.status);
 const [owner,setOwner]=useState(item.owner);
 const [due,setDue]=useState(item.due_date??'');
 const [outcome,setOutcome]=useState('');
 const [responses,setResponses]=useState(item.response_ids);
 const hintId=useId();
 const changing=status!==item.status;
 const needsReason=changing&&(status==='resolved'||status==='unavailable'||item.status==='resolved');
 const needsResponse=status==='received'||status==='resolved';
 const reason=outcome.trim();
 const responseChanged=responses.length!==item.response_ids.length||responses.some(id=>!item.response_ids.includes(id));
 const changed=changing||owner!==item.owner||(due||null)!==item.due_date||responseChanged||
   (reason!==''&&reason!==item.outcome_reason);
 const problems:string[]=[];
 if(!owner.trim())problems.push('Enter a request owner.');
 if(needsResponse&&!responses.length)problems.push(supplements.length
   ?'Link at least one response to this request.'
   :'Attach a supplemental record below, then link it to this request.');
 if(needsReason&&!reason)problems.push(item.status==='resolved'
   ?'Explain why you need to reopen this question in Outcome reason.'
   :'Enter an outcome reason to mark the request '+status+'.');
 const hint=problems.length?problems.join(' '):changing
   ?'Update the request to record this change. No message will be sent.'
   :guidance[item.status];
 return <article>
  <h3>{item.question}</h3>
  <p>Requested records: {item.records}</p>
  <p>Recorded status: {item.status} · owner: {item.owner} · due: {item.due_date??'Unknown'}</p>
  <p>Created: {item.created_at} · {item.created_by}</p>
  {item.outcome_reason&&<p>Outcome: {item.outcome_reason}</p>}
  {item.status==='unavailable'&&<p>Remaining evidence gap: records unavailable</p>}
  {item.status==='received'&&<p>Response received; the question remains unresolved.</p>}
  {onCommand&&<>
   <label>Request status for {item.question}
    <select value={status} aria-describedby={hintId} onChange={e=>setStatus(e.target.value as RequestStatus)}>
     {[item.status,...transitions[item.status]].map(s=><option key={s}>{s}</option>)}
    </select>
   </label>
   <label>Owner for {item.question}<input required maxLength={256} value={owner} onChange={e=>setOwner(e.target.value)}/></label>
   <label>Due date for {item.question}<input type="date" value={due} onChange={e=>setDue(e.target.value)}/></label>
   <label>Outcome reason for {item.question}
    <textarea required={needsReason} maxLength={4000} value={outcome} onChange={e=>setOutcome(e.target.value)}/>
   </label>
   {supplements.length>0&&<fieldset>
    <legend>Attached responses for {item.question}</legend>
    {supplements.map(s=>{
     const linked=responses.includes(s.supplement_id);
     return <label key={s.supplement_id}>
      <input type="checkbox" checked={linked} disabled={!linked&&responses.length>=100}
       onChange={e=>setResponses(e.target.checked?[...responses,s.supplement_id]:responses.filter(id=>id!==s.supplement_id))}/>
      Link response: {s.title}
     </label>;
    })}
    {responses.length>=100&&<p>Each request can link up to 100 responses.</p>}
   </fieldset>}
   <p id={hintId} aria-live="polite">{hint}</p>
   <button aria-describedby={hintId} disabled={disabled||!changed||problems.length>0}
    onClick={()=>onCommand('update_evidence_request',{
     request_id:item.request_id,status,owner,due_date:due||null,
     response_ids:responseChanged?responses:item.response_ids,...(reason?{outcome_reason:reason}:{}),
    })}>Update request</button>
  </>}
 </article>;
}

export type RequestSuggestion={question:string,records:string};
export type RequestEditor={prepare:(suggestion:RequestSuggestion)=>void};

export function EvidenceRequests({caseId,requests,supplements,canEdit,disabled,scopes,onCommand,editor}:{editor?:Ref<RequestEditor>,caseId:string,requests:EvidenceRequest[],supplements:Supplement[],canEdit:boolean,disabled:boolean,scopes:Scope[],onCommand:RecordCommand}):ReactElement{
 const [question,setQuestion]=useState('');const [records,setRecords]=useState('');const [owner,setOwner]=useState('');const [due,setDue]=useState('');
 const questionField=useRef<HTMLTextAreaElement>(null);
 const [keepDraft,setKeepDraft]=useState(false);
 useImperativeHandle(editor,()=>({
   prepare(suggestion) {
     if(!canEdit)return;
     if(question||records){
       setKeepDraft(true);
     }else{
       setQuestion(suggestion.question);
       setRecords(suggestion.records);
       setKeepDraft(false);
     }
     questionField.current?.focus();
   },
 }));
 const [file,setFile]=useState<File>();const [title,setTitle]=useState('');const [publisher,setPublisher]=useState('');const [source,setSource]=useState('');const [observed,setObserved]=useState('');const [known,setKnown]=useState('');const [retrieved,setRetrieved]=useState('');const [start,setStart]=useState('');const [end,setEnd]=useState('');const [applicability,setApplicability]=useState('');const [conflicts,setConflicts]=useState('');
 const [identity,setIdentity]=useState({npi:'',provider_role:'',program:'',state:'',service:'',observation_start:'',observation_end:''});
 const [downloadBusy,setDownloadBusy]=useState(false);
 const [selected,setSelected]=useState<number[]>([]);const [error,setError]=useState('');const [reading,setReading]=useState(false);
 async function attach(){
  setError('');setReading(true);
  try{
   if(!file||!file.size||file.size>10*1024**2)throw new Error('Select a nonempty file of at most 10 MiB');
   const bytes=new Uint8Array(await file.arrayBuffer());
   const digest=await crypto.subtle.digest('SHA-256',bytes);
   const expected_sha256=Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join('');
   const content_base64=btoa(Array.from(bytes,n=>String.fromCharCode(n)).join(''));
   onCommand('attach_supplement',{filename:file.name,media_type:file.type||'application/octet-stream',title,publisher:publisher||null,source_url:source||null,observed_at:observed||null,known_at:known||null,retrieved_at:retrieved,effective_start:start||null,effective_end:end||null,applicability,applicability_scope:Object.fromEntries(Object.entries(identity).map(([key,value])=>[key,value||null])),conflicts:conflicts.split('\n').map(s=>s.trim()).filter(Boolean),required_scopes:selected.map(i=>{const {dataset,program,provider_role,cohort}=scopes[i];return {dataset,program,provider_role,cohort};}),expected_sha256,content_base64});
  }catch(e){setError((e as Error).message);}finally{setReading(false);}
 }
 async function download(item:Supplement){
  setError('');setDownloadBusy(true);let url:string|undefined;
  try{
   const response=await authenticatedFetch('/v1/cases/'+encodeURIComponent(caseId)+'/supplements/'+item.supplement_id+'/download');
   if(!response.body)throw new APIError('integrity_failure',409);
   const reader=response.body.getReader();const chunks:Uint8Array[]=[];let size=0;
   try{for(;;){const chunk=await reader.read();if(chunk.done)break;size+=chunk.value.length;if(size>item.artifact.bytes){await reader.cancel();throw new APIError('integrity_failure',409);}chunks.push(chunk.value);}}finally{reader.releaseLock();}
   if(size!==item.artifact.bytes)throw new APIError('integrity_failure',409);
   const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length;}
   const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),n=>n.toString(16).padStart(2,'0')).join('');
   if(digest!==item.artifact.sha256)throw new APIError('integrity_failure',409);
   url=URL.createObjectURL(new Blob([bytes],{type:'application/octet-stream'}));const anchor=document.createElement('a');anchor.href=url;anchor.download=item.filename;anchor.click();
  }catch(e){setError(e instanceof APIError?e.message:'Supplement download is unavailable');}finally{if(url)URL.revokeObjectURL(url);setDownloadBusy(false);}
 }
 return <section aria-label="Evidence tracking"><h2>Tracked evidence requests</h2><p>No request or referral is sent. Draft and requested statuses track preparation and investigation work only.</p><p>Receiving a file does not resolve a question. Unavailable records remain evidence gaps.</p>
 {requests.map(item=><RequestRow key={item.request_id+JSON.stringify(item)} item={item} supplements={supplements} disabled={disabled} onCommand={canEdit?onCommand:undefined}/>)}
 {canEdit&&<>{keepDraft&&(question||records)&&<p role="status">Finish or clear the current question and records before preparing another request.</p>}
 <label>Request question<textarea ref={questionField} maxLength={2000} value={question} onChange={e=>setQuestion(e.target.value)}/></label><label>Requested records<textarea maxLength={4000} value={records} onChange={e=>setRecords(e.target.value)}/></label><label>Request owner<input maxLength={256} value={owner} onChange={e=>setOwner(e.target.value)}/></label><label>Request due date<input type="date" value={due} onChange={e=>setDue(e.target.value)}/></label><button disabled={disabled||!question.trim()||!records.trim()||!owner.trim()} onClick={()=>onCommand('create_evidence_request',{question,records,owner,due_date:due||null})}>Save request draft</button></>}
 <h2>Supplemental records</h2><p>All attachments are provisional. A verified digest establishes byte integrity; it does not qualify truth, authority, independent corroboration or R002 activation.</p>
 {supplements.map(s=><article key={s.supplement_id}><h3>{s.title}</h3><p>Provisional · {s.publisher??'Publisher unknown'} · {s.media_type} · {s.artifact.bytes} bytes</p><p>Observed: {s.observed_at??'Unknown'} · first known: {s.known_at??'Unknown'} · retrieved: {s.retrieved_at}</p><p>Effective: {s.effective_start??'Unknown'} – {s.effective_end??'Unknown'}</p><p>{s.applicability}</p><dl>{Object.entries(s.applicability_scope).map(([key,value])=><div key={key}><dt>{key.replaceAll('_',' ')}</dt><dd>{value??'Unknown'}</dd></div>)}</dl>{s.conflicts.map((text,i)=><p key={i}>Conflict or limitation: {text}</p>)}{s.source_url&&<p>Source: {s.source_url}</p>}<p>SHA-256: {s.artifact.sha256}</p><button disabled={downloadBusy} onClick={()=>void download(s)}>Download {s.filename}</button></article>)}
 {canEdit&&<fieldset disabled={reading}><legend>Attach provisional supplemental record</legend><label>Supplement file<input type="file" onChange={e=>setFile(e.target.files?.[0])}/></label><label>Supplement title<input maxLength={256} value={title} onChange={e=>setTitle(e.target.value)}/></label><label>Source publisher (blank means unknown)<input maxLength={256} value={publisher} onChange={e=>setPublisher(e.target.value)}/></label><label>Source HTTP(S) URL<input maxLength={2000} value={source} onChange={e=>setSource(e.target.value)}/></label><label>Source observed date<input type="date" value={observed} onChange={e=>setObserved(e.target.value)}/></label><label>First known date<input type="date" value={known} onChange={e=>setKnown(e.target.value)}/></label><label>Retrieval date<input type="date" value={retrieved} onChange={e=>setRetrieved(e.target.value)}/></label><label>Effective start<input type="date" value={start} onChange={e=>setStart(e.target.value)}/></label><label>Effective end<input type="date" value={end} onChange={e=>setEnd(e.target.value)}/></label>
 {Object.entries(identity).map(([key,value])=><label key={key}>Applicable {key.replaceAll('_',' ')} (blank means unknown)<input maxLength={256} type={key.startsWith('observation_')?'date':'text'} value={value} onChange={e=>setIdentity({...identity,[key]:e.target.value})}/></label>)}
 <label>Applicability and limitations<textarea maxLength={4000} value={applicability} onChange={e=>setApplicability(e.target.value)}/></label><label>Conflicting source fields (one per line)<textarea maxLength={40000} value={conflicts} onChange={e=>setConflicts(e.target.value)}/></label><fieldset><legend>Required source access scopes</legend>{scopes.map((s,i)=><label key={i}><input type="checkbox" checked={selected.includes(i)} onChange={e=>setSelected(e.target.checked?[...selected,i]:selected.filter(n=>n!==i))}/>{s.dataset} · {s.program} · {s.provider_role} · {s.cohort}</label>)}</fieldset>
 <button disabled={disabled||!file||!title.trim()||!retrieved||!applicability.trim()||!selected.length} onClick={()=>void attach()}>Attach supplemental record</button></fieldset>}{error&&<p role="alert">{error}</p>}
 </section>;
}
