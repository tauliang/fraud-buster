"""Trusted local intake uses original publisher cells, never report authority."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from psycopg.types.json import Jsonb

from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.curation.common import npi
from fraud_buster.detection.growth import evaluate_growth
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.operations.screening_intake import load_intake_config, run_screening_intake, verify_intake_receipt


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def intake(tmp_path,postgres_url):
    raw=tmp_path/'raw';raw.mkdir();reports=tmp_path/'reports';reports.mkdir()
    artifacts=tmp_path/'artifacts';artifacts.mkdir();build=tmp_path/'build';build.mkdir()
    source=raw/'publisher.parquet';rule=resolve_rule('R001',{'implementation_commit':'c'*40})
    months={f'2018-{m:02}':v for m,v in enumerate([20,22,24,26,28,30,101,120,150],1)}
    rows=[];evaluations=[]
    for index in range(24):
        stem=str(100000000+index)
        provider=next(stem+str(d) for d in range(10) if npi(stem+str(d))[1]=='structurally_valid')
        candidate=dict(billing_npi=provider,hcpcs='A0001',window_start='2018-01',service_month='2018-09')
        evaluations.append(dict(candidate=candidate,source_reconciled=True,evaluation=evaluate_growth(months,'2018-09',rule)))
        for month,count in months.items():
            rows.append(dict(BILLING_PROVIDER_NPI_NUM=provider,SERVICING_PROVIDER_NPI_NUM='1999999984',HCPCS_CODE='A0001',CLAIM_FROM_MONTH=month,TOTAL_CLAIM_LINES=count))
    pq.write_table(pa.Table.from_pylist(rows),source,row_group_size=7)
    sha=digest(source);revision=canonical_id('dataset_revision',dict(dataset_id='medicaid-provider-spending',artifact_hash=sha))
    cells=[dict(billing_npi=r['BILLING_PROVIDER_NPI_NUM'],hcpcs=r['HCPCS_CODE'],service_month=r['CLAIM_FROM_MONTH'],physical_ordinal=i) for i,r in enumerate(rows)]
    pq.write_table(pa.Table.from_pylist(cells),reports/'source-cells.parquet')
    verified=dict(source_commit='c'*40,source_parquet_sha256=sha,feature_manifest_id='f'*64,rule=rule,evaluation_count=24,reconciled_count=24,evaluations=evaluations)
    initial=dict(feature_manifest_id='f'*64,rankings=dict(relative_growth=[v['candidate'] for v in evaluations[:12]],high_volume_growth=[v['candidate'] for v in evaluations[12:]]))
    (reports/'verified-screen.json').write_text(json.dumps(verified));(reports/'initial_candidates.json').write_text(json.dumps(initial))
    (reports/'source-integrity.json').write_text(json.dumps(dict(path='/untrusted/never/read',bytes=source.stat().st_size,sha256=sha,verified=True)))
    for name in ('relative_growth.sql','high_volume_growth.sql','verify_screen.py'):(reports/name).write_text('fixture '+name)
    secret=tmp_path/'database_url';secret.write_text(postgres_url);secret.chmod(0o600)
    config=dict(contract_version=1,settings=dict(HHS_DATA_ROOT=str(raw),FRAUD_BUSTER_BUILD_ROOT=str(build),FRAUD_BUSTER_ARTIFACT_ROOT=str(artifacts),FRAUD_BUSTER_AUTH_MODE='local',FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT='256MiB',FRAUD_BUSTER_SPILL_LIMIT='256MiB'),database_url_file=str(secret),provider_source_roots=[str(raw)],operator_subject='screening-operator',report_dir=str(reports),input_sha256={p.name:digest(p) for p in reports.iterdir()},source=dict(path=str(source),sha256=sha,bytes=source.stat().st_size,revision_id=revision,population_rows=len(rows)),source_commit='c'*40,feature_manifest_id='f'*64,rule_hash=rule['rule_hash'],config_hash=rule['config_hash'],cohort='fixture-screen',expected_count=24)
    config_path=tmp_path/'operator.json';config_path.write_text(json.dumps(config))
    return dict(config=config,path=config_path,reports=reports,receipt=tmp_path/'receipt.json',source=source)


def rewrite(intake,name,mutate):
    path=intake['reports']/name;data=json.loads(path.read_text());mutate(data);path.write_text(json.dumps(data))
    intake['config']['input_sha256'][name]=digest(path);intake['path'].write_text(json.dumps(intake['config']))


def run(intake,db,**kwargs):
    from contextlib import nullcontext
    return run_screening_intake(intake['path'],intake['receipt'],connection_factory=lambda:nullcontext(db),**kwargs)


def test_24_native_cases_replay_no_new_events_and_later_claim_healthy(db,intake):
    result=run(intake,db);assert result['state']=='complete' and result['counts']==dict(accepted=24,duplicate=0,failed=0)
    assert result['attempted_count']==24 and [r['index'] for r in result['records']]==list(range(24))
    assert intake['receipt'].stat().st_mode&0o777==0o600
    config=load_intake_config(intake['path']);actor=config['actor'];settings=config['settings']
    health=verify_intake_receipt(db,intake['receipt'],actor,settings)
    assert health['case_count']==24 and health['selection_id']==result['selection_id']
    from fraud_buster.cases.commands import apply_command
    case_id=result['records'][0]['case_id']
    apply_command(db,case_id,actor,dict(command_id=str(uuid4()),type='claim',expected_version=1,reason='Demonstration claim',parameters={}))
    assert verify_intake_receipt(db,intake['receipt'],actor,settings)['case_count']==24
    replay=run(intake,db);assert replay['counts']==dict(accepted=0,duplicate=24,failed=0)
    assert [r['dossier_id'] for r in replay['records']]==[r['dossier_id'] for r in result['records']]
    assert db.execute('SELECT count(*) FROM review_event').fetchone()[0]==25
    assert db.execute('SELECT assignee,version FROM review_case WHERE case_id=%s',(case_id,)).fetchone()==(actor['sub'],2)


@pytest.mark.parametrize('name,mutate',[
 ('verified-screen.json',lambda d:d.update(evaluation_count=23)),
 ('verified-screen.json',lambda d:d.update(feature_manifest_id='a'*64)),
 ('source-integrity.json',lambda d:d.update(sha256='a'*64)),
 ('initial_candidates.json',lambda d:d['rankings']['relative_growth'].reverse()),
])
def test_whole_input_failure_never_successful_empty_intake(db,intake,name,mutate):
    rewrite(intake,name,mutate);result=run(intake,db)
    assert result['state']=='failed' and result['counts']['accepted']==0 and result['attempted_count']==0
    assert db.execute('SELECT count(*) FROM review_case').fetchone()[0]==0


def test_input_digest_corrupt_and_source_bytes_independently_verified(db,intake):
    (intake['reports']/'relative_growth.sql').write_text('corrupt')
    assert run(intake,db)['state']=='failed'
    intake['config']['input_sha256']['relative_growth.sql']=digest(intake['reports']/'relative_growth.sql');intake['path'].write_text(json.dumps(intake['config']))
    raw=intake['source'].read_bytes();intake['source'].write_bytes(b'X'+raw[1:])
    assert run(intake,db)['state']=='failed'


def test_bad_record_count_locator_and_reconciliation_are_explicit_failures(db,intake):
    rewrite(intake,'verified-screen.json',lambda d:d['evaluations'][3]['evaluation']['baseline_counts'].__setitem__(0,999))
    result=run(intake,db)
    assert result['counts']==dict(accepted=23,duplicate=0,failed=1)
    assert result['records'][3]['outcome']=='failed' and len(result['records'])==24
    assert db.execute('SELECT count(*) FROM provider_dossier').fetchone()[0]==23


def test_forged_locator_cannot_be_admitted(db,intake):
    path=intake['reports']/'source-cells.parquet';cells=pq.read_table(path).to_pylist();cells[0]['physical_ordinal']=215
    pq.write_table(pa.Table.from_pylist(cells),path);intake['config']['input_sha256'][path.name]=digest(path);intake['path'].write_text(json.dumps(intake['config']))
    result=run(intake,db);assert result['counts']==dict(accepted=23,duplicate=0,failed=1)
    assert result['records'][0]['outcome']=='failed'


def test_duplicate_identity_enumerated_failure_no_silent_dedupe(db,intake):
    rewrite(intake,'verified-screen.json',lambda d:d['evaluations'].__setitem__(1,deepcopy(d['evaluations'][0])))
    result=run(intake,db);assert result['state']=='failed' and result['attempted_count']==0


def test_crash_after_commit_recovers_by_principal_bound_case_key(db,intake):
    def crash(record):raise RuntimeError('simulated process crash')
    with pytest.raises(RuntimeError):run(intake,db,on_record_committed=crash)
    assert db.execute('SELECT count(*) FROM review_case').fetchone()[0]==1
    result=run(intake,db);assert result['counts']==dict(accepted=23,duplicate=1,failed=0)
    assert db.execute('SELECT count(*) FROM review_event').fetchone()[0]==24


def test_registered_without_case_is_accepted_and_creation_failure_rolls_back(db,intake,monkeypatch):
    import fraud_buster.operations.screening_intake as module
    actual=module.create_provider_case
    def fail(*args,**kwargs):raise ValueError('creation unavailable')
    monkeypatch.setattr(module,'create_provider_case',fail)
    assert run(intake,db)['counts']['failed']==24
    assert db.execute('SELECT count(*) FROM provider_dossier').fetchone()[0]==0
    monkeypatch.setattr(module,'create_provider_case',actual)
    result=run(intake,db);assert result['counts']['accepted']==24


def test_changed_subject_receipt_prevents_silent_principal_replay(db,intake):
    run(intake,db);intake['config']['operator_subject']='different-operator';intake['path'].write_text(json.dumps(intake['config']))
    result=run(intake,db);assert result['state']=='failed' and result['attempted_count']==0
    assert db.execute('SELECT count(*) FROM review_case').fetchone()[0]==24


@pytest.mark.parametrize('mutate',[
 lambda d:d['records'].pop(),
 lambda d:d['records'][0].update(case_id=str(uuid4())),
 lambda d:d['records'].reverse(),
 lambda d:d['records'][0].update(dossier_id='a'*64),
 lambda d:d.update(selection_id='a'*64),
 lambda d:d['records'][0].update(outcome='failed'),
 lambda d:d['input_sha256'].pop('verify_screen.py'),
 lambda d:d['input_sha256'].update({'relative_growth.sql':'a'*64}),
])
def test_health_checks_identities_and_order_not_count(db,intake,mutate):
    run(intake,db);data=json.loads(intake['receipt'].read_text());mutate(data);intake['receipt'].write_text(json.dumps(data))
    c=load_intake_config(intake['path'])
    with pytest.raises((ValueError,IntegrityFailure)) as exc:verify_intake_receipt(db,intake['receipt'],c['actor'],c['settings'])
    assert exc.value is not None


def test_health_missing_corrupt_artifact_and_current_scope_fail(db,intake):
    result=run(intake,db);c=load_intake_config(intake['path'])
    with pytest.raises(Forbidden):verify_intake_receipt(db,intake['receipt'],c['actor']|dict(data_scopes=[]),c['settings'])
    row=db.execute('SELECT payload FROM review_case WHERE case_id=%s',(result['records'][0]['case_id'],)).fetchone()[0]
    from fraud_buster.storage.mounts import artifact_path
    path=artifact_path(row['provider_refs'][0]['bundle']['row_map']);path.chmod(0o600);path.write_bytes(b'corrupt')
    with pytest.raises(IntegrityFailure):verify_intake_receipt(db,intake['receipt'],c['actor'],c['settings'])


@pytest.mark.parametrize('change',[
 dict(unknown=True),dict(expected_count=0),dict(operator_subject=' '),dict(provider_source_roots=[]),dict(schema='bad-name'),
])
def test_operator_config_rejects_unknown_and_unbounded_inputs(intake,change):
    intake['path'].write_text(json.dumps(intake['config']|change))
    with pytest.raises(ValueError):load_intake_config(intake['path'])


def test_prior_year_informational_observations_do_not_fail_native_nine_month_intake(db,intake):
    rewrite(intake,'verified-screen.json',lambda d:d['evaluations'][0]['evaluation']['trigger']['seasonality'].update(prior_year_counts=[444,555,666]))
    assert run(intake,db)['state']=='complete'


def test_existing_dossier_without_case_creates_accepted_case(db,intake,monkeypatch):
    import fraud_buster.operations.screening_intake as module
    c=load_intake_config(intake['path']);prepared=module._prepare(c);bundle=module._bundle(c,prepared,0)
    module.register_provider_dossier(db,c['actor'],bundle,c['settings'])
    result=run(intake,db)
    assert result['records'][0]['registration_status']=='already_registered' and result['records'][0]['outcome']=='accepted'


def test_changed_case_body_fails_and_does_not_report_duplicate(db,intake):
    import fraud_buster.operations.screening_intake as module
    c=load_intake_config(intake['path']);prepared=module._prepare(c);bundle=module._bundle(c,prepared,0)
    module.register_provider_dossier(db,c['actor'],bundle,c['settings'])
    module.create_provider_case(db,c['actor'],'provider-intake:'+bundle['dossier_id'],dict(dossier_id=bundle['dossier_id'],title='Changed body',unassigned=True))
    result=run(intake,db)
    assert result['counts']==dict(accepted=23,duplicate=0,failed=1)
    assert result['records'][0]['error_code']=='idempotency_conflict'


def test_false_reconciliation_record_failure_and_out_of_range_locator(db,intake):
    rewrite(intake,'verified-screen.json',lambda d:d['evaluations'][0].update(source_reconciled=False))
    path=intake['reports']/'source-cells.parquet';cells=pq.read_table(path).to_pylist();cells[9]['physical_ordinal']=-1
    pq.write_table(pa.Table.from_pylist(cells),path);intake['config']['input_sha256'][path.name]=digest(path);intake['path'].write_text(json.dumps(intake['config']))
    result=run(intake,db)
    assert result['counts']==dict(accepted=22,duplicate=0,failed=2)
    assert result['records'][0]['error_stage']=='native_build'


def test_receipt_missing_invalid_and_current_additional_scope_are_not_ready(db,intake):
    from fraud_buster.contracts.errors import IntegrityFailure,Forbidden
    c=load_intake_config(intake['path'])
    with pytest.raises(IntegrityFailure):verify_intake_receipt(db,intake['receipt'],c['actor'],c['settings'])
    intake['receipt'].write_text('{broken')
    with pytest.raises(IntegrityFailure):verify_intake_receipt(db,intake['receipt'],c['actor'],c['settings'])
    intake['receipt'].unlink();result=run(intake,db)
    current=db.execute('SELECT payload FROM review_case WHERE case_id=%s',(result['records'][0]['case_id'],)).fetchone()[0]
    current['supplements']=[dict(required_scopes=[dict(dataset='enrollment',program='Medicaid',provider_role='provider',cohort='fixture-screen')])]
    db.execute('UPDATE review_case SET payload=%s WHERE case_id=%s',(Jsonb(current),result['records'][0]['case_id']))
    with pytest.raises(Forbidden):verify_intake_receipt(db,intake['receipt'],c['actor'],c['settings'])
    health_actor=c['actor']|dict(sub='health-reader',data_scopes=c['actor']['data_scopes']+[current['supplements'][0]['required_scopes'][0]])
    assert verify_intake_receipt(db,intake['receipt'],health_actor,c['settings'])['case_count']==24


@pytest.mark.parametrize('change',[
 lambda c:c.update(feature_manifest_id='not-a-hash'),
 lambda c:c['settings'].update(DATABASE_URL='postgresql://untrusted'),
 lambda c:c['input_sha256'].pop('verify_screen.py'),
 lambda c:c['input_sha256'].update({'../outside.json':'a'*64}),
 lambda c:c['source'].update(extra=True),
 lambda c:c.update(provider_source_roots=[c['report_dir']]),
 lambda c:c['source'].update(bytes=0),
 lambda c:c['source'].update(revision_id='a'*64),
 lambda c:c.update(actor={'roles':['administrator'],'data_scopes':[]}),
])
def test_config_pins_do_not_allow_report_paths_or_submitted_authority(intake,change):
    change(intake['config']);intake['path'].write_text(json.dumps(intake['config']))
    with pytest.raises((ValueError,IntegrityFailure)):load_intake_config(intake['path'])


def test_private_secret_permissions_and_canonical_nonsymlink_paths(intake):
    secret=Path(intake['config']['database_url_file']);secret.chmod(0o644)
    with pytest.raises(ValueError):load_intake_config(intake['path'])
    secret.chmod(0o600);link=secret.parent/'source-link';link.symlink_to(intake['source'])
    intake['config']['source']['path']=str(link);intake['path'].write_text(json.dumps(intake['config']))
    with pytest.raises(ValueError):load_intake_config(intake['path'])


def test_duplicate_json_keys_and_json_budget_rejected(intake,monkeypatch):
    from fraud_buster.operations import screening_intake as module
    intake['path'].write_text('{"contract_version":1,"contract_version":1}')
    with pytest.raises(ValueError):load_intake_config(intake['path'])
    with pytest.raises(ValueError):module._json(intake['path'],budget=1)


@pytest.mark.parametrize('name,mutate',[
 ('verified-screen.json',lambda d:d.update(source_commit='a'*40)),
 ('initial_candidates.json',lambda d:d['rankings']['relative_growth'].pop()),
])
def test_preflight_provenance_and_rankings_are_strict(db,intake,name,mutate):
    rewrite(intake,name,mutate);assert run(intake,db)['attempted_count']==0


def test_invalid_selected_subject_is_one_explicit_record_failure(db,intake):
    rewrite(intake,'verified-screen.json',lambda d:d['evaluations'][0]['candidate'].update(billing_npi='invalid'))
    rewrite(intake,'initial_candidates.json',lambda d:d['rankings']['relative_growth'][0].update(billing_npi='invalid'))
    result=run(intake,db);assert result['counts']==dict(accepted=23,duplicate=0,failed=1)


def test_invalid_window_and_missing_complete_locators_fail_per_record(db,intake):
    rewrite(intake,'verified-screen.json',lambda d:d['evaluations'][0]['candidate'].update(window_start='2017-12'))
    rewrite(intake,'initial_candidates.json',lambda d:d['rankings']['relative_growth'][0].update(window_start='2017-12'))
    path=intake['reports']/'source-cells.parquet';cells=pq.read_table(path).to_pylist()[18:]
    pq.write_table(pa.Table.from_pylist(cells),path);intake['config']['input_sha256'][path.name]=digest(path);intake['path'].write_text(json.dumps(intake['config']))
    result=run(intake,db);assert result['counts']==dict(accepted=22,duplicate=0,failed=2)


def test_duplicate_semantic_records_rejected_in_complete_ranked_list(db,intake):
    rewrite(intake,'verified-screen.json',lambda d:d['evaluations'].__setitem__(1,deepcopy(d['evaluations'][0])))
    rewrite(intake,'initial_candidates.json',lambda d:d['rankings']['relative_growth'].__setitem__(1,deepcopy(d['rankings']['relative_growth'][0])))
    assert run(intake,db)['attempted_count']==0


def test_population_and_extraction_bounds_checked_before_mutation(db,intake,monkeypatch):
    from fraud_buster.operations import screening_intake as module
    intake['config']['source']['population_rows']+=1;intake['path'].write_text(json.dumps(intake['config']))
    assert run(intake,db)['attempted_count']==0
    intake['config']['source']['population_rows']-=1;intake['path'].write_text(json.dumps(intake['config']));monkeypatch.setattr(module,'MAX_LOCATORS',1)
    assert run(intake,db)['attempted_count']==0


def test_configured_schema_applied_on_every_real_factory_acquisition(db,intake):
    schema=db.execute('SELECT current_schema()').fetchone()[0];intake['config']['schema']=schema;intake['path'].write_text(json.dumps(intake['config']))
    result=run_screening_intake(intake['path'],intake['receipt'])
    assert result['counts']['accepted']==24
    assert db.execute('SELECT count(*) FROM review_case').fetchone()[0]==24


def test_runtime_root_symlinks_cannot_be_normalized_into_trust(intake):
    path=Path(intake['config']['settings']['FRAUD_BUSTER_BUILD_ROOT']);link=path.parent/'build-link';link.symlink_to(path,target_is_directory=True)
    intake['config']['settings']['FRAUD_BUSTER_BUILD_ROOT']=str(link);intake['path'].write_text(json.dumps(intake['config']))
    with pytest.raises(ValueError):load_intake_config(intake['path'])


def test_corrected_operator_config_recovers_after_failure_without_known_subject(db,intake):
    original=deepcopy(intake['config']);intake['path'].write_text(json.dumps(original|dict(unknown=True)))
    assert run(intake,db)['attempted_count']==0
    intake['path'].write_text(json.dumps(original))
    assert run(intake,db)['state']=='complete'


def test_receipt_runtime_provenance_is_separate_from_replay_identity(db,intake,monkeypatch):
    from fraud_buster.operations import screening_intake as module
    monkeypatch.setattr(module,'_implementation_commit',lambda:'a'*40)
    monkeypatch.setattr(module,'_worktree_dirty',lambda:False)
    first=run(intake,db)
    assert first['implementation_commit']=='a'*40 and first['worktree_dirty'] is False
    assert first['importer_source_sha256']==digest(Path(module.__file__).resolve())
    monkeypatch.setattr(module,'_implementation_commit',lambda:'b'*40)
    monkeypatch.setattr(module,'_worktree_dirty',lambda:True)
    replay=run(intake,db)
    assert replay['implementation_commit']=='b'*40 and replay['worktree_dirty'] is True
    assert replay['selection_id']==first['selection_id']
    assert replay['importer_source_sha256']==first['importer_source_sha256']
    for key in ('record_id','dossier_id','bundle_id','case_id'):
        assert [item[key] for item in replay['records']]==[item[key] for item in first['records']]
    assert replay['counts']==dict(accepted=0,duplicate=24,failed=0)
    assert db.execute('SELECT count(*) FROM review_event').fetchone()[0]==24


def intake_scope(dataset='hcpcs',program='Medicaid',provider_role='billing',cohort='fixture-screen'):
    return dict(dataset=dataset,program=program,provider_role=provider_role,cohort=cohort)


@pytest.mark.parametrize('extra_scope',[
    intake_scope('enrollment','Medicaid','provider'),
    intake_scope('revoked','Medicare','provider'),
])
def test_trusted_reference_scopes_allow_replay_after_legitimate_supplement_without_reset(db,intake,extra_scope):
    import base64
    from fraud_buster.cases.commands import apply_command
    from fraud_buster.cases.service import get_case,list_events
    original=run(intake,db);assert original['counts']==dict(accepted=24,duplicate=0,failed=0)
    health_receipt=intake['receipt'].read_bytes();config=load_intake_config(intake['path'])
    primary=config['actor']['data_scopes'][0]
    assert config['actor']['data_scopes']==[primary]
    investigator=config['actor']|dict(data_scopes=[primary,extra_scope])
    case_id=original['records'][0]['case_id']
    apply_command(db,case_id,investigator,dict(command_id=str(uuid4()),type='claim',expected_version=1,
        reason='Claim synthetic investigation before attaching reference',parameters={}),settings=config['settings'])
    content=b'Provisional reference context for synthetic intake replay'
    parameters=dict(filename='reference.txt',media_type='text/plain',title='Synthetic reference context',publisher=None,
        source_url=None,retrieved_at='2026-12-11',observed_at=None,known_at=None,effective_start=None,effective_end=None,
        applicability_scope=dict(npi=None,provider_role=None,program=None,state=None,service=None,observation_start=None,observation_end=None),
        applicability='Synthetic provisional reference; no finding or independent qualification',conflicts=[],
        required_scopes=[extra_scope],expected_sha256=hashlib.sha256(content).hexdigest(),content_base64=base64.b64encode(content).decode())
    investigated=apply_command(db,case_id,investigator,dict(command_id=str(uuid4()),type='attach_supplement',expected_version=2,
        reason='Synthetic investigation reference attachment',evidence_refs=[],parameters=parameters),settings=config['settings'])
    assert investigated['supplements'][0]['qualification']=='provisional'
    history=list_events(db,case_id,investigator)
    assert len(history)==3 and db.execute('SELECT count(*) FROM review_event').fetchone()[0]==26
    failed_receipt=intake['receipt'].with_name('primary-only-replay.json')
    denied=run(intake|dict(receipt=failed_receipt),db)
    assert denied['counts']==dict(accepted=0,duplicate=23,failed=1)
    assert denied['records'][0]['outcome']=='failed' and denied['records'][0]['error_code']=='forbidden'
    assert intake['receipt'].read_bytes()==health_receipt
    assert list_events(db,case_id,investigator)==history and get_case(db,case_id,investigator)==investigated
    assert db.execute('SELECT count(*) FROM review_case').fetchone()[0]==24
    assert db.execute('SELECT count(*) FROM review_event').fetchone()[0]==26
    intake['config']['data_scopes']=[primary,extra_scope];intake['path'].write_text(json.dumps(intake['config']))
    configured=load_intake_config(intake['path'])
    assert configured['actor']['roles']==['analyst'] and configured['actor']['data_scopes']==[primary,extra_scope]
    replay_receipt=intake['receipt'].with_name('authorized-replay.json')
    replay=run(intake|dict(receipt=replay_receipt),db)
    assert replay['counts']==dict(accepted=0,duplicate=24,failed=0)
    assert replay['selection_id']==original['selection_id']
    for key in ('record_id','dossier_id','bundle_id','case_id'):
        assert [record[key] for record in replay['records']]==[record[key] for record in original['records']]
    assert list_events(db,case_id,investigator)==history and get_case(db,case_id,investigator)==investigated
    assert db.execute('SELECT count(*) FROM review_event').fetchone()[0]==26
    assert intake['receipt'].read_bytes()==health_receipt
    assert verify_intake_receipt(db,intake['receipt'],configured['actor'],configured['settings'])['case_count']==24


@pytest.mark.parametrize('scopes',[
    None,[],{},'hcpcs',[None],[{}],
    [intake_scope(),intake_scope()],
    [intake_scope('enrollment','Medicaid','provider')],
    [intake_scope(cohort='different-cohort')],
    [intake_scope(),intake_scope('enrollment','Medicaid','provider',cohort='different-cohort')],
    [intake_scope(),intake_scope('unknown','Medicaid','provider')],
    [intake_scope(),intake_scope('revoked','Medicaid','provider')],
    [intake_scope(),intake_scope('enrollment','Medicaid','billing')],
    [intake_scope()|dict(revision_ids=['a'*64])],
    [intake_scope()|dict(program=7)],
    [intake_scope(),intake_scope('enrollment','Medicaid','provider'),intake_scope('revoked','Medicare','provider'),intake_scope()],
])
def test_operator_reference_scope_configuration_rejects_unbounded_or_forged_authority(intake,scopes):
    intake['config']['data_scopes']=scopes;intake['path'].write_text(json.dumps(intake['config']))
    with pytest.raises(ValueError):load_intake_config(intake['path'])


def test_operator_accepts_all_three_explicit_scopes_and_primary_only_option(intake):
    primary=intake_scope();all_scopes=[intake_scope('revoked','Medicare','provider'),primary,intake_scope('enrollment','Medicaid','provider')]
    intake['config']['data_scopes']=all_scopes;intake['path'].write_text(json.dumps(intake['config']))
    assert load_intake_config(intake['path'])['actor']['data_scopes']==all_scopes
    intake['config']['data_scopes']=[primary];intake['path'].write_text(json.dumps(intake['config']))
    assert load_intake_config(intake['path'])['actor']['data_scopes']==[primary]
