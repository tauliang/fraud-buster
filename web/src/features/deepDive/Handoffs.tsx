import {useState} from 'react';
import {z} from 'zod';

const count=z.int().nonnegative();
const totals=z.object({lines:count.nullable(),usable:count.nullable()});
const counts=z.object({
  lines:count,usable:count,missing:count,invalid:count,unmatched:count,withheld:count,
});
const stage=counts.extend({processed_on:z.string().nullable()}).nullable();
const steps=['submission','conversion','publication','replay'] as const;
const labels={submission:'Submission',conversion:'Conversion',publication:'Publication',replay:'Replay'};
const route=z.object({program:z.string(),payer:z.string()});
const contributor=route.extend({
  system:z.string(),submission:stage,conversion:stage,publication:stage,replay:stage,
});
const month=z.object({
  month:z.string(),released_lines:count,line_difference:z.int().nullable(),
  publication:counts.nullable(),contributors:z.array(contributor).min(1),
});

// Exclude all source handles. The protected record is the place to inspect citations.
export const handoffTrace=z.object({
  classification:z.enum(['synthetic','historical']),months:z.array(month).length(9),mapping_version:z.string(),replay_version:z.string().nullable(),
  before:totals,after:totals.nullable(),line_change:z.int().nullable(),restored_ids:z.int().nullable(),
  residual_lines:count.nullable(),monthly_increase:z.number().nullable(),
  first_loss:route.extend({
    month:z.string(),stage:z.enum(['submission','conversion','publication']),
    from_stage:z.enum(['submission','conversion']).nullable(),lost:count,
  }).nullable(),
  comparison:z.object({
    eligible:count,matching:count,incomplete:count,excluded:count,limitation:z.string().nullable(),
  }),
});
export type HandoffTrace=z.infer<typeof handoffTrace>;

const number=(n:number|null)=>n===null?'Unknown':n.toLocaleString('en-US');
const coverage=(n:z.infer<typeof totals>)=>number(n.usable)+' / '+number(n.lines);

function Contribution({data, replay}:{data:z.infer<typeof contributor>,replay:boolean}){
  return <div className="dd-scroll">
    <table>
      <caption>{data.program} · Payer {data.payer} · {data.system}</caption>
      <thead><tr>
        <th>Handoff</th><th>Processed</th><th>Lines</th><th>Usable IDs</th>
        <th>Missing</th><th>Invalid</th><th>Unmatched</th><th>Withheld</th>
      </tr></thead>
      <tbody>{steps.filter(key=>key!=='replay'||replay).map(key=>{
        const row=data[key];
        return <tr key={key}>
          <th scope="row">{labels[key]}</th>
          {row?<><td>{row.processed_on??'Unknown'}</td><td>{number(row.lines)}</td>
            <td>{number(row.usable)}</td><td>{number(row.missing)}</td><td>{number(row.invalid)}</td>
            <td>{number(row.unmatched)}</td><td>{number(row.withheld)}</td></>:
            <td colSpan={7}>Missing stage · counts unknown</td>}
        </tr>;
      })}</tbody>
    </table>
  </div>;
}

export function Handoffs({trace}:{trace:HandoffTrace}){
  const {first_loss:loss,comparison,months,restored_ids:restored,after}=trace;
  const [selected,select]=useState(loss?.month??'2022-12');
  const chosen=months.find(m=>m.month===selected)??months[6];
  return <section aria-label="Reporting handoffs">
    <h3>Where servicing IDs disappeared</h3>
    {trace.classification==='synthetic'&&<strong>Synthetic reporting records</strong>}
    {loss?<p>First documented gap in {loss.month} · {loss.program} · Payer {loss.payer}.{' '}
      {loss.from_stage?
        number(loss.lost)+' usable IDs disappeared between '+loss.from_stage+' and '+loss.stage+'.':
        number(loss.lost)+' lines already lacked usable IDs at submission.'}
    </p>:<p>The earliest loss is unknown. Check for missing stages or unmatched line populations.</p>}
    <div className="dd-stats">
      <div>Original mapping · {trace.mapping_version}
        <strong>{coverage(trace.before)}</strong>Usable IDs / Dec–Feb lines
      </div>
      <div>{after?'Replay · '+trace.replay_version:'No replay available'}
        {after&&<><strong>{coverage(after)}</strong>
          <span>{restored===null?'Replay incomplete':restored<0?
            number(-restored)+' fewer usable IDs':number(restored)+' IDs restored'}</span></>}
      </div>
      <div>December through February
        <strong>{number(trace.residual_lines)} lines remain</strong>
        {after&&<>Change in lines · {number(trace.line_change)}</>}
      </div>
    </div>
    <p>Change in monthly mean from the six-month median · {number(trace.monthly_increase)} lines.
      A mapping correction alone cannot resolve the billing question.</p>
    <label>Service month for handoffs{' '}
      <select value={chosen.month} onChange={event=>select(event.target.value)}>
        {months.map(m=><option key={m.month}>{m.month}</option>)}
      </select>
    </label>
    {chosen.contributors.map(c=><Contribution key={JSON.stringify([c.program,c.payer])}
      data={c} replay={!!after}/>)}
    <p>All contributors · Published {number(chosen.publication?.lines??null)} · HHS {number(chosen.released_lines)}
      {' '}· Difference {number(chosen.line_difference)} lines. Unmatched and withheld lines are separate.</p>
    <h4>Other billers using the same system and payer</h4>
    <p>{comparison.limitation??(number(comparison.matching)+' of '+number(comparison.eligible)+
        ' eligible billers also went from full ID coverage to none across these nine months.')}
      {' '}{number(comparison.incomplete)} incomplete histories · {number(comparison.excluded)} excluded.</p>
  </section>;
}
