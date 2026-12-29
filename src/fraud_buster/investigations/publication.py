"""Atomic generation-checked catalog activation of verified investigation dossiers."""
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fraud_buster.catalog.publication import _register_artifact
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.contracts.errors import StaleVersion,IntegrityFailure
from fraud_buster.investigations.contracts import validate_manifest,make_manifest
from fraud_buster.investigations.io import load_json,require_inputs,artifacts
from fraud_buster.investigations.evidence import verify_cluster_bundle
from fraud_buster.investigations.lineage import require_lineage, require_predecessors


def publish_clusters(connection,packages,channel,expected_generation):
    packages=validate_manifest(packages)
    if packages['stage']!='packages' or packages['state']!='complete':raise ValueError('Complete packages required')
    if not isinstance(channel,str) or channel.strip()!=channel or not 1<=len(channel)<=128 or type(expected_generation) is not int or expected_generation<0:raise ValueError('Invalid channel generation')
    retained = packages['payload']['retention_dependencies']
    if len(retained) != 1:
        raise ValueError('Exactly one package lineage is required')
    lineage_artifact = retained[0]
    lineage = load_json(lineage_artifact)
    protocol = lineage['protocol']
    by_stage = require_lineage(protocol, lineage['inputs'])
    require_inputs(protocol, packages)
    require_predecessors(packages, by_stage, protocol)
    bundles = [(artifact, load_json(artifact)) for artifact in packages['payload']['bundles']]
    if any(bundle.get('lineage') != lineage_artifact for _, bundle in bundles):
        raise ValueError('Cluster bundle lineage differs from package lineage')
    if any(not verify_cluster_bundle(b) for _,b in bundles):raise ValueError('Unverified cluster dossier')
    ids=[];run_id=packages['manifest_id']
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('INSERT INTO investigation_channel(channel,generation) VALUES(%s,0) ON CONFLICT DO NOTHING',(channel,))
        cursor.execute('SELECT generation,run_id FROM investigation_channel WHERE channel=%s FOR UPDATE',(channel,));prior=cursor.fetchone()
        if str(prior['run_id'])!=run_id and prior['generation']!=expected_generation:raise StaleVersion('Investigation channel generation changed')
        cursor.execute('INSERT INTO investigation_run(run_id,config_hash,payload) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING',(run_id,packages['config_hash'],Jsonb(packages)))
        cursor.execute('SELECT payload FROM investigation_run WHERE run_id=%s',(run_id,))
        if cursor.fetchone()['payload']!=packages:raise IntegrityFailure('Investigation run conflicts')
        for artifact,bundle in bundles:
            snapshot=canonical_id('cluster_snapshot',dict(run_id=run_id,bundle_id=bundle['bundle_id']));ids.append(snapshot)
            artifact_id=_register_artifact(cursor,artifact,'json')
            cursor.execute('INSERT INTO investigation_snapshot(snapshot_id,run_id,cluster_id,artifact_id,payload) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                           (snapshot,run_id,bundle['assessment']['community_id'],artifact_id,Jsonb(bundle)))
            cursor.execute('SELECT payload FROM investigation_snapshot WHERE snapshot_id=%s',(snapshot,))
            if cursor.fetchone()['payload']!=bundle:raise IntegrityFailure('Cluster snapshot conflicts')
            for dependency in artifacts(bundle)+[artifact]:
                identity=_register_artifact(cursor,dependency,'immutable')
                cursor.execute('INSERT INTO investigation_dependency(snapshot_id,artifact_id) VALUES(%s,%s) ON CONFLICT DO NOTHING',(snapshot,identity))
        if str(prior['run_id'])!=run_id:cursor.execute('UPDATE investigation_channel SET generation=generation+1,run_id=%s WHERE channel=%s',(run_id,channel))
    return make_manifest('published',protocol,dict(cluster_snapshot_ids=ids),inputs=[run_id])
