"""P02/O02: real Dagster/dbt execution, fenced retries and explicit failures."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
from urllib.parse import unquote, urlparse

import pytest
from fiscal_sentry.contracts.errors import IdempotencyConflict, StaleVersion
from fiscal_sentry.contracts.identity import input_fingerprint
from fiscal_sentry.pipelines.assets import build_assets
from fiscal_sentry.runtime.build_context import claim_build, root_for


def path_of(output):
    return Path(unquote(urlparse(output['uri']).path))


def changed_context(context,**values):
    result=context | values
    keys=('revision_ids','reference_ids','transform_commit','policy_hashes','config_hashes',
        'dependency_lock_hash','runtime_version','input_ids')
    result['fingerprint']=input_fingerprint({k:result[k] for k in keys})
    result['snapshot_id']=result['fingerprint']
    return result


def test_separate_build_roots_and_failed_contract(sparse_month_input,run_context):
    other=run_context | {'run_id':str(uuid4())}
    assert root_for(run_context)!=root_for(other)
    assert root_for(run_context)!=root_for(run_context | {'attempt':2})
    failed=deepcopy(sparse_month_input)
    failed['foundation_checks']['contract']='failed'
    result=build_assets(failed,run_context)
    assert result['features_built'] is False
    assert result['state']=='blocked'
    assert result['assets']==[]
    assert not list(root_for(run_context).glob('*.duckdb'))


def test_repeated_execution(sparse_month_input,run_context):
    a=build_assets(sparse_month_input,run_context)
    b=build_assets(sparse_month_input,run_context)
    assert a==b and a['features_built']
    assert len(a['assets'])==1
    assert a['assets'][0]['state']=='complete'
    assert a['receipt_id']==b['receipt_id']


def test_changed_input_version(sparse_month_input,run_context):
    first=build_assets(sparse_month_input,run_context)
    changed=changed_context(run_context,config_hashes=['f'*64])
    with pytest.raises(IdempotencyConflict):
        build_assets(sparse_month_input,changed)
    changed['run_id']=str(uuid4())
    second=build_assets(sparse_month_input,changed)
    assert first['fingerprint']!=second['fingerprint']
    assert first['assets'][0]['asset_version']!=second['assets'][0]['asset_version']


def test_partial_failure_is_visible(sparse_month_input,run_context):
    data=deepcopy(sparse_month_input)
    path_of(data['facts']).unlink()
    result=build_assets(data,run_context)
    assert result['state']=='failed' and result['features_built'] is False
    assert result['error_code']=='integrity_failure'
    assert result['assets']==[]


def test_unrelated_monetary_failure_does_not_block_counts(sparse_month_input,run_context):
    # The fixture's money is nonfinite; its count decision remains independently available.
    result=build_assets(sparse_month_input,run_context)
    assert result['state']=='complete' and result['features_built']


def test_owner_fencing_and_serial_writers(sparse_month_input,run_context):
    with claim_build(run_context) as owner:
        with pytest.raises(IdempotencyConflict):
            with claim_build(run_context):
                pytest.fail('Two writers acquired one private attempt')
        owner.assert_current()
    with pytest.raises(IdempotencyConflict):
        with claim_build(run_context | {'owner_token':str(uuid4())}):
            pass
    with claim_build(run_context) as owner:
        marker=owner.root/'owner.json'
        body=json.loads(marker.read_text())
        body['owner_token']=str(uuid4())
        marker.write_text(json.dumps(body))
        with pytest.raises(StaleVersion):
            owner.assert_current()


def test_missing_cached_evidence_is_not_success(sparse_month_input,run_context):
    first=build_assets(sparse_month_input,run_context)
    path_of(first['assets'][0]['outputs'][1]).unlink()
    retry=build_assets(sparse_month_input,run_context)
    assert retry['features_built'] is False and retry['state']=='failed'


def test_failed_dbt_is_not_a_clean_scan(sparse_month_input,run_context,monkeypatch):
    import fiscal_sentry.pipelines.dbt_runner as runner
    def fail(*args,**kwargs):
        raise OSError('synthetic storage failure')
    monkeypatch.setattr(runner,'run_dbt',fail)
    result=build_assets(sparse_month_input,run_context)
    assert result['state']=='failed' and result['assets']==[]


def test_cli_build(sparse_month_input,run_context,tmp_path):
    file=tmp_path/'input.json'
    file.write_text(json.dumps({'inputs':sparse_month_input,'context':run_context}))
    run=subprocess.run([sys.executable,'-m','fiscal_sentry.cli','build','--input-manifest',str(file)],
        text=True,capture_output=True,timeout=120)
    assert run.returncode==0,run.stderr
    result=json.loads(run.stdout)
    assert result['features_built'] is True
    file.write_text('{}')
    bad=subprocess.run([sys.executable,'-m','fiscal_sentry.cli','build','--input-manifest',str(file)],
        text=True,capture_output=True,timeout=20)
    assert bad.returncode!=0 and json.loads(bad.stdout)['state']=='failed'


def test_unsafe_run_identity(run_context):
    with pytest.raises(ValueError):
        root_for(run_context | {'run_id':'../escape'})


def test_cli_reports_blocked_and_invalid_input(sparse_month_input,run_context,tmp_path,monkeypatch,capsys):
    from fiscal_sentry.cli import main
    file=tmp_path/'cli.json'
    bad=deepcopy(sparse_month_input)
    bad['foundation_checks']['contract']='failed'
    file.write_text(json.dumps({'inputs':bad,'context':run_context}))
    monkeypatch.setattr(sys,'argv',['fiscal-sentry','build','--input-manifest',str(file)])
    assert main()==2
    assert json.loads(capsys.readouterr().out)['state']=='blocked'
    file.write_text('{}')
    assert main()==2
    assert json.loads(capsys.readouterr().out)['error_code']=='invalid_input'


def test_private_database_serialization(tmp_path):
    from fiscal_sentry.pipelines.dbt_runner import database_writer
    with database_writer(tmp_path):
        with pytest.raises(IdempotencyConflict):
            with database_writer(tmp_path):
                pass


def test_missing_source_on_retry_is_visible(sparse_month_input,run_context):
    assert build_assets(sparse_month_input,run_context)['features_built']
    path_of(sparse_month_input['facts']).unlink()
    retry=build_assets(sparse_month_input,run_context)
    assert retry['state']=='failed' and not retry['features_built']


def test_lost_owner_before_outputs_is_fenced(sparse_month_input,run_context,monkeypatch):
    import fiscal_sentry.pipelines.dbt_runner as runner
    original=runner.run_dbt
    def lose_owner(folder,qualified,limits):
        table=original(folder,qualified,limits)
        (root_for(run_context)/'owner.json').unlink()
        return table
    monkeypatch.setattr(runner,'run_dbt',lose_owner)
    before=list((Path(run_context['artifact_root'])/'objects').rglob('*'))
    with pytest.raises(StaleVersion):
        build_assets(sparse_month_input,run_context)
    assert list((Path(run_context['artifact_root'])/'objects').rglob('*'))==before


def test_initial_pilot_admits_one_build(run_context):
    with claim_build(run_context):
        with pytest.raises(IdempotencyConflict):
            with claim_build(run_context | {'run_id':str(uuid4())}):
                pass


def test_corrupt_receipt_fails_visibly(sparse_month_input,run_context):
    build_assets(sparse_month_input,run_context)
    receipt=root_for(run_context)/'execution.json'
    body=json.loads(receipt.read_text())
    body['receipt_id']='f'*64
    receipt.write_text(json.dumps(body))
    result=build_assets(sparse_month_input,run_context)
    assert result['state']=='failed' and result['error_code']=='integrity_failure'


def test_programmer_failure_propagates(sparse_month_input,run_context,monkeypatch):
    import fiscal_sentry.pipelines.dbt_runner as runner
    def defect(*args,**kwargs):
        raise RuntimeError('synthetic programmer defect')
    monkeypatch.setattr(runner,'run_dbt',defect)
    with pytest.raises(RuntimeError,match="synthetic programmer defect"):
        build_assets(sparse_month_input,run_context)
    assert not (root_for(run_context)/'execution.json').exists()


def test_dagster_definitions_are_loadable():
    from dagster import Definitions
    from fiscal_sentry.pipelines.definitions import defs
    Definitions.validate_loadable(defs)


def test_dagster_resource_claims_private_attempt(sparse_month_input,run_context,tmp_path):
    from dagster import build_resources
    from fiscal_sentry.pipelines.definitions import configured_bundle
    path=tmp_path/'resource.json'
    path.write_text(json.dumps({'inputs':sparse_month_input,'context':run_context}))
    with build_resources({'bundle':configured_bundle},
            resource_config={'bundle':{'config':{'input_manifest':str(path)}}}) as resources:
        assert resources.bundle['context']['owned_attempt']
        assert Path(resources.bundle['context']['build_root'])==root_for(run_context)
        with pytest.raises(IdempotencyConflict):
            with claim_build(run_context):
                pass



def test_configured_definitions_execute_with_default_settings(sparse_month_input,run_context,tmp_path):
    from dagster import DagsterInstance, execute_job
    from dagster._core.code_pointer import ModuleCodePointer
    from dagster._core.definitions.reconstruct import ReconstructableJob, ReconstructableRepository
    path=tmp_path/'configured-envelope.json'
    path.write_text(json.dumps({'inputs':sparse_month_input,'context':run_context}))
    instance_root=tmp_path/'dagster-instance'
    instance_root.mkdir()
    with DagsterInstance.local_temp(tempdir=str(instance_root),
            overrides={'telemetry':{'enabled':False}}) as instance:
        job=ReconstructableJob(ReconstructableRepository(
            ModuleCodePointer('fiscal_sentry.pipelines.definitions','defs',None)),'__ASSET_JOB')
        result=execute_job(job,instance=instance,
            run_config={'resources':{'bundle':{'config':{'input_manifest':str(path)}}}})
        assert result.success


@pytest.mark.parametrize('field',['all','decision_id','policy_hash','policy_basis'])
def test_malformed_nested_capability_is_rejected(sparse_month_input,run_context,tmp_path,monkeypatch,capsys,field):
    from fiscal_sentry.cli import main
    bad=deepcopy(sparse_month_input)
    if field=='all':
        bad['capability']={}
    else:
        del bad['capability'][field]
    with pytest.raises(ValueError):
        build_assets(bad,run_context)
    path=tmp_path/'malformed.json'
    path.write_text(json.dumps({'inputs':bad,'context':run_context}))
    monkeypatch.setattr(sys,'argv',['fiscal-sentry','build','--input-manifest',str(path)])
    assert main()==2
    result=json.loads(capsys.readouterr().out)
    assert result['state']=='failed' and not result['features_built']
    assert result['error_code']=='invalid_input'


def test_malformed_ledger_is_input_validation_error(sparse_month_input):
    from fiscal_sentry.features.contracts import CountInput
    from fiscal_sentry.contracts.identity import canonical_id
    data=deepcopy(sparse_month_input)
    malformed={'contract_version':1,'kind':'source_quality'}
    malformed['ledger_id']=canonical_id('quality_ledger',malformed)
    data['ledger']=malformed
    with pytest.raises(ValueError):
        CountInput.model_validate(data)
