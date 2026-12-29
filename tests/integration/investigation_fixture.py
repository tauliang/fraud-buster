import hashlib,json
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fraud_buster.investigations.protocol import freeze_protocol


@pytest.fixture
def investigation_env(tmp_path,monkeypatch):
    # Synthetic contracts use placeholder commit/lock IDs; production execution has no bypass.
    monkeypatch.setattr("fraud_buster.investigations.campaign.verify_execution",lambda config:None)
    settings={k:str(tmp_path/k) for k in ('raw_root','build_root','artifact_root','reference_root')}
    for v in settings.values():Path(v).mkdir()
    rows=[]
    for provider in ('1234567893','1000000004'):
        for month in range(1,10):
            rows.append(dict(BILLING_PROVIDER_NPI_NUM=provider,SERVICING_PROVIDER_NPI_NUM='1999999984',
                HCPCS_CODE='A0001',CLAIM_FROM_MONTH=f'2018-{month:02}',TOTAL_PATIENTS=12,
                TOTAL_CLAIM_LINES=20 if month<=6 or provider=='1000000004' else 120,TOTAL_PAID=float('nan')))
    def prepare(data=None,**patch):
        data=rows if data is None else data
        path=Path(settings['raw_root'])/'source.parquet';pq.write_table(pa.Table.from_pylist(data),path,row_group_size=7)
        family=Path(settings['reference_root'])/'family.json'
        family.write_text(json.dumps({'version':1,'status':'qualified','families':[{'code':'A0001','family':'test_family','start':'2010-01','end':None}]}))
        cfg=dict(version=1,as_of='2026-10-20',transform_commit='a'*40,dependency_lock_hash='b'*64,buckets=2,
            sources=[dict(key='hcpcs',filename=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size,rows=len(data))],
            references=[dict(kind='family',filename=family.name,sha256=hashlib.sha256(family.read_bytes()).hexdigest(),known_at='2010-01-01')])|patch
        return freeze_protocol(cfg,settings)
    return {'settings':settings,'rows':rows,'prepare':prepare,'protocol':prepare()}


@pytest.fixture
def investigation_chain(investigation_env):
    return build_investigation_chain(investigation_env)


def build_investigation_chain(investigation_env):
    from fraud_buster.investigations.curation import qualify_population
    from fraud_buster.investigations.references import qualify_references
    from fraud_buster.investigations.features import build_investigation_features
    from fraud_buster.investigations.model_runner import fit_score_population
    from fraud_buster.investigations.similarity import cluster_similarity
    from fraud_buster.investigations.communities import discover_communities
    from fraud_buster.investigations.assessment import assess_clusters
    from fraud_buster.investigations.evaluation import evaluate_campaign
    e=investigation_env;p=e['protocol'];s=e['settings']
    q=qualify_population(p,s);r=qualify_references(p,s);f=build_investigation_features(q,r,p,s);scores=fit_score_population(f,p,s)
    similarity=cluster_similarity(scores,f,p,s);c=discover_communities(f,scores,r,p,s)
    a=assess_clusters(c,similarity,f,r,None,p,s);v=evaluate_campaign(f,scores,a,r,None,p,s)
    return e,[q,r,f,scores,similarity,c],a,v


def cluster_setup(db,chain):
    from fraud_buster.investigations.evidence import package_clusters
    from fraud_buster.investigations.publication import publish_clusters
    e,inputs,a,v=chain;p=package_clusters(a,v,inputs,e['protocol'],e['settings']);published=publish_clusters(db,p,'investigations',0)
    actor=dict(sub='analyst',roles=['analyst'],data_scopes=[dict(dataset='hcpcs',program='Medicaid',provider_role=r,cohort='tryharder') for r in ('billing','servicing')])
    return published['payload']['cluster_snapshot_ids'][0],actor
