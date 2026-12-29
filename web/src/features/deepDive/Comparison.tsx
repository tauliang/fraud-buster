import {useState} from 'react';
import {z} from 'zod';
import type {Apply} from './Questions';
import {briefSchema,PairedBrief} from './PairedBrief';
import './comparison.css';

const count=z.int().nonnegative();
const field=count.nullable();
const month=z.object({
  month:z.string(), released_lines:field, identified_lines:field, missing_id_lines:field,
  invalid_lines:field, source_cells:count, follow_up:z.boolean(),
});
const series=z.object({
  code:z.string(), median:z.number().positive(), months:z.array(month).min(9),
  pattern:z.string(), recovery:z.string().nullable(),
});
const comparison=z.object({
  peers:z.object({both_complete:field,both_growth:field,suppressed:z.boolean()}),
  controls:z.object({complete:count,full_surge:count,surge_lines:count,surge_usable:count,
    incomplete_codes:count,incomplete_surge_missing:count}),
  published_codes:count,complete_codes:count,
});
const pair=z.object({episode:z.string(), series:z.tuple([series,series]),comparison});
const change=z.object({month:z.string(),lines:count,related_lines:field});
const provider=z.object({
  status:z.string(),cutoff:z.string(),requests:z.array(z.string()),limitations:z.array(z.string()),
  events:z.array(z.object({event:z.string(),kind:z.string(),source:z.string(),version:z.string(),
    effective_start:z.string(),end_exclusive:z.string().nullable(),available_on:z.string(),
    learned_on:z.string(),program:z.string(),role:z.string(),basis:z.string(),status:z.string()})),
  comparisons:z.array(z.object({event:z.string(),code:z.string(),before:change,after:change,
    interpretation:z.string(),alternatives:z.array(z.string())})),
});
export const relatedSchema=z.object({
  digest:z.string(),latest:z.string(),superseded:z.boolean(),linked:z.string().nullable(),
  provider,pairs:z.array(pair),brief:briefSchema.nullish(),
});
type Pair=z.infer<typeof pair>;
type Data=z.infer<typeof relatedSchema>;
type Month=z.infer<typeof month>;
const n=(v:number|null)=>v===null?'Unknown':v.toLocaleString('en-US');
const display=(value:string)=>value.replaceAll('_',' ');
const day=(v:string)=>new Date(v+'-01T00:00:00Z').toLocaleDateString('en-US',{timeZone:'UTC',month:'short',year:'numeric'});
const coverage=(r:Month)=>r.released_lines&&r.identified_lines!==null?
  (100*r.identified_lines/r.released_lines).toFixed(1)+'%':'Unknown';

function Providers({data}:{data:Data['provider']}){
  return <section aria-label="Dated provider evidence">
    <h4>Provider history · {display(data.status)}</h4>
    <p>Evidence available by {data.cutoff}. Missing servicing IDs cannot establish a network or shared ownership.</p>
    {data.events.map(e=><p key={e.event}><b>{e.event} · {display(e.kind)} · {display(e.status)}</b>
      {' '}{e.program} · {e.role} · {display(e.source)} {e.version} · {display(e.basis)}.
      Effective {e.effective_start} until {e.end_exclusive??'unknown'} (exclusive).
      Available {e.available_on} · Learned {e.learned_on}.</p>)}
    {data.comparisons.map(row=><p key={row.event}>{row.event} · {row.code} · {display(row.interpretation)}.
      {' '}{[row.before,row.after].map(x=>day(x.month)+' · '+n(x.lines)+' lines · related '+n(x.related_lines)).join(' → ')}.
      {' '}{row.alternatives.join(' · ')}</p>)}
    <ul>{data.requests.map(item=><li key={item}>{item}</li>)}</ul>
    {data.limitations.map(item=><p key={item}>{item}</p>)}
  </section>;
}

function Compare({data}:{data:Pair['comparison']}){
  const {controls:c,peers:p}=data;
  const [group,show]=useState('Both groups');
  return <section className="pair-peers" aria-label="Two comparison groups">
    <h4>How unusual is the overlap?</h4>
    <div role="group" aria-label="Choose comparison">
      {['Both groups','Other codes','Other billers'].map(label=>
        <button type="button" key={label} aria-pressed={group===label} onClick={()=>show(label)}>{label}</button>)}
    </div>
    <div className="pair-groups">
      <div hidden={group==='Other billers'}><b>Other codes at this biller</b>
        <strong>{n(c.full_surge)} of {n(c.complete)} with full ID coverage</strong>
        {n(c.surge_usable)} of {n(c.surge_lines)} lines carried usable IDs during the increase.
        <p>{n(data.complete_codes)} of {n(data.published_codes)} codes had a complete history, including the pair.
          The {n(c.incomplete_codes)} incomplete histories contain {n(c.incomplete_surge_missing)} observed lines missing IDs during the increase.</p></div>
      <div hidden={group==='Other codes'}><b>Billers with both codes</b>
        {p.suppressed?<p>Comparison withheld under the cohort disclosure rule.</p>:<>
          <strong>{n(p.both_growth)} of {n(p.both_complete)} grew on both</strong>
          Includes this biller. Each billing ID had positive published counts for both codes in all nine months.</>}
        <p>The pair was selected after examining this case. The comparison cannot estimate the probability of fraud.</p></div>
    </div>
  </section>;
}

function Timeline({item}:{item:Pair}){
  const [i,choose]=useState(6);
  const {series:both}=item;
  const [a,b]=both;
  const values=both.flatMap(s=>s.months.slice(6,9));
  const sum=(field:'missing_id_lines'|'released_lines')=>values.reduce((v,r)=>v+r[field]!,0);
  const peak=Math.max(...both.flatMap(s=>s.months.map(m=>m.released_lines??0)));
  return <>
    <div className="pair-totals">
      <div><b>{n(sum('missing_id_lines'))} of {n(sum('released_lines'))}</b> lines lack servicing IDs</div>
      <div>{day(a.months[6].month)} – {day(a.months[8].month)} · Both codes</div>
    </div>
    <div className="pair-groups">
      {both.map(s=><div key={s.code}><b>{s.code} · {display(s.pattern)}</b>
        <strong>{n(s.median)} lines per month</strong>Six-month median · First recovery {s.recovery?day(s.recovery):'unobserved'}</div>)}
    </div>
    <p>First change <b>{day(a.months[6].month)}</b> · Three-month test complete <b>{day(a.months[8].month)}</b>.</p>
    <p>Both codes exceeded four times their own median and reached 100 lines in each of three months.
      Later months show follow-up only. Published lines do not establish visits, payable units or losses.</p>
    <div className="dd-scroll"><table aria-label="Paired service months">
      <thead><tr><th>Service month</th><th>Period</th>{[a,b].map(s=>
        <th key={s.code} colSpan={2} scope="colgroup">{s.code} · lines / ID coverage</th>)}</tr></thead>
      <tbody>{a.months.map((row,j)=><tr key={row.month} className={i===j?'chosen':''}>
        <th scope="row"><button type="button" aria-pressed={i===j} onClick={()=>choose(j)}
          aria-label={'Inspect '+day(row.month)}>{day(row.month)}</button></th>
        <td>{row.follow_up?'Follow-up':j<6?'Baseline':'Increase'}</td>
        {both.map(s=>{
          const entry=s.months[j];
          return [<td key={s.code}><span aria-hidden="true" className="pair-bar"
            style={{width:96*(entry.released_lines??0)/peak+'px'}}/>{n(entry.released_lines)}</td>,
            <td key={s.code+'-rate'}>{coverage(entry)}</td>];
        })}
      </tr>)}</tbody>
    </table></div>
    <section aria-label="Monthly source check" className="pair-source" aria-live="polite">
      <h4>{day(a.months[i].month)} · Published source</h4>
      {both.map(s=>{
        const row=s.months[i];
        return <p key={s.code}><b>{s.code}</b> · {n(row.source_cells)} rows · {n(row.identified_lines)} usable
          {' '}· {n(row.missing_id_lines)} missing · {n(row.invalid_lines)} invalid</p>;
      })}
      <p>Each source row represents an aggregate. Use the protected row map to check the original coordinates.</p>
    </section>
    <Compare data={item.comparison}/>
  </>;
}

export function Comparison({data,apply,editable}:{data:Data,apply:Apply,editable:boolean}){
  const [choice,choose]=useState(data.linked);
  const item=data.pairs.find(p=>p.episode===choice)??data.pairs[0];
  if(!item)return <p>No additional code met the three-month rule.</p>;
  const linked=item.episode===data.linked;
  return <details className="related">
    <summary>Related codes · {data.pairs.length} matching {data.pairs.length===1?'code':'codes'}</summary>
    <section aria-label="Related billing changes">
      {data.pairs.length>1&&<label>Companion code <select value={item.episode} onChange={e=>choose(e.target.value)}>
        {data.pairs.map(p=><option value={p.episode} key={p.episode}>{p.series[1].code}</option>)}
      </select></label>}
      <div className="pair-top"><h3>{item.series.map(s=>s.code).join(' + ')} · Concurrent growth</h3>
        {data.superseded?<span>New edition available. {editable&&<button type="button" onClick={()=>apply('refresh_pair',{latest:data.latest})}>Review new comparison</button>}</span>:
          linked?<b>Linked to this case</b>:editable&&<button type="button" onClick={()=>apply('link_pair',
            {episode:item.episode,digest:data.digest})}>Link comparison</button>}
      </div>
      <Timeline key={item.episode} item={item}/>
      <Providers data={data.provider}/>
      {linked&&data.brief&&<PairedBrief data={data.brief}/>}
    </section>
  </details>;
}
