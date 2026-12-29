from copy import deepcopy
from pathlib import Path
from time import monotonic,sleep
import pytest
from fraud_buster.operations.benchmark import benchmark_pilot
from fraud_buster.operations.qualification import qualify_pilot


def test_benchmark_deadline_returns_without_waiting_for_readers():
    def build(started,cancel):started.set();cancel.wait(.2);return {}
    def slow():sleep(.2)
    begin=monotonic()
    result=benchmark_pilot(build,slow,{'users':5,'reads_per_user':3,'timeout_seconds':.03,'basis_id':'deadline-fixture'})
    assert result['state']=='failed'
    assert monotonic()-begin<.3


def test_host_raw_root_cannot_be_exposed_by_writable_alias(tmp_path):
    from fraud_buster.operations.host_paths import validate_host_roots
    raw=tmp_path/'raw';build=tmp_path/'build';artifact=tmp_path/'artifact';dagster=tmp_path/'dagster'
    for path in (raw,build,artifact,dagster):path.mkdir()
    env={'HHS_DATA_ROOT':str(raw),'FRAUD_BUSTER_BUILD_HOST':str(build),'FRAUD_BUSTER_ARTIFACT_HOST':str(artifact),'FRAUD_BUSTER_DAGSTER_HOST':str(dagster)}
    assert validate_host_roots(env)['raw']==str(raw)
    for value in (str(raw),str(tmp_path)):
        with pytest.raises(ValueError):validate_host_roots(env|{'FRAUD_BUSTER_BUILD_HOST':value})
    alias=tmp_path/'alias';alias.symlink_to(raw,target_is_directory=True)
    with pytest.raises(ValueError):validate_host_roots(env|{'FRAUD_BUSTER_ARTIFACT_HOST':str(alias)})


def test_acceptance_evidence_is_bound_to_one_publication(api_publication,tmp_path):
    from fraud_buster.operations.qualification import acceptance_basis
    from fraud_buster.features.monthly import artifact_path
    import pyarrow.parquet as pq
    from test_limits import sample
    pub=api_publication;source=pub['context']['sources'][0];a=source['artifact']
    m={'contract_version':1,'sources':[{'key':'fictional','path':str(artifact_path(a)), 'sha256':a['sha256'],'bytes':a['bytes'],
        'rows':pq.ParquetFile(artifact_path(a)).metadata.num_rows,'release':'fixture'}], 'publication':pub,'trigger_bundles':pub['bundles']}
    settings={'memory_mb':64,'spill_mb':64,'threads':1,'timeout_seconds':30,'require_full_sources':False}
    basis=acceptance_basis(pub,m['sources'],settings)
    m['benchmark']={'state':'measured','basis_id':basis,'users':5,'all_reads_overlap_build':True,'published_completion_verified':True,
        'completion_snapshot_id':pub['snapshot_id'],'p95_seconds':.1,'pipeline_seconds':1}
    m['restore']={'state':'verified','basis_id':basis,'backup_id':'fixture','case_hashes_match':True,'event_hashes_match':True,
        'missing_referenced_artifacts':[],'restored_snapshot_ids':[pub['snapshot_id']]}
    m['review']=sample();m['review']['basis_id']=basis;m['review']['snapshot_id']=pub['snapshot_id']
    from fraud_buster.contracts.identity import canonical_json
    from fraud_buster.storage.artifacts import commit_artifact
    import hashlib
    evidence_root=tmp_path/'reviews';evidence_root.mkdir();m['review']['evidence_artifacts']=[]
    for item in m['review']['items']:
        path=tmp_path/('review-'+item['sample_id']+'.json')
        path.write_bytes(canonical_json({'sample_id':item['sample_id'],'kind':item['kind'],'snapshot_id':pub['snapshot_id'],
            'publication_manifest_hash':pub['manifest_hash'],'scope':pub['context']['count_input']['ledger']['scope']}))
        artifact=commit_artifact(path,evidence_root,hashlib.sha256(path.read_bytes()).hexdigest())
        item['evidence_id']=artifact['sha256'];m['review']['evidence_artifacts'].append(artifact)
    result=qualify_pilot(m,settings)
    assert result['state']=='qualified_fixture'
    changed=settings|{'memory_mb':128}
    stale=qualify_pilot(m,changed)
    assert stale['state']=='blocked' and {'performance','restore','review'}<=set(stale['blockers'])
    unrelated=deepcopy(m);unrelated['sources'][0]['sha256']='0'*64
    assert qualify_pilot(unrelated,settings)['state']=='failed'
    old=deepcopy(m);old['trigger_bundles']=[]
    assert 'triggers' in qualify_pilot(old,settings)['blockers']


def test_active_hung_readers_are_terminated_at_deadline(tmp_path):
    marker=tmp_path/'lookup-started'
    def hung():marker.write_text('started');sleep(20)
    def build(started,cancel):started.set();cancel.wait(20);return {}
    begin=monotonic()
    result=benchmark_pilot(build,hung,{'users':5,'reads_per_user':3,'timeout_seconds':2,'basis_id':'hung-fixture'})
    assert marker.exists() and result['error_code']=='lookup_timeout'
    assert monotonic()-begin<2.4
