import {z} from 'zod';
import type {Apply} from './Questions';

const count=z.int().nonnegative();
const selection=z.object({month:z.string(),line_id:z.string(),random:z.boolean(),targeted:z.array(z.string())});
const sampleSchema=z.object({
  plan:z.object({sampled_on:z.string(),seed:z.string(),per_month:count,high_units:count}),
  claims_version:z.string(),growth_version:z.string(),eligible:count,
  strata:z.array(z.object({month:z.string(),complete:z.boolean(),eligible:count,requested:count,
    drawn:count,shortfall:count,targeted:count,overlap:count})).length(9),
  selected:z.array(selection),
});
const tally=z.object({selected:count,examined:count,pending:count,supported:count,
  unsupported:count,disputed:count,missing:count});
const summarySchema=z.object({random:tally,targeted:tally,unique:tally,overlap:count});
const outcomeSchema=z.object({
  line_id:z.string(),source_version:z.string(),owner:z.string(),next_action:z.string(),
  outcome:z.enum(['supported','unsupported','disputed','missing']),
  care:z.string(),units:z.string(),rule_version:z.string().nullable(),
  citations:z.array(z.string()),rationale:z.array(z.string()),
});
export const clinicalSchema=z.object({
  sample:sampleSchema.nullable(),outcomes:z.array(outcomeSchema),summary:summarySchema.nullable(),
});
export type ClinicalData=z.infer<typeof clinicalSchema>;

function Draw({apply}:{apply:Apply}){
  return <form className="dd-fields" onSubmit={event=>{
    event.preventDefault();
    const form=new FormData(event.currentTarget);
    apply('sample',{seed:form.get('seed'),per_month:Number(form.get('per_month')),high_units:Number(form.get('high_units'))});
  }}>
    <label>Sampling seed<input name="seed" required maxLength={128} defaultValue="demo-97530"/></label>
    <label>Random lines per month<input name="per_month" required min={1} max={100000} type="number" defaultValue={2}/></label>
    <label>Target units at or above<input name="high_units" required min={1} max={100000} type="number" defaultValue={4}/></label>
    <button>Freeze sample</button>
  </form>;
}

function Summary({summary}:{summary:z.infer<typeof summarySchema>}){
  return <>
    <div className="dd-scroll"><table aria-label="Clinical outcomes by sample">
      <thead><tr><th>Group</th><th>Selected</th><th>Examined</th><th>Pending</th><th>Supported</th>
        <th>Unsupported</th><th>Disputed</th><th>Missing</th></tr></thead>
      <tbody>{(['random','targeted','unique'] as const).map(key=>{
        const t=summary[key];
        return <tr key={key}><th scope="row">{{random:'Random',targeted:'Targeted',unique:'Distinct lines'}[key]}</th>
          <td>{t.selected}</td><td>{t.examined}</td><td>{t.pending}</td>
          <td>{t.supported}</td><td>{t.unsupported}</td><td>{t.disputed}</td><td>{t.missing}</td>
        </tr>;
      })}</tbody>
    </table></div>
    <p>{summary.overlap} lines belong to both groups. Each counts once in distinct lines.
      {' '}Conclusions apply only to the lines reviewed.</p>
  </>;
}

function Outcome({item}:{item:z.infer<typeof outcomeSchema>}){
  return <article aria-label={'Clinical findings for '+item.line_id}>
    <h4>{item.line_id} · {item.outcome}</h4>
    <p><strong>Care {item.care} · Units {item.units}</strong> · Rule {item.rule_version??'unavailable'}</p>
    <ul>{item.rationale.map((reason,index)=><li key={index}>{reason}</li>)}</ul>
    <p>{item.owner} · Next step · {item.next_action.replaceAll('_',' ')}</p>
    <details><summary>Protected citations · Notes {item.source_version}</summary>
      <p>Use the approved clinical source for this case to follow these references.</p>
      <ul>{item.citations.map(ref=><li key={ref}>{ref}</li>)}</ul>
    </details>
  </article>;
}

type Props={data:ClinicalData,apply?:Apply,editable?:boolean};

export function Clinical({data:{sample,outcomes,summary},apply,editable}:Props){
  const command=editable && apply;
  if(!sample)return <section aria-label="Clinical sampling">
    <h3>Sample final paid services</h3>
    <p>Freeze the draw before reviewing clinical evidence. Draw separately in each month and track potential
      duplicates and high-unit lines separately. Leave shortfalls open.</p>
    {command&&<Draw apply={command}/>}
  </section>;
  const reviewed=new Set(outcomes.map(item=>item.line_id));
  const pending=sample.selected.filter(row=>!reviewed.has(row.line_id)).sort((a,b)=>a.line_id.localeCompare(b.line_id));
  return <section aria-label="Clinical sampling">
    <h3>Clinical evidence for sampled services</h3>
    <div className="dd-stats">
      <div>Final paid population<strong>{sample.eligible} lines</strong>Claims {sample.claims_version} · Growth {sample.growth_version}</div>
      <div>Frozen {sample.plan.sampled_on}<strong>{sample.selected.length} selected</strong>Seed {sample.plan.seed}</div>
      <div>Review progress<strong>{outcomes.length} examined</strong>{pending.length} pending</div>
    </div>
    <details><summary>Sampling rules and monthly shortfalls</summary>
      <p>Draw up to {sample.plan.per_month} random lines per month without replacement. Also target possible duplicates
        and lines with at least {sample.plan.high_units} billed units. Retain overlaps without substituting another line.</p>
      <div className="dd-scroll"><table aria-label="Frozen monthly sampling strata">
        <thead><tr><th>Month</th><th>Eligible</th><th>Requested</th><th>Random</th>
          <th>Shortfall</th><th>Targeted</th><th>Both</th></tr></thead>
        <tbody>{sample.strata.map(s=><tr key={s.month}>
          <th scope="row">{s.month}{!s.complete&&' · incomplete'}</th><td>{s.eligible}</td><td>{s.requested}</td>
          <td>{s.drawn}</td><td>{s.shortfall}</td><td>{s.targeted}</td><td>{s.overlap}</td>
        </tr>)}</tbody>
      </table></div>
    </details>
    {command&&pending.length>0&&<form className="dd-fields" onSubmit={event=>{
      event.preventDefault();
      command('assess',{line_id:new FormData(event.currentTarget).get('line_id')});
    }}>
      <label>Sampled line<select name="line_id" required>
        {pending.map(item=><option value={item.line_id} key={item.line_id}>{item.line_id} · {item.month}</option>)}
      </select></label>
      <button>Review sampled line</button>
    </form>}
    {summary&&<Summary summary={summary}/>}
    {outcomes.map(item=><Outcome item={item} key={item.line_id}/>)}
    <p>Missing documentation leaves care unverified. Service minutes require dated evidence and the effective payer rule.</p>
  </section>;
}
