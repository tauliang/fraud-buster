import {z} from 'zod';

const schema = z.object({
  as_of:z.string(), metrics:z.object({prepared:z.number(),applicable:z.number(),
    failed:z.number(),unavailable:z.number()}),
  gaps:z.array(z.object({kind:z.string(),reason:z.string()})),
  facts:z.array(z.object({id:z.string(),kind:z.string(),edition:z.string(),available_at:z.string(),
    retrieved_at:z.string(),data:z.record(z.string(),z.unknown())}))
});

function Exhibit({value}:{value:unknown}) {
  if (Array.isArray(value)) return <ol>{value.map((item,i)=><li key={i}><Exhibit value={item}/></li>)}</ol>;
  if (value && typeof value==='object') return <dl>{Object.entries(value).map(([k,item])=>
    <div key={k}><dt>{k.replaceAll('_',' ')}</dt><dd><Exhibit value={item}/></dd></div>)}</dl>;
  return <span>{String(value ?? 'Unavailable')}</span>;
}

export function EvidencePanel({packet}:{packet:unknown}) {
  const parsed = schema.safeParse(packet);
  if (!parsed.success) return <p>Evidence unavailable. Refresh the case.</p>;
  const {facts,metrics,gaps,as_of} = parsed.data;
  return <section aria-label="Preliminary investigation">
    <h3>Evidence through {as_of}</h3>
    <p>{metrics.prepared} of {metrics.applicable} eligible exhibits prepared · {metrics.unavailable} unavailable · {metrics.failed} failed · target 90%</p>
    <ul>{gaps.map(g=><li key={g.kind}>{g.kind.replaceAll('_',' ')} — {g.reason.replaceAll('_',' ')}</li>)}</ul>
    {facts.map(f=><details id={f.id} key={f.id}>
      <summary>{f.kind.replaceAll('_',' ')} · available {f.available_at}</summary>
      <p>Edition <code>{f.edition}</code> · Retrieved {f.retrieved_at}</p>
      <p>Missing or withheld observations are unavailable. Released lines and billing units are separate measures.</p>
      <Exhibit value={f.data}/>
    </details>)}
  </section>;
}
