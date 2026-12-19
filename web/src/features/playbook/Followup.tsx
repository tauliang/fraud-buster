import {useState} from 'react';
import {z} from 'zod';
import {authenticatedFetch,request} from '../../api/client';

const outcomes=z.enum(['pending','unresolved','explained','data_defect','independently_supported']);
const source=z.object({
  finding_id:z.string(),source_record:z.string(),authority:z.string(),question_id:z.string(),
  version:z.string(),supersedes:z.string().nullable(),outcome:outcomes,
  effective_start:z.string(),effective_end:z.string(),available_at:z.string(),
  classification:z.enum(['synthetic','investigator']),
});
const linked=source.extend({actor:z.string(),received_at:z.string()});
const snapshot=z.object({
  status:z.string(),days:z.number().nullable(),due_at:z.string().nullable(),cutoff:z.string(),
  counts:z.record(outcomes,z.number()),denominator:z.number(),missing_evidence:z.number(),
  items:z.array(z.object({question_id:z.string(),question:z.string(),outcome:outcomes,
                         conflict:z.boolean(),sources:z.array(linked)})),
});
const report=z.object({
  original_opinions:z.array(z.string()),decision_at:z.string(),timezone:z.literal('UTC'),
  case_version:z.number(),classification:source.shape.classification.nullable(),
  can_record:z.boolean(),catalog_status:z.string(),
  current:snapshot,checkpoints:z.array(snapshot),history:z.array(linked),
  approved:z.array(source.extend({evidence_id:z.string()})),
  audit:z.object({audit_id:z.string(),actor:z.string(),action:z.string(),accessed_at:z.string()}),
});

function label(value:string){return value.replaceAll('_',' ');}

function Source({record}:{record:z.infer<typeof source>}){
  return <>
    <strong>{label(record.outcome)}</strong> · {label(record.authority)} {record.source_record}
    {' · '}{record.finding_id} v{record.version}
    {record.supersedes && <> replaces v{record.supersedes}</>}
    <br/>Effective {record.effective_start} to {record.effective_end} · Available {record.available_at}
  </>;
}

function Checkpoint({value}:{value:z.infer<typeof snapshot>}){
  return <article>
    <h4>{value.days?'Day '+value.days:'Current evidence'} · {value.status}</h4>
    {value.due_at&&<p>Due {value.due_at}</p>}
    <p>Evidence cutoff {value.cutoff}</p>
    <p>{outcomes.options.map(k=>label(k)+' '+value.counts[k]+'/'+value.denominator).join(' · ')}</p>
    {value.missing_evidence>0&&<p>Missing independent evidence for {value.missing_evidence} of {value.denominator} questions.</p>}
    {value.items.map(item=><div key={item.question_id}>
      <p>{item.question} — <strong>{label(item.outcome)}</strong></p>
      {item.conflict&&<p role="alert">Sources disagree. Review both records before drawing a conclusion.</p>}
      {item.sources.map(s=><p key={s.finding_id}><Source record={s}/><br/>Received {s.received_at} by {s.actor}</p>)}
    </div>)}
  </article>;
}

export function Followup({base}:{base:string}){
  const [value,setValue]=useState<z.infer<typeof report>>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState(false);
  const [downloaded,setDownloaded]=useState(false);
  async function load(action:'view'|'export'|'record',evidenceId?:string){
    setBusy(true);setError(false);setDownloaded(false);
    try{
      if(action==='export'){
        const response=await authenticatedFetch(base+'/export');
        const url=URL.createObjectURL(await response.blob());
        const link=document.createElement('a');
        link.href=url;
        link.download='evidence-followup.json';
        link.click();
        URL.revokeObjectURL(url);
        setDownloaded(true);
      }else{
        const init=action==='record'?{method:'POST',body:JSON.stringify({
          expected_version:value!.case_version,evidence_id:evidenceId,
        })}:{};
        setValue(await request(base,report,init));
      }
    }catch{
      setValue(undefined);setError(true);
    }finally{setBusy(false);}
  }

  return <section aria-label="Evidence follow-up">
    <h3>Evidence follow-up</h3>
    <button disabled={busy} onClick={()=>void load('view')}>{value?'Refresh evidence':'Open evidence follow-up'}</button>
    {error&&<p role="alert">Evidence unavailable. Check access and reload the case before trying again.</p>}
    {value&&<>
      <p>Decision recorded {value.decision_at} ({value.timezone}). First opinions recorded as {value.original_opinions.map(label).join(' and ')}.</p>
      <p><strong>{value.classification==='synthetic'?'Synthetic exercise':value.classification==='investigator'?'Investigator evidence':'No independent records linked'}</strong></p>
      <p>A deadline never clears a question. Independent support warrants review and does not establish fraud.</p>
      <Checkpoint value={value.current}/>
      {value.checkpoints.map(item=><Checkpoint key={item.days} value={item}/>)}
      {value.history.length>0&&<details><summary>Evidence history ({value.history.length})</summary>
        <ol>{value.history.map(s=><li key={JSON.stringify([s.finding_id,s.version])}>
          Question {s.question_id} · <Source record={s}/><br/>Received {s.received_at} by {s.actor}
        </li>)}</ol>
      </details>}
      {value.can_record&&<>
        <h4>Approved independent records</h4>
        {value.catalog_status!=='ready'?<p>Ask the operator to configure the approved records file.</p>:
          value.approved.length===0&&<p>No new records available.</p>}
        {value.approved.map(item=><article key={item.evidence_id}>
          <p>{item.classification} · {value.current.items.find(q=>q.question_id===item.question_id)?.question}</p>
          <p><Source record={item}/></p>
          <button disabled={busy} onClick={()=>void load('record',item.evidence_id)}>Link {item.source_record} v{item.version}</button>
        </article>)}
      </>}
      <p>Audit {value.audit.audit_id} · {value.audit.action} by {value.audit.actor} at {value.audit.accessed_at}</p>
      <button disabled={busy} onClick={()=>void load('export')}>Export follow-up JSON</button>
      {downloaded&&<p role="status">Follow-up exported with a separate audit receipt.</p>}
    </>}
  </section>;
}
