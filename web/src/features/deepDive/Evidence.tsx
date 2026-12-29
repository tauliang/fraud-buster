import {useState} from 'react';
import {z} from 'zod';
import type {Apply} from './Questions';

const question=z.enum(['identifiers','volume']);
const status=z.enum(['draft','requested','blocked','unavailable','received','resolved']);
const source=z.object({
  evidence_id:z.string().regex(/^[0-9a-f]{64}$/),available_at:z.string(),
  source_type:z.enum(['handoff','claims','growth','notes','audit']),
});
const receipt=source.extend({
  version:z.string(),supersedes:z.string().nullable(),received_at:z.string(),
  effective_start:z.string(),effective_end:z.string(),custodian:z.string(),
  payer:z.string().nullable(),outcome:z.string().nullable(),
});
const request= z.object({
  question_id:question,status,records:z.string(),program:z.string(),owner:z.string(),
  service_start:z.string(),service_end:z.string(),due_date:z.string().nullable(),
  payer:z.string().nullable(),custodian:z.string().nullable(),access_basis:z.string().nullable(),
  reason:z.string().nullable(),next_step:z.string().nullable(),history:z.array(receipt),conflict:z.boolean(),
});
export const evidenceSchema=z.object({
  requests:z.array(request),
  catalog:z.array(source.extend({question_id:question,source_version:z.string()})),
});
type EvidenceData=z.infer<typeof evidenceSchema>;
type Item=z.infer<typeof request>;
type Status=Item['status'];
const titles={identifiers:'Servicing ID request',volume:'Billing volume request'};
const labels={draft:'Draft',requested:'Requested externally',received:'Received',
  blocked:'Blocked',unavailable:'Unavailable',resolved:'Resolved'};
const sources={handoff:'Reporting handoffs',claims:'Claims',growth:'Growth',notes:'Clinical references',audit:'Audit'};
const transitions:Record<Status,Status[]>={
  draft:['draft','requested','blocked','unavailable','received'],
  requested:['requested','blocked','unavailable','received'],
  blocked:['blocked','requested','unavailable','received'],
  unavailable:['unavailable','requested','blocked','received'],
  received:['received','resolved'],resolved:['received'],
};

function RequestEditor({item, catalog, apply}:{item:Item,catalog:EvidenceData['catalog'],apply:Apply}){
  const [next,select]=useState<Status>(transitions[item.status][0]);
  const stalled=next==='blocked'||next==='unavailable';
  const requested=next==='requested';
  const receiving=next==='received';
  const approved=catalog.filter(c=>c.question_id===item.question_id&&
    !item.history.some(record=>record.evidence_id===c.evidence_id));
  const missing=approved.length===0;
  return <form aria-label={titles[item.question_id]} onSubmit={event=>{
    event.preventDefault();
    const fields=Object.fromEntries([...new FormData(event.currentTarget)].filter(([,value])=>value!==''));
    apply('request',{question_id:item.question_id,status:next,...fields});
  }}>
    <div className="dd-fields">
      <label>Request status<select value={next} onChange={e=>select(status.parse(e.target.value))}>
        {transitions[item.status].map(value=><option key={value} value={value}
          disabled={(value==='received'&&missing)||(value==='resolved'&&item.conflict)}>{labels[value]}</option>)}
      </select></label>
      <label>Responsible analyst<input name="owner" required maxLength={256} defaultValue={item.owner}/></label>
      <label>Due date<input name="due_date" type="date" required={requested} defaultValue={item.due_date??''}/></label>
      <label>Custodian alias<input name="custodian" required={requested} maxLength={128}
        defaultValue={item.custodian??''} pattern="[A-Za-z0-9][A-Za-z0-9._\-]*"/></label>
    </div>
    <label>Access basis<input name="access_basis" maxLength={240} required={requested||receiving}
      defaultValue={item.access_basis??''}/></label>
    {(stalled||next==='resolved')&&<label>Reason<input name="reason" required maxLength={240}
      defaultValue={item.reason??''}/></label>}
    {stalled&&<label>Next step<input name="next_step" required maxLength={240} defaultValue={item.next_step??''}/></label>}
    {missing?<p>No approved response available for this question.</p>:receiving&&
      <label>Approved evidence<select name="evidence_id" required defaultValue="">
        <option value="">Choose a reference</option>
        {approved.map(c=><option key={c.evidence_id} value={c.evidence_id}>
          {sources[c.source_type]} · {c.source_version} · Available {c.available_at}
        </option>)}
      </select></label>}
    {requested&&<p>Use this status only for a request already made outside Fraud Buster.</p>}
    <button disabled={receiving&&missing}>Save request</button>
  </form>;
}

export function Evidence({data,apply,editable}:{data:EvidenceData,apply:Apply,editable:boolean}){
  return <section aria-label="Restricted evidence">
    <h3>Restricted evidence</h3>
    <p>Drafts send nothing. Use case-safe aliases and keep source records in the approved system.
      Receiving a response leaves the finding open for review.</p>
    {data.requests.map(item=><details key={item.question_id}>
      <summary>{titles[item.question_id]} · {labels[item.status]}</summary>
      <p>{item.program} · Service period {item.service_start} to {item.service_end} · Payer {item.payer??'unknown'}</p>
      <p>{item.records}</p>
      {item.reason&&<p>{item.reason}{item.next_step&&' · Next step · '+item.next_step}</p>}
      {item.conflict&&<p role="alert">Current responses disagree. Review both before resolving this request.</p>}
      {item.history.length>0&&<ol aria-label="Receipt history">{item.history.map(record=>
        <li key={record.evidence_id}>
          <span>{sources[record.source_type]} · {record.version}
            {record.supersedes&&' replaces '+record.supersedes}
            {record.outcome&&' · '+record.outcome.replaceAll('_',' ')}</span>
          <br/>{record.custodian} · Payer {record.payer??'unknown'} · Effective {record.effective_start} to {record.effective_end}
          <br/>Available {record.available_at} · Received {record.received_at}
        </li>)}</ol>}
      {editable?<RequestEditor item={item} catalog={data.catalog} apply={apply}/>:
        <p>{item.owner||'Unassigned'} · Due {item.due_date??'unknown'} · Custodian {item.custodian??'unknown'}
          {' '}· Access basis {item.access_basis??'pending'}</p>}
    </details>)}
  </section>;
}
