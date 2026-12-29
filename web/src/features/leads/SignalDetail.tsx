import { EvidenceRows } from './EvidenceRows';
import { api, type Lead } from '../../api/client';
import { useResource } from '../../api/useResource';
import { ProviderHistory } from '../providers/ProviderHistory';
export function SignalDetail({signalId,onCreateCase}:{signalId:string,onCreateCase?:(signal:Lead)=>void}){
 const resource=useResource(signalId,signal=>api.detail(signalId,signal));
 if(resource.loading)return <p role="status">Loading signal evidence…</p>;
 if(resource.error)return <div role="alert">{resource.error.message}<button onClick={resource.retry}>Retry evidence</button></div>;
 const lead=resource.data!;const t=lead.trigger;const preview=lead.evidence.files.find(file=>file.path==='exhibits/source-preview.parquet');const lineage=lead.evidence.files.find(file=>file.path==='lineage/contributing-rows.parquet');
 return <section aria-label="Signal evidence"><h2>Growth evidence · {lead.subject.npi} · {lead.subject.code}</h2><p>Evidence snapshot: {lead.snapshot_id}</p><p>Source revisions: {lead.source_revision_ids.join(', ')}</p><p>Rule configuration: {lead.config_hash}</p>
 <p>Baseline median: {t.baseline_median?`${t.baseline_median.numerator}/${t.baseline_median.denominator} (${t.baseline_median.display})`:'Unavailable'}</p>
 <p>Each scoring ratio must be strictly greater than {t.ratio_multiplier}; each month needs at least {t.minimum_lines} released lines.</p>
 <table><caption>Nine-month growth comparison, exact released counts</caption><thead><tr><th>Position</th><th>Period</th><th>Released lines</th><th>Exact ratio</th></tr></thead><tbody>{[...t.baseline_counts,...t.scoring_counts].map((value,index)=><tr key={index}><th>{index+1}</th><td>{index<6?'Baseline':'Scoring'}</td><td>{value===null?'Unavailable':value}</td><td>{index>=6&&t.scoring_ratios[index-6]?`${t.scoring_ratios[index-6].numerator}/${t.scoring_ratios[index-6].denominator} (${t.scoring_ratios[index-6].display})`:'Not applicable'}</td></tr>)}</tbody></table>
 <p>Preview: {preview?.rows??'Unavailable'} of {lineage?.rows??'Unavailable'} rows; {preview?.truncated?'truncated':'complete'}. Preview limit: {lead.evidence.preview_limit}.</p>
 <p>Amounts: Unqualified source diagnostic</p><p>Priority factors: {JSON.stringify(lead.priority_factors)}</p>
 {lead.benign_explanations.map(text=><p key={text}>{text}</p>)}{lead.additional_evidence_needed.map(text=><p key={text}>{text}</p>)}
 {onCreateCase&&<button onClick={()=>onCreateCase(lead)}>Create case with this signal</button>}
 <EvidenceRows key={lead.signal_id} signalId={lead.signal_id} snapshotId={lead.snapshot_id} npi={lead.subject.npi} role={lead.subject.role} dataset={lead.scope.dataset}/>
 <ProviderHistory lead={lead} snapshotId={lead.snapshot_id}/></section>;
}
