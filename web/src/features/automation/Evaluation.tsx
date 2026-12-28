import {z} from 'zod';

const arm=z.object({
  selected:z.number(),supported:z.number(),known_false_positives:z.number(),
  concerns_per_hour:z.number().nullable(),
});
const schema=z.object({
  current:arm,candidate:arm,coverage:z.object({n:z.number(),total:z.number()}),
  recommendation:z.string(),reasons:z.array(z.string()),
  controls:z.object({missed:z.number().nullable(),total:z.number()}),
  effort:z.object({status:z.string(),pairs:z.number(),reduction:z.number().nullable(),
    correction_minutes:z.number().nullable(),exception_minutes:z.number().nullable()}),
});

export function Evaluation({data}:{data:unknown}){
  const parsed=schema.safeParse(data);
  if (!parsed.success) return <p>Insufficient evidence for a matched pilot. Target reduction in routine minutes is 70–85%.</p>;
  const {current,candidate,coverage,recommendation,reasons,controls,effort}=parsed.data;
  return <section aria-label="Shadow comparison">
    <h3>Independent follow-up · {coverage.n} of {coverage.total} resolved</h3>
    <table>
      <caption>Current rules and shadow candidate</caption>
      <thead><tr><th>Queue</th><th>Selected</th><th>Supported concerns</th><th>Explained</th><th>Concerns per hour</th></tr></thead>
      <tbody>{[current,candidate].map((arm,index)=><tr key={index}>
        <th scope="row">{index===0?'Current':'Shadow'}</th>
        <td>{arm.selected}</td><td>{arm.supported}</td><td>{arm.known_false_positives}</td>
        <td>{arm.concerns_per_hour?.toFixed(2)??'Unknown'}</td>
      </tr>)}</tbody>
    </table>
    <p>Missed concerns on unflagged controls · {controls.missed??'Unknown'} of {controls.total}</p>
    {effort.reduction===null ? <p>Insufficient evidence to measure routine minutes.</p> :
      <p>Routine minutes fell by {Math.round(effort.reduction*100)}% across {effort.pairs} matched observations,
        including {effort.exception_minutes} exception and {effort.correction_minutes} correction minutes.</p>}
    <p>{recommendation.replaceAll('_',' ')} · {reasons.map(r=>r.replaceAll('_',' ')).join(', ')}</p>
    <p>Live changes require governance approval and rollback evidence.</p>
  </section>;
}
