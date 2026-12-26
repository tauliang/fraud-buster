import {z} from 'zod';

const count=z.int().nonnegative();
const finding=z.object({
  code:z.string(),identifiers:z.string(),volume:z.string(),restored_ids:count.nullable(),
  line_change:z.int().nullable(),possible_duplicates:count.nullable(),
  first_change:z.object({month:z.string(),stage:z.string(),affected:count}).nullable(),
});
const task=z.object({
  question_id:z.string(),status:z.string(),owner:z.string(),due_date:z.string().nullable(),
  custodian:z.string().nullable(),payer:z.string().nullable(),
});
export const briefSchema=z.object({
  classification:z.enum(['historical','synthetic']),onset:z.string(),recoveries:z.array(z.string()),
  questions:z.array(z.string()),conflicting_sources:z.boolean(),
  network:z.object({unusable:count,lines:count,limitation:z.string()}),
  request:z.object({
    delivery:z.literal('Unsent draft'),codes:z.array(z.string()),records:z.array(z.string()),
    first_month:z.string(),last_month:z.string(), tasks:z.array(task),
  }),
  review:z.object({
    codes:z.array(finding),limitations:z.array(z.string()),
    versions:z.array(z.object({version:z.string(),available_on:z.string(),current:z.boolean()})),
  }),
});
const n=(v:number)=>v.toLocaleString('en-US');
function clean(s:string){return s.replaceAll('_',' ');}
export function PairedBrief({data}:{data:z.infer<typeof briefSchema>}){
  const {review,request,network}=data;
  const training=data.classification==='synthetic';
  return <>
    <section aria-label="Review by code" className="paired-findings">
      <h4>{training?'Simulation · ':'Historical lead · '}Evidence by code</h4>
      <p>Network coverage · {n(network.unusable)} of {n(network.lines)} lines lack a usable ID. {network.limitation}</p>
      {data.conflicting_sources&&<p role="alert">Conflicting evidence. Resolve the conflict before relying on these results.</p>}
      {review.versions.length===0?<p>No approved paired audit received.</p>:
        <p>{review.versions.map(v=>'Audit '+v.version+' · '+v.available_on+' · '+(v.current?'current':'superseded')).join(' / ')}</p>}
      <div className="pair-groups">
        {review.codes.map(x=><div key={x.code}>
          <b>{x.code}</b>
          <strong>IDs · {clean(x.identifiers)}</strong>
          {x.first_change&&<p>First change at {x.first_change.stage} · {x.first_change.month} · {n(x.first_change.affected)} affected</p>}
          {x.restored_ids!==null&&<p>{n(x.restored_ids)} restored IDs · Line change {x.line_change}</p>}
          <strong>Volume · {clean(x.volume)}</strong>
          {x.possible_duplicates!==null&&<p>Possible duplicates after corrections · {x.possible_duplicates}</p>}
        </div>)}
      </div>
      <ul>{review.limitations.map(l=><li key={l}>{l}</li>)}</ul>
    </section>
    <section aria-label="Unsent records request" className="pair-request">
      <h4>{training&&'Simulation · '}{request.delivery} · {request.codes.join(' and ')}</h4>
      <p>Medicaid · State unknown · {request.first_month} through {request.last_month} ·
        Change {data.onset} · Recovery {data.recoveries.join(', ')||'unobserved'}</p>
      <div className="pair-groups">
        {request.tasks.map((t,i)=><div key={t.question_id}>
          <b>{data.questions[i]}</b>
          <p>Owner {t.owner} · {clean(t.status)} · Next review {t.due_date??'unscheduled'}</p>
          Custodian {t.custodian??'unknown'} · Payer {t.payer??'unknown'}
        </div>)}
      </div>
      <ol>{request.records.map(l=><li key={l}>{l}</li>)}</ol>
      <p>Use Restricted evidence to set review dates. Save a recommendation to create a draft export.
        Nothing is transmitted. No payment or referral action is authorized.</p>
    </section>
  </>;
}
