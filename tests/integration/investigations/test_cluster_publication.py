from copy import deepcopy
import pytest
from fraud_scout.investigations.evidence import package_clusters
from fraud_scout.investigations.publication import publish_clusters
from fraud_scout.investigations.io import load_json
from fraud_scout.storage.mounts import artifact_path
from fraud_scout.contracts.errors import StaleVersion


def package(chain):
    e,inputs,a,v=chain
    return package_clusters(a,v,inputs,e['protocol'],e['settings'])


def test_publication_is_atomic_and_idempotent(db,investigation_chain,monkeypatch):
    import fraud_scout.investigations.publication as pub
    packages=package(investigation_chain)
    assert packages['state']=='complete',packages
    first=publish_clusters(db,packages,'test',0)
    assert first['state']=='complete'
    assert publish_clusters(db,packages,'test',0)==first
    assert db.execute('SELECT generation FROM investigation_channel').fetchone()[0]==1
    with pytest.raises(StaleVersion):publish_clusters(db,packages,'other',1)
    original=pub._register_artifact
    def broken(*args):raise ValueError('injected registration failure')
    monkeypatch.setattr(pub,'_register_artifact',broken)
    with pytest.raises(ValueError):publish_clusters(db,packages,'failed',0)
    assert db.execute("SELECT count(*) FROM investigation_channel WHERE channel='failed'").fetchone()[0]==0
    monkeypatch.setattr(pub,'_register_artifact',original)


def test_cluster_evidence_reproduces_members_edges_and_parent_locators(investigation_chain):
    from fraud_scout.investigations.evidence import verify_cluster_bundle
    e,inputs,a,v=investigation_chain;p=package(investigation_chain)
    assert p['state']=='complete'
    bundle=load_json(p['payload']['bundles'][0])
    assert bundle['assessment']['members']==['1234567893','1999999984']
    assert bundle['graph']['directed_edges']
    assert verify_cluster_bundle(bundle)
    assert bundle['row_map']['bytes']>0 and bundle['sources']
    forged=deepcopy(bundle);forged['graph']['directed_edges'][0]['released_lines']+=1
    assert not verify_cluster_bundle(forged)


def test_missing_reference_or_model_artifact_blocks_publication(db,investigation_chain):
    p=package(investigation_chain);bundle=load_json(p['payload']['bundles'][0]);source=bundle['dependencies'][0]
    artifact_path(source).chmod(0o600);artifact_path(source).write_bytes(b'corrupt')
    with pytest.raises(ValueError):publish_clusters(db,p,'test',0)
    assert db.execute('SELECT count(*) FROM investigation_channel').fetchone()[0]==0


def test_retention_records_all_dependencies(db,investigation_chain):
    p=package(investigation_chain);result=publish_clusters(db,p,'test',0)
    assert db.execute('SELECT count(*) FROM investigation_dependency').fetchone()[0]>10
    assert result['payload']['cluster_snapshot_ids']
    from fraud_scout.storage.retention import REFERENCES
    assert 'investigation_dependency' in REFERENCES and 'case_cluster_pin' in REFERENCES


def test_publication_rejects_invalid_stage_channel_and_unverified_bundle(db,investigation_chain,monkeypatch):
    import fraud_scout.investigations.publication as pub
    p=package(investigation_chain)
    with pytest.raises(ValueError,match='Complete packages'):publish_clusters(db,investigation_chain[0]['protocol'],'test',0)
    with pytest.raises(ValueError,match='Invalid channel'):publish_clusters(db,p,' bad',0)
    monkeypatch.setattr(pub,'verify_cluster_bundle',lambda b:False)
    with pytest.raises(ValueError,match='Unverified'):publish_clusters(db,p,'test',0)
    assert db.execute('SELECT count(*) FROM investigation_channel').fetchone()[0]==0


def test_rehashed_dossier_tampering_still_fails_source_reconciliation(investigation_chain,tmp_path):
    from fraud_scout.investigations.evidence import verify_cluster_bundle,verify_pinned_cluster
    from fraud_scout.investigations.io import store,store_json
    from fraud_scout.contracts.identity import canonical_id
    import pyarrow as pa,pyarrow.parquet as pq
    e,_,_,_=investigation_chain;b=load_json(package(investigation_chain)['payload']['bundles'][0])
    def rehash(value):return value|dict(bundle_id=canonical_id('cluster_bundle',{k:v for k,v in value.items() if k!='bundle_id'}))
    def table(artifact,change):
        rows=pq.read_table(artifact_path(artifact)).to_pylist();rows[0].update(change)
        path=tmp_path/'altered.parquet';pq.write_table(pa.Table.from_pylist(rows),path)
        return store(path,e['settings']['artifact_root'])
    # Recompute the outer digest: source validation must still catch the attack.
    for patch in (dict(required_scopes=[]),dict(assessment=b['assessment']|dict(status='credible_cluster')),
                  dict(graph=b['graph']|dict(nodes=[])),dict(row_map=b['row_map']|dict(sha256='0'*64)),
                  dict(row_map=table(b['row_map'],dict(released_lines=99999)))):
        assert not verify_cluster_bundle(rehash(b|patch))
    raw=table(b['sources'][0],dict(TOTAL_CLAIM_LINES=99999))
    assert not verify_cluster_bundle(rehash(b|dict(sources=[raw])))
    # A graph matching a rewritten lineage must still reconcile actual role edges.
    graph=deepcopy(b['graph']);graph['directed_edges'][0]['released_lines']+=1
    lineage=load_json(b['lineage']);inputs=deepcopy(lineage['inputs'])
    community=next(m for m in inputs if m['stage']=='communities')
    from fraud_scout.investigations.contracts import make_manifest
    artifact=store_json(graph,e['settings']);community['payload']['graphs']=[artifact]
    replacement=make_manifest('communities',e['protocol'],community['payload'],community['coverage'],artifacts=[artifact])
    inputs=[replacement if m['stage']=='communities' else m for m in inputs]
    fake=rehash(b|dict(graph=graph,lineage=store_json(lineage|dict(inputs=inputs),e['settings'])))
    assert not verify_cluster_bundle(fake)
    assert not verify_pinned_cluster(rehash(b|dict(row_map=b['row_map']|dict(bytes=1))))
