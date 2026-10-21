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
