import {useEffect, useState} from 'react';
import {z} from 'zod';
import {request} from '../../api/client';
import {Exhibit} from './Quality';

const schema=z.object({
  brief_id:z.string(), template:z.string(), reason:z.string(), suggestion:z.string().nullable(),
  lines:z.array(z.object({heading:z.string(),text:z.string(),evidence_refs:z.array(z.string())})),
  choices:z.record(z.string(),z.string()),
});
const receipt=z.object({review:z.object({action:z.enum(['attest','reject'])})});

export function Brief({data,caseId,editable}:{data:unknown;caseId:string;editable:boolean}){
  const result=schema.safeParse(data);
  return result.success ? <Draft key={result.data.brief_id} draft={result.data} caseId={caseId} editable={editable}/> : null;
}

function Draft({draft,caseId,editable}:{draft:z.infer<typeof schema>;caseId:string;editable:boolean}){
  const [choice,edit]=useState('template');
  const [state,record]=useState('open');
  const [seconds,setSeconds]=useState(0);
  useEffect(()=>{
    if (!editable || state!=='open') return;
    const tick=window.setInterval(()=>{
      if(document.visibilityState==='visible' && document.hasFocus()) setSeconds(s=>Math.min(86400,s+1));
    },1000);
    return ()=>window.clearInterval(tick);
  },[state,editable]);
  async function save(action:'attest'|'reject'){
    record('saving');
    try {
      const response=await request('/v1/cases/'+encodeURIComponent(caseId)+'/automation/brief',receipt,{
        method:'POST',body:JSON.stringify({brief_id:draft.brief_id,action,choice,active_seconds:seconds}),
      });
      record(response.review.action);
    } catch { record('error'); }
  }
  if (state==='error') return <p role="alert">Review unavailable. Refresh the case and check access.</p>;
  return <section aria-label="Investigation brief">
    <h3>Draft investigation brief</h3>
    <p>Internal only · {draft.template} · {draft.suggestion?'Local assistance':'Template, '+draft.reason.replaceAll('_',' ')}</p>
    {draft.lines.map((line,index)=><p key={index}>
      <strong>{line.heading}</strong> · {line.text}
      {line.evidence_refs.map(id=><Exhibit key={id} id={id}/>)}
    </p>)}
    {draft.suggestion && <p>Optional question · {draft.suggestion}</p>}
    <p>Proposed next step · {draft.choices.template}</p>
    {editable && (state==='open' || state==='saving' ?
      <fieldset disabled={state==='saving'}>
        <legend>Review the internal draft. This sends nothing and does not decide the case.</legend>
        <label>Edit next step <select value={choice} onChange={e=>edit(e.target.value)}>
          {Object.keys(draft.choices).map(k=><option key={k} value={k}>{k}</option>)}
        </select></label>
        <p>Final wording · {draft.choices[choice]}</p>
        <button type="button" onClick={()=>save('attest')}>Attest to this draft</button>
        <button type="button" onClick={()=>save('reject')}>Reject draft</button>
      </fieldset> : <p role="status">Recorded · {state}</p>)}
  </section>;
}
