import {useState} from 'react';
import {z} from 'zod';

const members=z.array(z.string());
const affiliation=z.object({
  status:z.enum(['verified_for_month','disputed_or_unresolved','expired','partial_month','not_yet_effective']),
  relationship:z.enum(['common_control','common_ownership']),
  start:z.string(),end:z.string().nullable(),known_at:z.string(),
  publisher:z.string(),document_sha256:z.string()
});
export const networkSchema=z.object({
  program:z.string(),source_sha256:z.string(),total_lines:z.number(),usable_lines:z.number(),
  prior_month:z.string(),blocked:z.string().nullable(),independent_members:members,
  change:z.object({jaccard:z.number(),entered:members,left:members,retained:members}).nullable(),
  hub_test:z.object({
    hub:z.string(),share:z.number(),ties:z.number(),largest_before:z.number(),
    largest_after:z.number(),remaining_pairs:z.number()
  }).nullable(),
  affiliations_available:z.boolean(),
  connections:z.array(z.object({
    edge_index:z.number().int().nonnegative(),weight:z.number().nullable(),
    source_row_id:z.string().nullable(),source_lines:z.number().nullable(),
    source_count:z.number(),reconciled:z.boolean(),affiliations:z.array(affiliation)
  }))
});
type ObservedEdge={
  source_npi:string,target_npi:string,source_role:string,target_role:string,
  hcpcs:string,service_month:string,released_lines:number
};
type Props={
  context:z.infer<typeof networkSchema>,edges:ObservedEdge[],scope:{family:string,service_month:string}
};
const percent=(value:number)=>(100*value).toFixed(1)+'%';

export function NetworkEvidence({context:c,edges,scope}:Props){
  const [index,setIndex]=useState(0);
  const proof=c.connections[index],edge=proof&&edges[proof.edge_index];
  const {change,hub_test:hub}=c;
  return <section aria-label="Network evidence">
    <h3>Network checks</h3>
    <p>{c.program} · {scope.family} · {scope.service_month}. Usable servicing IDs cover {c.usable_lines} of {c.total_lines} released lines in the scoped source rows, including boundary activity.</p>
    {c.blocked&&<p role="status">Checks blocked for this scope — {c.blocked.replaceAll('_',' ')}. Missing IDs cannot establish a ring or common control.</p>}
    <p>{c.independent_members.length
      ?'Independently corroborated concern for these members only — '+c.independent_members.join(', ')
      :'Candidate for review. No member has independent corroboration.'} Connectivity alone cannot establish a fraud finding.</p>
    <h4>Membership since {c.prior_month}</h4>
    {change?<p>Member overlap (Jaccard) {percent(change.jaccard)}. Retained {change.retained.length}. Joined the group — {change.entered.join(', ')||'none'}. Left the group — {change.left.join(', ')||'none'}. Changes may reflect the selected neighborhood or reporting coverage.</p>
      :<p>Insufficient data for a unique comparison with the preceding month. A gap does not establish a change.</p>}
    <h4>Remove the highest-volume member</h4>
    {hub?<p>Member {hub.hub} touches {percent(hub.share)} of lines between distinct group members. The largest component changes from {hub.largest_before} to {hub.largest_after} members. {hub.remaining_pairs} connected pairs remain.
      {hub.ties>1&&' Volume tied across '+hub.ties+' members. Lowest NPI tested.'}
      {!hub.remaining_pairs&&' A shared service could explain this pattern. Check service agreements.'}</p>
      :<p>Insufficient data for the hub test. It requires at least three members and a reconciled connection between distinct members.</p>}
    <h4>Inspect observed connections</h4>
    {edge?<div>
      <label>Connection number <input type="number" min={1} max={c.connections.length} value={index+1}
        onChange={event=>{const n=event.target.valueAsNumber;if(Number.isInteger(n)&&n>0&&n<=c.connections.length)setIndex(n-1);}}/></label>
      <span> of {c.connections.length} in the full graph</span>
      <p>{edge.source_role} {edge.source_npi} → {edge.target_role} {edge.target_npi} · {edge.hcpcs} · {edge.service_month} · {edge.released_lines} released lines</p>
      <p>{proof.weight===null?(edge.source_npi===edge.target_npi?'Self-billing is excluded from pair weights.':'Pair weight unavailable.'):'Normalized undirected pair weight '+proof.weight.toPrecision(5)+'. This combines observed lines across codes and directions.'}</p>
      <p>{proof.reconciled?'Source totals agree.':'Conflicting or missing source evidence. Reconcile before interpretation.'} Matched cells {proof.source_count}. Source lines {proof.source_lines??'unknown'}. Row ID {proof.source_row_id??'unavailable'}.</p>
      <p>Publisher file SHA-256 {c.source_sha256}</p>
      <h4>Documented affiliations</h4>
      {proof.affiliations.length?<ul>{proof.affiliations.map((fact,i)=><li key={i}>
        <strong>{fact.status.replaceAll('_',' ')}</strong> · {fact.relationship.replaceAll('_',' ')} · {fact.start} to {fact.end??'open end'} (end exclusive). Known {fact.known_at}. {fact.publisher} · Document SHA-256 {fact.document_sha256}
      </li>)}</ul>:<p>{c.affiliations_available?'No direct documented relationship in the pinned records.':'Verified affiliation records unavailable for this release.'}</p>}
      <p>Only verified full-month records support an affiliation. Shared codes, addresses and simultaneous increases are insufficient.</p>
    </div>:<p>No inspectable connection in this scope.</p>}
  </section>;
}
