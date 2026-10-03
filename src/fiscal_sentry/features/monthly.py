"""Build count-only monthly features from a reverified complete cohort."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import unquote, urlparse

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from fiscal_sentry.contracts.errors import CapabilityBlocked, IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.contracts.manifests import validate_manifest
from fiscal_sentry.features.contracts import CountInput, RunContext
from fiscal_sentry.quality.ledger import build_ledger
from fiscal_sentry.quality.eligibility import evaluate_capability
from fiscal_sentry.quality.validation import validate_ledger
from fiscal_sentry.storage.artifacts import commit_artifact, verify_artifact


def artifact_path(manifest):
    return Path(unquote(urlparse(manifest['uri']).path))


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
    decision=evaluate_capability('count_history',{'ledger':ledger},data['capability']['policy_basis'])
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
    max_rows=data['quality_policy'].get('max_rows',100000)
    if metadata.num_rows!=ledger['input_rows'] or metadata.num_rows>max_rows:
        raise ValueError('Facts do not match the complete bounded cohort')
    rows=pq.read_table(path).to_pylist()
    if build_ledger(rows,'count_history',data['quality_policy'])!=ledger:
        raise ValueError('Facts differ from the pinned quality population')
    return data,run,rows


def _dbt_build(folder,qualified,limits):
    # A unique temporary database has one writer. Pipeline execution additionally
    # fences the whole attempt, including this subprocess, in iteration 06.
    project=Path(__file__).parents[3]
    if not (project/'dbt_project.yml').exists():
        project=Path(__file__).parent/'dbt'
    shutil.copyfile(project/'dbt_project.yml',folder/'dbt_project.yml')
    shutil.copytree(project/'models',folder/'models')
    profile={'fiscal_sentry':{'target':'build','outputs':{'build':{'type':'duckdb',
        'path':str(folder/'counts.duckdb'),'threads':limits.threads,'settings':{
        'memory_limit':f'{limits.memory_mb}MB','max_temp_directory_size':f'{limits.spill_mb}MB',
        'temp_directory':str(folder/'spill')}}}}}
    (folder/'profiles.yml').write_text(yaml.safe_dump(profile))
    executable=shutil.which('dbt')
    if executable is None:
        raise RuntimeError('Locked dbt executable is unavailable')
    variables={'qualified_path':"'"+str(qualified).replace("'","''")+"'"}
    execution=subprocess.run([executable,'build','--project-dir',str(folder),'--profiles-dir',str(folder),
        '--vars',json.dumps(variables),'--no-use-colors'],cwd=folder,capture_output=True,text=True,
        timeout=limits.timeout_seconds)
    (folder/'dbt-output.log').write_text(execution.stdout+execution.stderr)
    if execution.returncode!=0:
        raise IntegrityFailure('dbt count build or contract checks failed')
    results=json.loads((folder/'target/run_results.json').read_text())
    if not results['results'] or any(r['status'] not in ('success','pass') for r in results['results']):
        raise IntegrityFailure('dbt emitted incomplete or failed checks')
    with duckdb.connect(str(folder/'counts.duckdb'),read_only=True) as db:
        return db.execute('select * from hcpcs_monthly order by billing_npi, program, hcpcs, month').to_arrow_table()


def _publish(path,root,rows,schema,bounds):
    artifact=commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest())
    return artifact | {'rows':rows,'schema_version':schema,'partition_bounds':bounds}


def build_count_features(input_manifest: dict[str,object],context: dict[str,object]) -> dict[str,object]:
    data,run,rows=validate_count_inputs(input_manifest,context)
    selected={v['source_row_id'] for v in data['ledger']['row_sets']['selected']['locators']}
    qualified=[r for r in rows if r['source_row_id'] in selected]
    root=Path(run.artifact_root)
    basis=canonical_id('aggregation',{'expression':'sum(released_lines)','group_by':
        ['billing_npi','program','hcpcs','service_month'],'feature_contract':'hcpcs-monthly-v1'})
    version=canonical_id('monthly_asset',{'fingerprint':run.fingerprint,'aggregation':basis})
    with tempfile.TemporaryDirectory(prefix='.counts-',dir=run.build_root) as temporary:
        folder=Path(temporary)
        staged=folder/'qualified.parquet'
        pq.write_table(pa.Table.from_pylist(qualified),staged)
        table=_dbt_build(folder,staged,run.resource_limits)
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
        outputs=[_publish(folder/'monthly.parquet',root,len(features),'hcpcs-monthly-v1',bounds),
            _publish(folder/'lineage.json',root,len(qualified),'feature-lineage-v1',bounds)]
    return validate_manifest({'contract_version':1,'asset_name':'hcpcs_monthly','asset_version':version,
        'run_id':run.run_id,'inputs':[{'revision_id':v,'sha256':data['facts']['sha256']} for v in run.revision_ids],
        'outputs':outputs,'checks':[{'name':'qualification','outcome':'passed'},{'name':'conservation','outcome':'passed'},
            {'name':'dbt_contracts','outcome':'passed'}],'state':'complete','snapshot_id':run.snapshot_id,
        'scope':data['ledger']['scope'],'aggregation_basis':'sum_qualified_released_lines',
        'policy_hashes':run.policy_hashes,'config_hashes':run.config_hashes,
        'transform_commit':run.transform_commit,'dependency_lock_hash':run.dependency_lock_hash,
        'runtime_version':run.runtime_version})
