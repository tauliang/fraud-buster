import {useState} from 'react';
import {z} from 'zod';
import {request} from '../../api/client';
import {useResource} from '../../api/useResource';

const amount=z.number().int().nonnegative().nullable();
const nullable=z.string().nullable();
const event=z.object({id:z.string(),sequence:z.number(),kind:z.string(),code:z.string(),
  decided_on:z.string(),amount_cents:amount,units:z.number(),policy_version:nullable,
  effective_start:nullable,end_exclusive:nullable});
const root=z.object({id:z.string(),program:z.string(),payer:z.string(),code:z.string(),month:z.string(),
  status:z.string(),reason:nullable,net_paid_cents:amount,service_date:z.string(),units:z.number(),
  covered_units:z.number().nullable(),modifiers:z.array(z.string()),linkage:z.string(),
  encounter:nullable,events:z.array(event)});
const group=z.object({id:z.string(),code:z.string(),payer:z.string(),month:z.string(),
  reason:z.string(),roots:z.array(z.string()),can_confirm:z.boolean(),decision:nullable,
  payer_evidence_id:nullable});
const schema=z.object({version:z.number(),editable:z.boolean(),payments:z.object({
  status:z.string(),classification:z.string(),gap:nullable,verified_cents:amount,
  confirmed_error_cents:amount,recovered_cents:amount,potential_exposure_cents:amount,
  groups:z.array(group),roots:z.array(root)})});
const money=(n:number|null)=>n===null?'Unverified':(n/100).toLocaleString('en-US',{style:'currency',currency:'USD'});

function Review({view,path}:{view:z.infer<typeof schema>;path:string}) {
  const [result,set]=useState(view);
  const [pending,save]=useState(false);
  const [failed,fail]=useState(false);
  const data=result.payments;
  async function decide(id:string,form:HTMLFormElement) {
    const fields=new FormData(form);
    save(true);
    try{
      set(await request(path,schema,{method:'POST',body:JSON.stringify({version:result.version,group_id:id,
        decision:fields.get('decision'),reason:fields.get('reason')})}));
    }catch{fail(true);}
    finally{save(false);}
  }
  if(failed) return <p role="alert">Refresh the case to verify the current edition and your access.</p>;
  if(data.status==='unavailable') return <p>{data.gap}</p>;
  return <section aria-label="Protected payment traces">
    <h3>Payment review · {data.classification}</h3>
    <p>{data.gap}</p>
    <dl>
      <dt>Verified net payments</dt><dd>{money(data.verified_cents)}</dd>
      <dt>Potential repeat exposure</dt><dd>{money(data.potential_exposure_cents)}</dd>
      <dt>Confirmed payment errors</dt><dd>{money(data.confirmed_error_cents)}</dd>
      <dt>Actual recoveries</dt><dd>{money(data.recovered_cents)}</dd>
    </dl>
    <p>Exposure is the upper bound if one matching payment was valid. A payment error does not establish fraud.</p>
    {data.groups.map(g=><article key={g.id}>
      <h4>{g.code} · {g.payer} · {g.month} · {g.reason.replaceAll('_',' ')}</h4>
      {g.roots.map(id=><a key={id} href={'#root-'+id}> Root {id.slice(0,10)} </a>)}
      <p>Decision · {g.decision?.replaceAll('_',' ') || 'Pending'}</p>
      <p>Payer determination · {g.payer_evidence_id?.slice(0,12) || 'Unavailable'}</p>
      {result.editable && g.reason==='possible_repeat' &&
        <form key={result.version} onSubmit={e=>{e.preventDefault();void decide(g.id,e.currentTarget);}}>
          <label>Investigator decision<select name="decision">
            <option value="unresolved">Remain unresolved</option>
            <option value="distinct_services">Distinct services</option>
            {g.can_confirm && <option value="confirmed_duplicate">Confirm duplicate</option>}
          </select></label>
          <label>Rationale without personal identifiers<textarea required maxLength={500} name="reason"/></label>
          <button disabled={pending}>Record decision</button>
        </form>}
    </article>)}
    {data.roots.map(r=><details key={r.id} id={'root-'+r.id}>
      <summary>Root {r.id.slice(0,10)} · {r.code} · {r.status} · {money(r.net_paid_cents)}</summary>
      <p>{r.program} · {r.payer} · {r.service_date} · {r.reason?.replaceAll('_',' ')}</p>
      <p>{r.units} units billed · {r.covered_units ?? 'Unknown'} covered · Modifiers {r.modifiers.join(', ') || 'none'}</p>
      <p>Encounter {r.encounter?.slice(0,10) || 'unknown'} · {r.linkage}</p>
      <ol>{r.events.map(e=><li key={e.id}>
        {e.decided_on} · {e.kind} · {e.code} · {e.units} units · {money(e.amount_cents)}
        <p>{e.policy_version ? 'Rule '+e.policy_version+' from '+e.effective_start+' until '+e.end_exclusive :
            'Rule unavailable'} · Transaction {e.id.slice(0,12)}</p>
      </li>)}</ol>
    </details>)}
  </section>;
}

export function PaymentPanel({caseId}:{caseId:string}) {
  const path='/v1/cases/'+encodeURIComponent(caseId)+'/payments';
  const {data,loading}=useResource(path,signal=>request(path,schema,{signal}));
  if(loading) return <p>Checking payment authority…</p>;
  return data ? <Review key={caseId} view={data} path={path}/> :
    <p>Payment traces unavailable for this case or assignment.</p>;
}
