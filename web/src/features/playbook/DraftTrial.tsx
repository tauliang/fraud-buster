import {useState} from 'react';
import {z} from 'zod';
import {request} from '../../api/client';

const text=z.object({question:z.string(),request:z.string()});
const exercise=z.object({
  classification:z.enum(['public','synthetic']),generator:z.string(),
  arm:z.enum(['template','assistant']),final_arm:z.boolean(),draft_id:z.string(),focus:z.enum(['mix','units']),
  draft:text.extend({observation:z.string(),alternatives:z.string(),
    citation:z.object({bundle_id:z.string(),revision_id:z.string()})}),
  choices:z.object({mix:text,units:text}),
});
const receipt=z.object({outcome:z.enum(['accept','discard'])});
const issues={unsupported:'Unsupported statement',citation_error:'Incorrect citation',disclosure:'Unauthorized disclosure'};
const clear={unsupported:false,citation_error:false,disclosure:false};

export function DraftTrial({caseId,version}:{caseId:string,version:number}){
  const path='/v1/cases/'+encodeURIComponent(caseId)+'/draft-trial';
  const [value,setValue]=useState<z.infer<typeof exercise>>();
  const [focus,setFocus]=useState<'mix'|'units'>('mix');
  const [flags,setFlags]=useState(clear);
  const [stage,setStage]=useState<'start'|'next'|'done'>('start');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState(false);

  async function run(outcome?:'accept'|'discard'){
    setBusy(true);setError(false);
    const expected_version=version;
    try{
      if(value && outcome){
        const body={expected_version,draft_id:value.draft_id,outcome,focus,...flags};
        await request(path+'/decision',receipt,{method:'POST',body:JSON.stringify(body)});
        setStage(value.final_arm?'done':'next');
        setValue(undefined);
      }else{
        const response=await request(path,exercise,{method:'POST',body:JSON.stringify({expected_version})});
        setValue(response);setFocus(response.focus);setFlags(clear);
      }
    }catch{
      setValue(undefined);setError(true);
    }finally{setBusy(false);}
  }
  return <section aria-label="Drafting exercise">
    <h2>Drafting exercise</h2>
    <p>Available after independent review. Trial decisions stay separate from case records. Nothing is sent.</p>
    {error&&<p role="alert">Exercise unavailable. Check permissions, review status and case version. Normal review remains available.</p>}
    {stage==='done'?<p role="status">Exercise complete. Your case is unchanged.</p>:!value?
      <button disabled={busy} onClick={()=>void run()}>{stage==='start'?'Open drafting exercise':'Open next draft'}</button>:
      <fieldset disabled={busy}>
        <legend>{value.arm==='template'?'Fixed template':'Assisted draft'}</legend>
        <p>Trial exhibit · {value.classification} · {value.generator}</p>
        <h3>Source observation</h3><p>{value.draft.observation}</p>
        <p style={{overflowWrap:'anywhere'}}>Exhibit {value.draft.citation.bundle_id} · Source revision {value.draft.citation.revision_id}</p>
        <h3>Possible explanations</h3><p>{value.draft.alternatives}</p>
        <label>Edit records request<select value={focus} onChange={event=>setFocus(event.target.value as 'mix'|'units')}>
          <option value="mix">Service mix and consolidation</option><option value="units">Reporting units</option>
        </select></label>
        <h3>Unresolved question</h3><p>{value.choices[focus].question}</p>
        <h3>Records to check</h3><p>{value.choices[focus].request}</p>
        <p>Compare the draft with the pinned dossier. Mark any problems before discarding.</p>
        {Object.entries(issues).map(([key,label])=><label key={key}><input type="checkbox"
          checked={flags[key as keyof typeof flags]} onChange={e=>setFlags({...flags,[key]:e.target.checked})}/>{label}</label>)}
        <button disabled={Object.values(flags).some(Boolean)} onClick={()=>void run('accept')}>Accept for trial</button>
        <button onClick={()=>void run('discard')}>Discard draft</button>
      </fieldset>}
  </section>;
}
