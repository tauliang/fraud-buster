import {z} from 'zod';
const schema = z.object({metrics:z.object({applicable:z.number(),executed:z.number(),skipped:z.number(),
  overrides:z.number()}),checks:z.array(z.object({id:z.string(),question:z.string(),code:z.string(),
  kind:z.string(),status:z.string(),reason:z.string(),month:z.string().nullable(),payer:z.string().nullable(),
  required:z.array(z.string()),evidence_refs:z.array(z.string()),contrary_refs:z.array(z.string())}))});

export function HypothesisPanel({hypotheses}:{hypotheses:unknown}) {
  const parsed=schema.safeParse(hypotheses);
  if (!parsed.success) return <p>Hypothesis checks unavailable.</p>;
  const {checks,metrics}=parsed.data;
  return <section aria-label="Competing explanations">
    <p>{metrics.executed} of {metrics.applicable} checks executed · {metrics.skipped} skipped · {metrics.overrides} overrides · target 80%</p>
    <p>A repaired identifier cannot explain a change in service volume. A possible repeat needs payer and encounter evidence.</p>
    {['identifiers','volume'].map(question=><details key={question}>
      <summary>{question==='identifiers'?'Servicing identifiers':'Service volume'}</summary>
      <ul>{checks.filter(c=>c.question===question).map(c=><li key={c.id}>
        <strong>{[c.code,c.month,c.payer,c.kind.replaceAll('_',' ')].filter(Boolean).join(' · ')}</strong>
        <p>{c.status.replaceAll('_',' ')} — {c.reason}</p>
        <p>Required evidence includes {c.required.join(', ')}.</p>
        {c.evidence_refs.map((ref,i)=><a key={ref} href={'#'+ref}> Exhibit {i+1} </a>)}
        {c.contrary_refs.map((ref,i)=><a key={ref} href={'#'+ref}> Contrary evidence {i+1} </a>)}
      </li>)}</ul>
    </details>)}
  </section>;
}
