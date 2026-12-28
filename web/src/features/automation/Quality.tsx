import {z} from 'zod';

const schema = z.object({
  policy_version:z.string(), status:z.string(), blocked:z.boolean(), omitted:z.number(),
  resolved:z.array(z.string()), checks:z.array(z.object({
    id:z.string(), severity:z.string(), owner:z.string(), action:z.string(),
    evidence_refs:z.array(z.string()),
  })),
});

export function Exhibit({id}:{id:string}){
  return <a href={'#'+id} onClick={event=>{
    event.preventDefault();
    const exhibit=document.getElementById(id);
    if (exhibit instanceof HTMLDetailsElement) {
      exhibit.open=true;
      exhibit.querySelector('summary')?.focus();
    }
  }}> Exhibit {id.slice(0,10)}</a>;
}

export function Quality({data}:{data:unknown}){
  const result = schema.safeParse(data);
  if (!result.success) return <p role="alert">Case checks unavailable. Refresh before continuing.</p>;
  const {checks, status, policy_version, omitted, resolved} = result.data;
  return <section aria-label="Case checks">
    <h3>Case checks · {status}</h3>
    <p>{policy_version} · {resolved.length} resolved since the previous check. A clear result does not approve a decision.</p>
    {checks.length===0 ? <p>No outstanding checks.</p> :
      <ol>{checks.map(item=><li key={item.id}>
        <strong>{item.severity} · {item.owner}</strong> {item.action}
        {item.evidence_refs.map(id=><Exhibit key={id} id={id}/>)}
      </li>)}</ol>}
    {omitted>0 && <p>{omitted} additional findings. Resolve these checks and refresh.</p>}
  </section>;
}
