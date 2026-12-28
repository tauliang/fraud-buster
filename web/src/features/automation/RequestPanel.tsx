import {useState} from 'react';
import {z} from 'zod';
import {request} from '../../api/client';

const schema=z.array(z.object({request_id:z.string(),question:z.string(),records:z.string(),
  codes:z.array(z.string()),start_month:z.string(),end_month:z.string(),purpose:z.string(),
  owner:z.string().nullable(),custodian:z.string().nullable(),due_date:z.string(),
  usable:z.boolean(),action:z.string(),status:z.string(),channel:z.enum(['ordinary','restricted']),
  exceptions:z.array(z.string()),native_id:z.string().nullable().optional()}));
type Props={requests:unknown;caseId?:string;onSaved?:()=>void};

export function RequestPanel({requests,caseId,onSaved}:Props) {
  const parsed=schema.safeParse(requests);
  const [state,set]=useState('');
  if (!parsed.success || !parsed.data.length) return <p>No drafts available.</p>;
  async function save(id:string) {
    set('Saving draft');
    try{
      await request('/v1/cases/'+encodeURIComponent(caseId!)+'/automation/requests',
        z.object({version:z.number(),status:z.literal('draft')}),
        {method:'POST',body:JSON.stringify({request_id:id})});
      set('Draft saved. No outreach was sent.');
      onSaved?.();
    }catch{set('Refresh the investigation before saving.');}
  }
  return <section aria-label="Records requests">
    <p>{parsed.data.filter(d=>d.usable).length} of {parsed.data.length} proposals usable · target 95%. Saving a draft sends nothing.</p>
    {parsed.data.map(d=><article key={d.request_id}>
      <h4>{d.purpose}</h4><p>{d.channel} · {d.status} · {d.codes.join(', ')} · {d.start_month} to {d.end_month}</p>
      <p>{d.records}</p><p>Owner {d.owner || 'unknown'} · Custodian {d.custodian || 'unknown'} · Due {d.due_date}</p>
      <p>{d.action}</p>{d.exceptions.map(e=><p key={e}>{e.replaceAll('_',' ')}</p>)}
      {caseId && d.usable && !d.native_id && d.status==='draft' &&
        <button type="button" disabled={!!state} onClick={()=>save(d.request_id)}>Save {d.question} draft</button>}
    </article>)}
    <p role="status">{state}</p>
  </section>;
}
