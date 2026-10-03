from copy import deepcopy
import hashlib
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fiscal_sentry.operations.qualification import qualify_pilot,run_bounded_query,review_outcomes

@pytest.fixture
def inputs(tmp_path):
    path=tmp_path/'source.parquet';pq.write_table(pa.table({'NPI':['1234567893',None,'invalid'],'lines':[1,2,3]}),path)
    source={'key':'synthetic','path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'bytes':path.stat().st_size,'rows':3,'release':'fixture-v1','npi_columns':['NPI']}
    return {'contract_version':1,'sources':[source]}, {'memory_mb':64,'spill_mb':64,'threads':1,'timeout_seconds':30,'require_full_sources':False}

def test_query_budget_failure_is_explicit(tmp_path):
    result=run_bounded_query('SELECT * FROM range(100)',[],{'timeout_seconds':10,'row_limit':2,'byte_limit':1000},tmp_path)
    assert result['state'] in {'failed','truncated'} and result['limit_reason'] is not None
    assert result['rows']==2

def test_repeated_execution(inputs):
    manifest,settings=inputs
    first=qualify_pilot(manifest,settings);second=qualify_pilot(manifest,settings)
    assert first['qualification_id']==second['qualification_id']
    assert first['quality']['state']=='verified'
    row=first['quality']['sources'][0]
    assert row['observed_rows']==3 and row['npi_nulls']['NPI']==1 and row['npi_invalid']['NPI']==1
    assert len(row['scans'])==2 and row['scans'][0]['rows']==3
    assert first['state']=='blocked' and first['review']['yield'] is None

def test_changed_input_version(inputs):
    m,s=inputs;first=qualify_pilot(m,s)
    changed=deepcopy(m);changed['sources'][0]['release']='fixture-v2'
    assert qualify_pilot(changed,s)['qualification_id']!=first['qualification_id']
    assert qualify_pilot(m,s|{'memory_mb':128})['qualification_id']!=first['qualification_id']

def test_partial_failure_is_visible(inputs):
    m,s=inputs;m=deepcopy(m);m['sources'][0]['sha256']='0'*64
    result=qualify_pilot(m,s)
    assert result['state']=='failed' and result['quality']['state']=='failed'
    assert result['quality']['sources'][0]['observed_rows'] is None
    m['sources'][0]['path']='/missing/source.parquet'
    result=qualify_pilot(m,s)
    assert result['state']=='failed' and result['quality']['sources'][0]['error_code']=='source_unavailable'

def test_invalid_or_missing_inputs(inputs):
    m,s=inputs
    with pytest.raises(ValueError):qualify_pilot({},s)
    with pytest.raises(ValueError):qualify_pilot(m,s|{'threads':8})
    result=qualify_pilot(m,s|{'require_full_sources':True})
    assert result['state']=='failed'

def sample():
    return {'independent':True,'session_id':'fictional-test-session','items':[
        {'sample_id':str(i),'kind':'lead' if i<20 else 'control' if i==20 else 'borderline','evidence_id':str(i).zfill(64),
         'reviews':[{'reviewer_id':'fictional-A','decision':'supported','seconds':10},
                    {'reviewer_id':'fictional-B','decision':'supported' if i!=0 else 'uncertain','seconds':12}]} for i in range(22)]}

def test_independent_review_reports_sample_metrics_without_fraud_claims():
    report=review_outcomes(sample())
    assert report['state']=='measured' and report['lead_count']==20
    assert report['yield']==19/20 and report['agreement']==21/22 and report['mean_seconds']==11
    bad=sample();bad['items'][0]['reviews'][1]['reviewer_id']='fictional-A'
    assert review_outcomes(bad)['state']=='invalid'
    assert review_outcomes(None)['yield'] is None

def test_source_profile_preserves_missingness_grain_and_amount_limits(tmp_path,inputs):
    _,s=inputs
    path=tmp_path/'profile.parquet'
    pq.write_table(pa.table({'NPI':['1234567893','1234567893','0000000000',''],'month':['2018-01','2018-01','2018-02',None],'lines':[1,1,2,0],'amount':[1.,1.,float('nan'),-5.]}),path)
    source={'key':'synthetic','path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size,
        'rows':4,'release':'fixture-v1','npi_columns':['NPI'],'grain_columns':['NPI','month'], 'month_column':'month','amount_column':'amount'}
    r=qualify_pilot({'contract_version':1,'sources':[source]},s)['quality']['sources'][0]
    assert r['profile']['duplicate_grain_extra_rows']==1
    assert r['profile']['npi_blank']['NPI']==1 and r['profile']['npi_zero']['NPI']==1
    assert r['profile']['amount_nonfinite']==1 and r['profile']['amount_negative']==1
    assert r['profile']['minimum_month']=='2018-01' and r['profile']['maximum_month']=='2018-02'
    assert r['capabilities']['monetary']=='blocked'

def test_full_source_memory_limit_is_named(inputs,monkeypatch):
    import duckdb
    import fiscal_sentry.operations.qualification as q
    def exhausted(*args,**kwargs):raise duckdb.OutOfMemoryException('synthetic budget exhaustion')
    monkeypatch.setattr(q,'_scan',exhausted)
    result=q.qualify_pilot(*inputs)
    assert result['quality']['sources'][0]['error_code']=='source_memory_limit'
    assert result['quality']['sources'][0]['observed_rows'] is None and result['state']=='failed'

def test_synthetic_inputs_do_not_claim_full_baselines(inputs):
    result=qualify_pilot(*inputs)
    assert result['quality']['full_baselines_match'] is False
    assert result['qualification_mode']=='fixture'

def test_trigger_failure_and_performance_misses_are_visible(inputs,api_publication):
    from fiscal_sentry.operations.acceptance import acceptance_basis
    from fiscal_sentry.features.monthly import artifact_path
    import pyarrow.parquet as pq
    _,s=inputs
    artifact=api_publication['context']['sources'][0]['artifact']
    path=artifact_path(artifact)
    source={'key':'fictional','path':str(path),'sha256':artifact['sha256'],'bytes':artifact['bytes'],
            'rows':pq.ParquetFile(path).metadata.num_rows,'release':'fixture'}
    m={'contract_version':1,'sources':[source],'publication':api_publication,'trigger_bundles':api_publication['bundles']}
    basis=acceptance_basis(api_publication,m['sources'],s)
    m['benchmark']={'state':'measured','basis_id':basis,'completion_snapshot_id':api_publication['snapshot_id'],'users':5,'all_reads_overlap_build':True,'published_completion_verified':True,'p95_seconds':3.,'pipeline_seconds':30.}
    report=qualify_pilot(m,s)
    assert report['triggers'][0]['state']=='verified' and report['performance']['state']=='missed'
    m['benchmark']['basis_id']='stale'
    assert qualify_pilot(m,s)['performance']['state']=='unavailable'
    m['trigger_bundles']=deepcopy(m['trigger_bundles']);m['trigger_bundles'][0]['manifest_artifact']['sha256']='0'*64
    assert qualify_pilot(m,s)['state']=='failed'
