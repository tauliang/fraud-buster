import {useState} from 'react';
import {z} from 'zod';
import {Handoffs,handoffTrace} from './Handoffs';
import {Payments,paymentsSchema} from './Payments';
import {Volume,volumeSchema} from './Volume';
import {Clinical,clinicalSchema} from './Clinical';
import {Reviews,reviewsSchema} from './Reviews';
import {Reports,reportsSchema} from './Reports';
import {Evidence,evidenceSchema} from './Evidence';
import {APIError,request} from '../../api/client';
import {useResource} from '../../api/useResource';
import {Questions, type Investigation, type Apply} from './Questions';
import {Comparison,relatedSchema} from './Comparison';
import './deep.css';

const totals = z.object({released_lines:z.number(),identified_lines:z.number()});
const month = totals.extend({
  month:z.string(), coverage:z.number(), missing_id_lines:z.number(), invalid_lines:z.number(),
  source_cells:z.number(), over_prior_month:z.number().nullable()
});
const schema=z.object({
  related:relatedSchema.nullish(),
  handoffs:handoffTrace.nullable(),
  payments:paymentsSchema.nullable(),
  volume:volumeSchema.nullable(),
  clinical:clinicalSchema.nullable(),
  reviews:reviewsSchema,restricted:z.boolean(),
  reports:reportsSchema.nullable(),
  evidence:evidenceSchema,
  version:z.number(), today:z.string(), editable:z.boolean(), investigation:z.custom<Investigation>(v=>!!v&&typeof v==='object'&&'questions' in v).nullable(), choices:z.object({identifiers:z.array(z.object({label:z.string(),value:z.string()})), volume:z.array(z.object({label:z.string(),value:z.string()}))}), source:z.object({
    classification:z.enum(['historical','synthetic']), release:z.string().nullable(),
    baseline_median:z.number(), strict_cutoff:z.number(), minimum_lines:z.number(),
    first_affected_month:z.string(), first_window_end:z.string(),mean_over_baseline:z.number(),
    scoring_mean:z.number(), before:totals, after:totals, months:z.array(month).length(9)
  })
});
type Episode=z.infer<typeof schema>['source'];
const count=(value:number)=>value.toLocaleString('en-US');
const date=(value:string)=>new Date(value+'-01T00:00:00Z').toLocaleDateString('en-US',{timeZone:'UTC',year:'numeric',month:'short'});

function Timeline({source:s}:{source:Episode}){
  const [chosen,select]=useState(s.first_affected_month);
  const item=s.months.find(m=>m.month===chosen)!;
  const peak=Math.max(...s.months.map(m=>m.released_lines));
  return <>
    <h3>Billing rose as servicing IDs disappeared</h3>
    <p>First affected service month <b>{date(s.first_affected_month)}</b> · First flagged window ended <b>{date(s.first_window_end)}</b></p>
    <div className="dd-stats">
      <div>Baseline IDs <strong>{count(s.before.identified_lines)} / {count(s.before.released_lines)}</strong>Six complete months</div>
      <div>IDs after the change <strong>{count(s.after.identified_lines)} / {count(s.after.released_lines)}</strong>Three complete months</div>
      <div>Growth vs. median <strong>{s.mean_over_baseline.toFixed(2)}×</strong>Mean of {s.scoring_mean} vs. {s.baseline_median} lines</div>
    </div>
    <div className="dd-scroll"><table aria-label="97530 released lines and servicing ID coverage">
      <thead><tr><th>Service month</th><th>Published lines</th><th>Vs. prior month</th><th>Usable IDs</th><th>Coverage</th><th>Evidence</th></tr></thead>
      <tbody>{s.months.map(m=><tr key={m.month} className={m.month===chosen?'chosen':''}>
        <th scope="row">{date(m.month)}</th>
        <td><span className="dd-bar" style={{width:(m.released_lines/peak*100)+'px'}}/>{count(m.released_lines)}</td>
        <td>{m.over_prior_month===null?'—':m.over_prior_month.toFixed(2)+'×'}</td>
        <td>{count(m.identified_lines)}</td><td>{(m.coverage*100).toFixed(0)}%</td>
        <td><button type="button" aria-pressed={chosen===m.month} aria-label={'Source for '+date(m.month)} onClick={()=>select(m.month)}>Source</button></td>
      </tr>)}</tbody>
    </table></div>
    <p aria-live="polite"><strong>{date(chosen)} · {item.source_cells} source {item.source_cells===1?'row':'rows'}</strong> · {count(item.missing_id_lines)} lines missing an ID · {item.invalid_lines} invalid. Authorized source rows appear in the pinned provider dossier below.</p>
    <p>Each of the final three months had at least {s.minimum_lines} lines and exceeded {s.strict_cutoff} lines (4× the median). Counts alone cannot establish service units, intent or loss.</p>
  </>;
}

export function DeepDive({caseId,version,onChange}:{caseId:string,version:number,onChange?:()=>void}){
  const path='/v1/cases/'+encodeURIComponent(caseId)+'/deep-dive';
  const view=useResource(path+version,signal=>request(path,schema,{signal}));
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const apply:Apply=async(action,parameters)=>{
    setBusy(true);setError('');
    try{
      await request(path,schema,{method:'POST',body:JSON.stringify({version:view.data!.version,action,parameters})});
      view.retry();onChange?.();
     }catch(e){
      setError((e as Error).message);
      if(e instanceof APIError && e.status===403)view.retry();
    }
    finally {setBusy(false);}
  };
  if(view.error)return <p role="alert">{view.error.message} <button onClick={view.retry}>Retry episode</button></p>;
  if(!view.data)return <p role="status">Verifying episode…</p>;
  const {source}=view.data;
  return <section className="deep" aria-label="97530 investigation">
    <div className="dd-head"><h2>97530 deep dive</h2><b>{source.classification==='historical'?'HHS Medicaid · '+source.release:'Synthetic simulation'}</b></div>
    {!view.data.restricted&&view.data.related&&<fieldset disabled={busy} className="dd-actions">
      <Comparison data={view.data.related} editable={view.data.editable} apply={apply}/>
    </fieldset>}
    {!view.data.restricted&&<Timeline source={source}/>}
    {error&&<p role="alert">{error} <button onClick={view.retry}>Refresh investigation</button></p>}
    <fieldset disabled={busy} key={view.data.version} className="dd-actions">
      {view.data.investigation&&<><Questions state={view.data.investigation} apply={apply} choices={view.data.choices} editable={view.data.editable} today={view.data.today}/>
      <Evidence data={view.data.evidence} apply={apply} editable={view.data.editable}/>
      {view.data.handoffs&&<Handoffs trace={view.data.handoffs}/>}
      {source.classification==='synthetic'&&view.data.payments&&<p className="dd-notice"><b>Simulated payments and reviews</b> · This small training ledger has its own denominators. It cannot establish a payment for any HHS line.</p>}
      {view.data.payments&&<Payments data={view.data.payments}/>}
      {view.data.payments&&!view.data.volume&&<p>Volume analysis needs growth evidence for the current claims version.</p>}
      {view.data.volume&&<Volume data={view.data.volume}/>}
      {view.data.clinical&&<Clinical data={view.data.clinical} apply={apply} editable={view.data.editable}/>}
      </>}
      <Reviews data={view.data.reviews} apply={apply} editable={view.data.editable}/>
      {view.data.reports&&<Reports data={view.data.reports} apply={apply} editable={view.data.editable} path={path} version={view.data.version}/>}
    </fieldset>
  </section>;
}
