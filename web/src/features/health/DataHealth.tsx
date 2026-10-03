import { MonetaryEvidence, type MonetaryResult } from '../monetary/MonetaryEvidence';
import { api, type Health } from '../../api/client';
import { useResource } from '../../api/useResource';
export function DataHealth({health,monetary}:{health:Health;monetary?:MonetaryResult}){
 const sources=useResource('datasets',signal=>api.datasets(signal));
 const scope=health.ledger.scope;const revisions=sources.data?.items.filter(r=>scope.revision_ids.includes(r.revision_id));
 return <section aria-labelledby="health-heading"><h2 id="health-heading">Data health</h2>
 <p>{scope.program} · {scope.provider_role} · {scope.cohort} · {scope.dataset}</p>
 <p>Count history: {health.capability.status}</p>{health.capability.reasons.map(reason=><p key={reason}>{reason}</p>)}
 <table><caption>Source checks</caption><thead><tr><th>Check</th><th>Status</th></tr></thead><tbody>{Object.entries(health.checks).map(([name,status])=><tr key={name}><th>{name}</th><td>{typeof status==='string'?status:'Not evaluated'}</td></tr>)}</tbody></table>
 {!Object.keys(health.checks).length&&<p>Source checks: Not evaluated</p>}
 {sources.loading&&<p role="status">Loading source revisions…</p>}
 {sources.error&&<div role="alert">{sources.error.message}<button onClick={sources.retry}>Retry sources</button></div>}
 {revisions&&<table><caption>Registered source revisions</caption><thead><tr><th>Revision</th><th>Integrity</th><th>Release date</th><th>Schema version</th></tr></thead><tbody>{revisions.map(r=><tr key={r.revision_id}><td>{r.revision_id}</td><td>{r.integrity_state}</td><td>{String((r.provenance.source_dates as Record<string,unknown> | undefined)?.release || 'Not recorded')}</td><td>{String(r.provenance.schema_version || 'Not recorded')}</td></tr>)}</tbody></table>}
 <MonetaryEvidence result={monetary}/>
 <details><summary>Coverage and conservation ledger</summary><pre>{JSON.stringify({ledger:health.ledger,coverage:health.capability.coverage},null,2)}</pre></details></section>;
}
