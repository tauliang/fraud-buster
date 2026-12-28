import {useState} from 'react';
import {z} from 'zod';
import {request} from '../../api/client';
import {useResource} from '../../api/useResource';
import {Evaluation} from './Evaluation';

const scalar=z.number().nullable();
const counts=z.record(z.string(),scalar);
const target=z.object({
  title:z.string(),goal:z.string(),owner:z.string(),reason:z.string(),status:z.string(),
  done:scalar,eligible:scalar,excluded:scalar,
});
const report=z.object({
  snapshot:z.string(),as_of:z.string(),leadership:z.boolean(),targets:z.record(z.string(),target),
  quality:counts,finance:counts,cohorts:counts.optional(),evaluation:z.unknown(),
  work:z.object({open:scalar,completed:scalar.optional(),overdue:scalar,unowned:scalar.optional(),
    blocked:scalar,open_questions:scalar.optional(),teams:counts,outcomes:counts,
    inflow_30d:scalar.optional(),throughput_30d:scalar.optional()}),
  runs:z.object({last_success:z.string().nullable(),lag_hours:scalar,failures:scalar,
    retries:scalar,partial:scalar,stale:z.boolean().nullable()}),
  tasks:z.array(z.object({case_id:z.string(),stage:z.string(),team:z.string(),age_hours:z.number(),
    overdue:z.boolean(),owned:z.boolean().optional(),blocked:z.boolean().optional()})),
});
const money=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
const labels:Record<string,string>={source:'Source amounts',possible:'Possible discrepancies',
  improper:'Confirmed improper payments',recovered:'Actual recoveries'};
function name(key:string){return labels[key]??key.replaceAll('_',' ');}
function value(n:number|null|undefined){return n==null?'Unknown':n.toLocaleString('en-US');}

export function Metrics(){
  const [masked,setMasked]=useState(false);
  const path='/v1/automation/metrics?leadership='+String(masked);
  const {loading,error,data,retry}=useResource(path,signal=>request(path,z.object({dashboard:report}),{signal}));
  const d=data?.dashboard;
  if (loading) return <p role="status">Checking workload and evidence…</p>;
  if (error || !d || masked!==d.leadership) return <p role="alert">
    Dashboard unavailable. <button type="button" onClick={retry}>Retry</button>
  </p>;
  const {work,runs}=d;
  return <section aria-label="Supervisor dashboard">
    <h2>Investigation workload</h2>
    <label><input type="checkbox" checked={masked} onChange={e=>setMasked(e.target.checked)}/> Mask for leadership</label>
    <button type="button" onClick={retry}>Refresh</button>
    <p>As of {d.as_of} · Snapshot <code>{d.snapshot.slice(0,16)}</code></p>
    {masked && <p>Small cells and case details are suppressed. Unknown includes withheld values.</p>}
    <p>{value(work.open)} open · {value(work.overdue)} overdue · {value(work.blocked)} blocked · {value(work.unowned)} unowned · {value(work.open_questions)} evidence gaps</p>
    <p>Last 30 days · {value(work.inflow_30d)} new · {value(work.throughput_30d)} completed · {value(work.completed)} closed overall</p>
    <h3>Source coverage</h3>
    <p>Last successful run · {runs.last_success??'Unknown'} · Lag {value(runs.lag_hours)} hours
      {runs.stale && ' · Stale coverage'}</p>
    <p>Failures {value(runs.failures)} · Retries {value(runs.retries)} · Partial runs {value(runs.partial)}</p>
    <p>Operational coverage includes exercises. Historical and synthetic examples cannot demonstrate pilot savings.</p>
    {Object.entries(d.cohorts??{}).map(([k,v])=><span key={k}>{name(k)} · {value(v)} </span>)}
    {!masked && <>
      <h3>Open cases by time in stage</h3>
      <ul>{Object.entries(work.teams).map(([key,n])=><li key={key}>{key} · {value(n)}</li>)}</ul>
      <ol>{d.tasks.map(t=><li key={t.case_id}>
        <a href={'#cases/'+t.case_id}>{t.team} · {name(t.stage)} · {t.age_hours} hours</a>
        {t.overdue && ' · overdue'}{t.blocked && ' · blocked'}{t.owned===false && ' · unowned'}
      </li>)}</ol>
      <p>Closed outcomes · {Object.entries(work.outcomes).map(([k,v])=><span key={k}>{name(k)} {value(v)} </span>)}</p>
    </>}
    <h3>Automation targets</h3>
    <div style={{overflowX:'auto'}}><table>
      <caption>Observed completions over eligible units. Effort uses matched minutes saved over baseline.</caption>
      <thead><tr><th>Work</th><th>Target</th><th>Done / eligible</th><th>Excluded</th><th>Status</th><th>Owner</th></tr></thead>
      <tbody>{Object.entries(d.targets).map(([key,t])=><tr key={key}>
        <th scope="row">{t.title}</th><td>{t.goal}</td><td>{value(t.done)} / {value(t.eligible)}</td>
        <td>{value(t.excluded)}</td><td>{t.status} · {t.reason}</td><td>{t.owner}</td>
      </tr>)}</tbody>
    </table></div>
    <h3>Review quality</h3>
    <ul>{Object.entries(d.quality).map(([k,v])=><li key={k}>{name(k)} · {value(v)}</li>)}</ul>
    <Evaluation data={d.evaluation}/>
    <h3>Verified financial records</h3>
    <p>Keep these measures separate. Published line counts do not establish losses or recoveries.</p>
    <dl>{Object.entries(d.finance).map(([k,v])=><div key={k}>
      <dt>{name(k)}</dt><dd>{v===null?'Unknown':money.format(v/100)}</dd>
    </div>)}</dl>
  </section>;
}
