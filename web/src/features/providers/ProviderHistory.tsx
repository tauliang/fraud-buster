import { StatusContext } from '../references/StatusContext';
import { api, type Lead } from '../../api/client';
import { useResource } from '../../api/useResource';
export function ProviderHistory({lead,snapshotId}:{lead:Lead,snapshotId:string}){
 const resource=useResource(JSON.stringify([snapshotId,lead.signal_id]),signal=>api.history(lead.subject.npi,{snapshot:snapshotId,role:lead.subject.role,dataset:lead.scope.dataset,start_month:lead.start_month,end_month:lead.end_month},signal));
 return <section aria-labelledby="history-heading"><h3 id="history-heading">Provider history · {lead.subject.npi} · {lead.subject.role}</h3>
 {resource.loading&&<p role="status">Loading provider history…</p>}
 {resource.error&&<div role="alert">{resource.error.message}<button onClick={resource.retry}>Retry history</button></div>}
 {resource.data&&<><table><caption>Released lines by calendar month; gaps remain unavailable</caption><thead><tr><th>Month</th><th>Released lines</th><th>Availability</th><th>Amount class</th></tr></thead><tbody>{resource.data.items.map(item=><tr key={item.month}><th>{item.month}</th><td>{item.released_lines===null?'Unavailable — missing or suppressed':item.released_lines.toLocaleString('en-US')}</td><td>{item.status}</td><td>Unqualified source diagnostic</td></tr>)}</tbody></table><details><summary>Provider scope and coverage</summary><pre>{JSON.stringify({scope:resource.data.scope,coverage:resource.data.coverage},null,2)}</pre></details></>}
 <StatusContext key={snapshotId+lead.subject.npi} snapshotId={snapshotId} npi={lead.subject.npi}/></section>;
}
