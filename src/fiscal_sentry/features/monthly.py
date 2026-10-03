"""Build count-only monthly features from a reverified complete cohort."""
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
from urllib.parse import unquote, urlparse

import pyarrow as pa
import pyarrow.parquet as pq

from fiscal_sentry.contracts.errors import CapabilityBlocked, IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.contracts.manifests import validate_manifest
from fiscal_sentry.features.contracts import CountInput, RunContext
from fiscal_sentry.curation.common import npi
from fiscal_sentry.quality.contracts import QualityPolicy
from fiscal_sentry.quality.ledger import build_ledger
from fiscal_sentry.quality.eligibility import DecisionPolicy, evaluate_capability
from fiscal_sentry.quality.validation import validate_ledger
from fiscal_sentry.storage.artifacts import commit_artifact, verify_artifact


def artifact_path(manifest):
    from fiscal_sentry.storage.mounts import artifact_path as resolved_path
    return resolved_path(manifest)


def validate_count_inputs(input_manifest,context):
    model=CountInput.model_validate(input_manifest)
    run=RunContext.model_validate(context)
    data=model.model_dump()
    ledger=validate_ledger(data['ledger'])
    if sorted(ledger['scope']['revision_ids'])!=run.revision_ids:
        raise ValueError('Facts escape the pinned revision scope')
    identities=sorted([data['facts']['sha256'],ledger['ledger_id'],data['capability']['decision_id']])
    if identities!=run.input_ids or sorted([ledger['policy_hash'],data['capability']['policy_hash']])!=run.policy_hashes:
        raise ValueError('Assessment or facts differ from pinned run inputs')
    if ledger['capability']!='count_history' or ledger['scope']['dataset']!='hcpcs' or ledger['scope']['provider_role']!='billing':
        raise ValueError('Monthly counts require HCPCS billing scope')
    policy=DecisionPolicy.model_validate_json(canonical_json(data['capability']['policy_basis'])).model_dump()
    decision=evaluate_capability('count_history',{'ledger':ledger},policy)
    if decision!=data['capability']:
        raise ValueError('Capability record does not match its recomputed decision')
    if not data['foundation_checks'] or any(v!='passed' for v in data['foundation_checks'].values()):
        raise CapabilityBlocked('Foundation checks did not pass')
    if decision['status']!='available':
        raise CapabilityBlocked('Count history is unavailable')
    if not verify_artifact(data['facts']):
        raise IntegrityFailure('Typed facts are inaccessible or corrupt')
    path=artifact_path(data['facts'])
    metadata=pq.read_metadata(path)
    max_rows=QualityPolicy.model_validate(data['quality_policy']).max_rows
    if metadata.num_rows!=ledger['input_rows'] or metadata.num_rows>max_rows:
        raise ValueError('Facts do not match the complete bounded cohort')
    rows=pq.read_table(path).to_pylist()
    if build_ledger(rows,'count_history',data['quality_policy'])!=ledger:
        raise ValueError('Facts differ from the pinned quality population')
    return data,run,rows


def _publish(path,root,rows,schema,bounds):
    artifact=commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest())
    return artifact | {'rows':rows,'schema_version':schema,'partition_bounds':bounds}


def build_count_features(input_manifest: dict[str,object],context: dict[str,object]) -> dict[str,object]:
    started_at=datetime.now(timezone.utc)
    data,run,rows=validate_count_inputs(input_manifest,context)
    selected={v['source_row_id'] for v in data['ledger']['row_sets']['selected']['locators']}
    qualified=[r for r in rows if r['source_row_id'] in selected]
    for row in qualified:
        for role in ('billing_npi','servicing_npi'):
            if row.get(role)!=npi(row.get(role+'_raw',row.get(role)))[0]:
                raise ValueError('Normalized identity does not match the qualified source identity')
    root=Path(run.artifact_root)
    basis=canonical_id('aggregation',{'expression':'sum(released_lines)','group_by':
        ['billing_npi','program','hcpcs','service_month'],'feature_contract':'hcpcs-monthly-v1'})
    version=canonical_id('monthly_asset',{'fingerprint':run.fingerprint,'aggregation':basis})
    with tempfile.TemporaryDirectory(prefix='.counts-',dir=run.build_root) as temporary:
        folder=Path(temporary)
        staged=folder/'qualified.parquet'
        pq.write_table(pa.Table.from_pylist(qualified),staged)
        from fiscal_sentry.pipelines.dbt_runner import run_dbt
        table=run_dbt(folder,staged,run.resource_limits)
        features=table.to_pylist()
        groups=defaultdict(list)
        for row in qualified:
            groups[(row['billing_npi'],row['program'],row['hcpcs'],row['service_month'])].append(row)
        lineage=[]
        for feature in features:
            key=(feature['billing_npi'],feature['program'],feature['hcpcs'],feature['month'])
            contributors=groups[key]
            if feature['lines']!=sum(r['released_lines'] for r in contributors) or feature['cell_count']!=len(contributors):
                raise IntegrityFailure('Monthly aggregate failed source-cell reconciliation')
            feature_key={'snapshot':run.snapshot_id,'provider_role':'billing','npi':key[0],
                'program':key[1],'code_system':'HCPCS','code':key[2],'month':key[3],
                'cohort':data['ledger']['scope']['cohort'],'feature_contract':'hcpcs-monthly-v1'}
            lineage.append({'feature_id':canonical_id('feature',feature_key),'key':feature_key,
                'aggregation_hash':basis,'locators':sorted(
                [{k:r[k] for k in ('source_row_id','source_revision_id','row_group','row_in_group','physical_ordinal')}
                 for r in contributors],key=lambda v:(v['source_revision_id'],v['row_group'],v['row_in_group']))})
        if sum(f['cell_count'] for f in features)!=len(qualified):
            raise IntegrityFailure('Monthly features lost contributing source cells')
        bounds={'start':str(min(f['month'] for f in features)),'end':str(max(f['month'] for f in features))}
        pq.write_table(table,folder/'monthly.parquet')
        payload={'contract_version':1,'snapshot_id':run.snapshot_id,'scope':data['ledger']['scope'],
            'aggregation_hash':basis,'features':lineage,'source_row_sets':data['ledger']['row_sets'],
            'primary_exclusions':data['ledger']['primary_exclusions']}
        (folder/'lineage.json').write_bytes(canonical_json(payload))
        from fiscal_sentry.runtime.build_context import assert_attempt_owner
        assert_attempt_owner(run.model_dump())
        outputs=[_publish(folder/'monthly.parquet',root,len(features),'hcpcs-monthly-v1',bounds),
            _publish(folder/'lineage.json',root,len(qualified),'feature-lineage-v1',bounds)]
    return validate_manifest({'contract_version':1,'asset_name':'hcpcs_monthly','asset_version':version,
        'run_id':run.run_id,'inputs':[{'revision_id':v,'sha256':data['facts']['sha256']} for v in run.revision_ids],
        'outputs':outputs,'checks':[{'name':'qualification','outcome':'passed'},{'name':'conservation','outcome':'passed'},
            {'name':'dbt_contracts','outcome':'passed'}],'state':'complete','snapshot_id':run.snapshot_id,
        'scope':data['ledger']['scope'],'aggregation_basis':'sum_qualified_released_lines',
        'policy_hashes':run.policy_hashes,'config_hashes':run.config_hashes,
        'transform_commit':run.transform_commit,'dependency_lock_hash':run.dependency_lock_hash,
        'runtime_version':run.runtime_version,'resource_limits':run.resource_limits.model_dump(),
        'started_at':started_at,'completed_at':datetime.now(timezone.utc)})
