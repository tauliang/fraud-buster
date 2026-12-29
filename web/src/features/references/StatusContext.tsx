import {useState} from 'react';
import {z} from 'zod';
import {request,scopeSchema} from '../../api/client';
import {useResource} from '../../api/useResource';
const hash=z.string().regex(/^[0-9a-f]{64}$/);
const exhibit=z.object({kind:z.enum(['action','enrollment']),scope:scopeSchema,start:z.string().nullable(),end_exclusive:z.string().nullable(),temporal_relation:z.string(),semantic_status:z.string(),interpretation_status:z.string(),source_dates:z.object({observed:z.string(),release:z.string().nullable(),extract:z.string().nullable()}),locator:z.record(z.string(),z.unknown()),original:z.record(z.string(),z.unknown())});
const schema=z.object({items:z.array(z.object({exhibit_id:hash,snapshot_id:hash,subject:z.object({npi:z.string(),role:z.string()}),month:z.string(),scope:scopeSchema,activity:z.object({released_lines:z.number().int().min(0).max(Number.MAX_SAFE_INTEGER),allocation_status:z.literal('unallocated_across_reference_dates')}),reference_scopes:z.array(scopeSchema),evaluation:z.object({outcome:z.enum(['blocked','not_evaluable','completed_with_signals','completed_without_signals','failed']),temporal_status:z.string(),program_scope_status:z.string(),history_completeness:z.string(),knowledge_status:z.string(),candidate:z.object({signal_id:hash,categories:z.array(z.enum(['conflicting_status','contemporaneous_action','boundary_ambiguity']))}).nullable(),limitations:z.array(z.string())}),exhibits:z.array(exhibit),total_reference_rows:z.number().int().nonnegative(),truncated:z.boolean(),case_attachment_status:z.literal('supplemental_context_only')})),qualification_status:z.enum(['available','restricted','unavailable']),next_after:hash.nullable()});
export function StatusContext({snapshotId,npi}:{snapshotId:string,npi?:string}){
 const [after,setAfter]=useState('');
 const resource=useResource(JSON.stringify([snapshotId,npi,after]),signal=>request(`/v1/snapshots/${encodeURIComponent(snapshotId)}/status-context?`+new URLSearchParams({...npi?{subject:npi}:{},...after?{after}:{}}),schema,{signal},snapshotId));
 return <section aria-label={npi?'Provider reference timeline':'Status reconciliation queue'}><h3>{npi?'Provider reference timeline':'Status reconciliation queue'}</h3>
 <p>R002 supplemental context. Existing case evidence remains pinned to its original bundle. Reference overlap does not establish payable status.</p>
 {resource.loading&&<p role="status">Loading dated status context…</p>}
 {resource.error&&<div role="alert">{resource.error.message}<button onClick={resource.retry}>Retry status context</button></div>}
 {resource.data&&<><p>Reference qualification: {resource.data.qualification_status}</p>
 {!resource.data.items.length&&<p>Status reconciliation unavailable for this authorized page; this is not a clean payment result.</p>}
 {resource.data.items.map(item=><article key={item.exhibit_id}><h4>{item.subject.npi} · {item.subject.role} · {item.month}</h4><p>Activity: {item.scope.program} · {item.scope.cohort}</p><p>Immutable exhibit: {item.exhibit_id}</p><p>Released lines for the month: {item.activity.released_lines.toLocaleString('en-US')} (unallocated across reference dates).</p>
 <p>{item.evaluation.outcome} · {item.evaluation.temporal_status} · {item.evaluation.program_scope_status}</p><p>History: {item.evaluation.history_completeness} · {item.evaluation.knowledge_status}</p>
 {item.evaluation.candidate&&<p>Context categories: {item.evaluation.candidate.categories.join(', ')}</p>}
 <p>Reference preview: {item.exhibits.length} of {item.total_reference_rows} rows{item.truncated?'; truncated':''}</p>
 <ol>{item.exhibits.map((row,index)=><li key={index}><p>{row.scope.program} · {row.scope.provider_role}</p><p>{row.kind} · {row.semantic_status} · {row.interpretation_status} · {row.temporal_relation}</p>
 <p>{row.start??'Unavailable'} → {row.end_exclusive??'open or unavailable'}</p><p>Observed: {row.source_dates.observed}</p><p>Release: {row.source_dates.release??'Unavailable'} · Extract: {row.source_dates.extract??'Unavailable'}</p>
 <details><summary>Original record and physical locator</summary><pre>{JSON.stringify({original:row.original,locator:row.locator,scope:row.scope},null,2)}</pre></details></li>)}</ol>
 <ul>{item.evaluation.limitations.map(text=><li key={text}>{text}</li>)}</ul></article>)}
 {resource.data.next_after&&<button onClick={()=>setAfter(resource.data!.next_after!)}>Next context page</button>}{after&&<button onClick={()=>setAfter('')}>First context page</button>}</>}
 </section>;
}
