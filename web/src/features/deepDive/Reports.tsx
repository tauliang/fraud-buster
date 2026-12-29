import {useState} from 'react';
import {z} from 'zod';
import {APIError,request} from '../../api/client';
import {money} from './Payments';
import type {Apply} from './Questions';

const action=z.enum(['resolve','seek_records','request_correction','continue_review','prepare_escalation']);
const scope=z.enum(['identifiers','volume','both']);
const count=z.int().nonnegative();
const recommendation=z.object({
  action,question_id:scope,owner:z.string(),rationale:z.string(),procedure:z.string(),
});
const checkpoint=z.object({
  days:z.union([z.literal(90),z.literal(180),z.null()]),due_at:z.string().nullable(),
  cutoff:z.string(),status:z.enum(['pending','due','completed','open']),
  editions:z.array(z.string()),corrections:count,
});
const summary=z.object({
  classification:z.enum(['historical','synthetic']),action:z.string(),
  questions:z.object({identifiers:z.string(),volume:z.string()}),
  verified_difference_cents:z.int().nullable(),verified_lines:count,
  unresolved_requests:count,renewed_review:z.boolean(),
  paired:z.object({results:z.array(z.object({code:z.string(),lines:count,missing:count})),
    next_step:z.string(),network:z.string(),interpretation:z.string()}).optional(),
});
const snapshot=z.object({
  digest:z.string().regex(/^[a-f0-9]{64}$/),version:count,created_at:z.string(),summary,
});
export const reportsSchema=z.object({
  recommendation:recommendation.nullable(),exports:z.array(snapshot),
  followup:z.array(z.object({line_id:z.string(),disclosed_at:z.string(),checkpoints:z.array(checkpoint)})),
});
type ReportsData=z.infer<typeof reportsSchema>;
type Props={data:ReportsData,apply:Apply,editable:boolean,path:string,version:number};
const actions={
  resolve:'Resolve an explained question',seek_records:'Seek records',request_correction:'Request a billing correction',
  continue_review:'Continue review',prepare_escalation:'Prepare an escalation',
};
const questions={identifiers:'Servicing IDs',volume:'Billing volume',both:'Both questions'};
const statuses={pending:'Pending',due:'Due',completed:'Completed',open:'Open'};
const outcomes=new Map(Object.entries({
  open:'Open',blocked:'Blocked',explained:'Explained',data_defect:'Data defect',concern:'Concern',
  contested:'Contested',supported_service:'Supported service',missing_evidence:'Missing evidence',
  billing_error:'Billing error',reporting_defect:'Reporting defect',investigation_needed:'Investigation needed',
}));
const outcome=(code:string)=>outcomes.get(code)??'Unverified';
function utc(stamp:string){
  const date=new Date(stamp);
  return Number.isFinite(date.getTime())?date.toISOString().slice(0,19).replace('T',' ')+' UTC':'Unavailable';
}

function Recommendation({apply}:{apply:Apply}){
  const [escalation,setEscalation]=useState(false);
  return <form aria-label="Recommendation" onSubmit={event=>{
    event.preventDefault();
    const fields=Object.fromEntries(new FormData(event.currentTarget));
    apply('recommend',{procedure:'',...fields});
  }}>
    <div className="dd-fields">
      <label>Recommended action<select name="action" required defaultValue=""
        onChange={e=>setEscalation(e.target.value==='prepare_escalation')}>
        <option value="">Choose an action</option>
        {action.options.map(key=><option key={key} value={key}>{actions[key]}</option>)}
      </select></label>
      <label>Recommendation scope<select name="question_id" required defaultValue="">
        <option value="">Choose a question</option>
        {scope.options.map(key=><option key={key} value={key}>{questions[key]}</option>)}
      </select></label>
      <label>Decision owner<input name="owner" required maxLength={128}/></label>
    </div>
    {escalation&&<>
      <p>Document the dated evidence supporting escalation, contrary evidence and unresolved items.
        A missing ID or payment difference alone cannot establish intent. Identify the authorized
        decision maker and the applicable program procedure.</p>
      <label>Program procedure<input name="procedure" required maxLength={240}/></label>
    </>}
    <label>Recommendation rationale<textarea name="rationale" required maxLength={500}/></label>
    <button>Save recommendation</button>
  </form>;
}

function Followup({rows}:{rows:ReportsData['followup']}){
  return <>
    <h3>Dated follow-up</h3>
    {rows.length===0?<p>Awaiting disclosure of both first opinions.</p>:<>
      <p>Days 90 and 180 run from disclosure. Each cutoff includes only evidence both independently
        available and received by that time. Later corrections leave earlier checkpoints intact.</p>
      {rows.map((row,i)=><div key={i} className="dd-scroll">
        <table>
          <caption>Review {i+1} · Disclosed {utc(row.disclosed_at)}</caption>
          <thead><tr><th>Checkpoint</th><th>Status</th><th>Due</th><th>Evidence cutoff</th>
            <th>Source versions</th><th>Corrections</th></tr></thead>
          <tbody>{row.checkpoints.map(point=><tr key={point.days??'now'}>
            <th scope="row">{point.days===null?'Current':'Day '+point.days}</th>
            <td>{statuses[point.status]}</td><td>{point.due_at?utc(point.due_at):'—'}</td>
            <td>{utc(point.cutoff)}</td>
            <td>{point.editions.map(s=>/^(claims|handoff|growth|notes|audit) v[0-9]{1,4}$/.test(s)?
              s:'Restricted edition').join(', ')||'None'}</td>
            <td>{point.corrections}</td>
          </tr>)}</tbody>
        </table>
      </div>)}
    </>}
  </>;
}

function Summary({item}:{item:z.infer<typeof snapshot>}){
  const s=item.summary;
  const proposed=action.safeParse(s.action);
  return <section aria-label="Leadership summary">
    <h4>Leadership summary</h4>
    <p><strong>{s.classification==='synthetic'?'Synthetic simulation':'Historical investigation'}</strong>
      {' '}· Draft version {item.version} · {proposed.success?actions[proposed.data]:'Action unavailable'}</p>
    <div className="dd-stats">
      <div>Servicing IDs<strong>{outcome(s.questions.identifiers)}</strong></div>
      <div>Billing volume<strong>{outcome(s.questions.volume)}</strong></div>
      <div>Unresolved requests<strong>{s.unresolved_requests}</strong></div>
      <div>Verified difference<strong>{money(s.verified_lines?s.verified_difference_cents:null)}</strong>
        Lines checked · {s.verified_lines}</div>
    </div>
    {s.paired&&<p>{s.paired.results.map(r=>r.code+' · '+r.missing+' of '+r.lines+' missing IDs').join(' / ')}.
      {' '}Network {s.paired.network}. {s.paired.interpretation} {s.paired.next_step}</p>}
    {s.renewed_review&&<p className="dd-notice">Corrected evidence requires renewed review.</p>}
    <p>This snapshot covers the examined lines only. A verified difference cannot establish loss or intent.</p>
  </section>;
}

const artifactSchema=z.object({artifact:z.record(z.string(),z.unknown())});
const filenames={summary:'97530-leadership-summary.json',record:'97530-investigation-record.json'};

export function Reports({data,apply,editable,path,version}:Props){
  const [state,setState]=useState<'idle'|'busy'|'done'|'error'|'denied'>('idle');
  const saved=data.recommendation;
  const versions=[...data.exports].sort((a,b)=>b.version-a.version);
  async function download(digest:string,kind:keyof typeof filenames){
    setState('busy');
    try{
      const {artifact}=await request(path+'/exports/'+digest+'/'+kind,artifactSchema,{});
      const url=URL.createObjectURL(new Blob([JSON.stringify(artifact,null,2)],{type:'application/json'}));
      try{
        const link=document.createElement('a');
        link.href=url;
        link.download=filenames[kind];
        link.click();
      }finally{URL.revokeObjectURL(url);}
      setState('done');
    }catch(error){
      setState(error instanceof APIError&&[401,403].includes(error.status)?'denied':'error');
    }
  }
  if(state==='denied')return <p role="alert">Access unavailable. Reopen the case to verify permission.</p>;
  return <section aria-label="Recommendation and exports">
    <Followup rows={data.followup}/>
    <h3>Recommendation and exports</h3>
    <p>Drafts only. Saving a recommendation sends no request, makes no referral and changes no payment.
      Keep names and private references out of the rationale.</p>
    {saved&&<p>Saved recommendation · {actions[saved.action]} · {questions[saved.question_id]}</p>}
    {editable&&<Recommendation apply={apply}/>}
    {saved&&editable&&<><p>Exports use the saved recommendation. Save any changes first.</p>
      <button onClick={()=>apply('export',{})}>Create draft export</button></>}
    {versions.length>0&&<>
      <Summary item={versions[0]}/>
      <div className="dd-scroll"><table>
        <caption>Export history · Current case version {version}</caption>
        <thead><tr><th>Version</th><th>Created</th><th>Leadership</th><th>Restricted investigation</th></tr></thead>
        <tbody>{versions.map(item=><tr key={item.digest}>
          <th scope="row">{item.version}</th><td>{utc(item.created_at)}</td>
          <td><button disabled={state==='busy'} onClick={()=>void download(item.digest,'summary')}>Download summary</button></td>
          <td><button disabled={state==='busy'} onClick={()=>void download(item.digest,'record')}>Download record</button></td>
        </tr>)}</tbody>
      </table></div>
      {state==='done'&&<p role="status">Draft downloaded. Keep restricted records in approved storage.</p>}
      {state==='error'&&<p role="alert">Download unavailable. Check access and try again.</p>}
    </>}
  </section>;
}
