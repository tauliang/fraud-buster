"""Verify closed bundle payloads and reproduce from frozen original inputs."""
import json

import pyarrow.parquet as pq

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.evidence.contracts import BundleManifest
from fraud_buster.features.monthly import artifact_path
from fraud_buster.storage.artifacts import verify_artifact

_REQUIRED={'inputs/source-manifests.json','inputs/contracts-and-policies.json','lineage/contributing-rows.parquet',
    'exhibits/time-series.json','exhibits/source-preview.parquet','calculations/trigger.json',
    'quality/population-ledger.json','reproduction/run-context.json'}


def verify_bundle(manifest: dict[str,object]) -> bool:
    try:
        model=BundleManifest.model_validate(manifest); data=model.model_dump()
        payload=model.model_dump(exclude={'bundle_id','manifest_artifact'})
        if data['bundle_id']!=canonical_id('evidence_bundle',payload) or not verify_artifact(data['manifest_artifact']):
            return False
        if artifact_path(data['manifest_artifact']).read_bytes()!=canonical_json(payload):
            return False
        person=data['candidate']
        if person['signal_id']!=data['signal_id'] or person['feature_snapshot_id']!=data['feature_snapshot_id'] or person['scope']!=data['scope']:
            return False
        files={f['path']:f for f in data['files']}
        if len(files)!=len(data['files']) or set(files)!=_REQUIRED:
            return False
        for artifact in [f['artifact'] for f in files.values()]+data['retention_dependencies']:
            if not verify_artifact(artifact): return False
        full=files['lineage/contributing-rows.parquet']; preview=files['exhibits/source-preview.parquet']
        if full['truncated'] or full['rows']!=person['evidence_rows']['rows'] or preview['rows']!=min(full['rows'],data['preview_limit']) or preview['truncated']!=(full['rows']>data['preview_limit']):
            return False
        for item in (full,preview):
            if pq.read_metadata(artifact_path(item['artifact'])).num_rows!=item['rows']: return False
        return True
    except (ValueError,TypeError,KeyError,OSError):
        return False


def recompute(manifest: dict[str,object]) -> dict[str,object]:
    if not verify_bundle(manifest):
        raise IntegrityFailure('Evidence bundle is unavailable or failed integrity verification')
    from fraud_buster.evidence.bundles import policies, reproduce, same_value
    files={f['path']:f for f in manifest['files']}
    def load(path): return json.loads(artifact_path(files[path]['artifact']).read_bytes())
    context=load('reproduction/run-context.json')
    try:
        person,data,window,originals,calculation=reproduce(manifest['candidate'],context)
        for path,expected in [('inputs/source-manifests.json',data['sources']),
            ('inputs/contracts-and-policies.json',policies(data)),('exhibits/time-series.json',calculation),
            ('calculations/trigger.json',person['trigger']),('quality/population-ledger.json',data['count_input']['ledger'])]:
            if load(path)!=json.loads(canonical_json(expected)):
                raise IntegrityFailure('Frozen exhibit differs from independently reproduced inputs')
        for path,expected in [('lineage/contributing-rows.parquet',window),
            ('exhibits/source-preview.parquet',originals[:data['preview_limit']])]:
            rows=pq.read_table(artifact_path(files[path]['artifact'])).to_pylist()
            if len(rows)!=len(expected) or any(set(row)!=set(want) or any(not same_value(row[k],want[k]) for k in want) for row,want in zip(rows,expected)):
                raise IntegrityFailure('Frozen source exhibit differs from complete physical rows')
        required=[s['artifact'] for s in data['sources']]+[data['count_input']['facts']]
        required.extend(s['projection_origin'] for s in data['sources'] if s.get('projection_origin'))
        required.extend({k:o[k] for k in ('contract_version','root','uri','sha256','bytes','state')} for o in data['feature_manifest']['outputs'])
        if any(a not in manifest['retention_dependencies'] for a in required):
            raise IntegrityFailure('Bundle omits required input retention dependencies')
        return {'signal_id':person['signal_id'],'trigger':person['trigger'],'priority_factors':person['priority_factors'],'rows':len(window)}
    except (ValueError,TypeError,KeyError,OSError) as exc:
        raise IntegrityFailure('Frozen evidence cannot be independently reproduced') from exc
