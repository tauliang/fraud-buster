"""Verified immutable outputs become ready atomically with optional generation CAS."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
from uuid import UUID

import duckdb
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import field_validator

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.detection.batch import evaluate_rule_snapshot
from fraud_buster.detection.contracts import BatchEvaluation, Hash, StrictContract
from fraud_buster.evidence.contracts import BundleManifest, EvidenceContext
from fraud_buster.evidence.verify import recompute
from fraud_buster.evidence.bundles import verify_feature_reconciliation, verify_original_inputs
from fraud_buster.features.monthly import artifact_path, validate_count_inputs
from fraud_buster.runtime.build_context import assert_attempt_owner
from fraud_buster.storage.artifacts import ArtifactManifest, commit_artifact, verify_artifact


class PublicationPayload(StrictContract):
    contract_version: int
    snapshot_id: Hash
    fingerprint: Hash
    run_id: str
    analysis_artifact: ArtifactManifest
    context: EvidenceContext
    evaluation: BatchEvaluation
    bundles: list[BundleManifest]

    @field_validator('contract_version')
    @classmethod
    def version(cls,value):
        if value!=1: raise ValueError('Unsupported publication contract')
        return value

    @field_validator('run_id')
    @classmethod
    def uuid(cls,value):
        UUID(value)
        return value


class PublicationManifest(PublicationPayload):
    manifest_hash: Hash
    manifest_artifact: ArtifactManifest


def _closed_artifact(output):
    return {key:output[key] for key in ArtifactManifest.model_fields}


def _identities(artifact,context,evaluation,bundles):
    fingerprint=canonical_id('publication_inputs',{'analysis_sha256':artifact['sha256'],
        'feature_manifest_hash':context['batch_context']['feature_manifest_hash'],
        'evaluation_id':evaluation['evaluation_id'],'bundle_ids':sorted(b['bundle_id'] for b in bundles)})
    return fingerprint,canonical_id('published_snapshot',{'fingerprint':fingerprint})


def _freeze(payload,root,build,name):
    encoded=canonical_json(payload)
    with tempfile.TemporaryDirectory(prefix='.publication-',dir=build) as folder:
        path=Path(folder)/name; path.write_bytes(encoded)
        return commit_artifact(path,root,hashlib.sha256(encoded).hexdigest())


def _validate_outputs(data):
    context=data['context']; batch=context['batch_context']; run=batch['feature_context']
    assert_attempt_owner(run)
    inputs,resolved_run,typed=validate_count_inputs(context['count_input'],run)
    if inputs['ledger']!=batch['quality_ledger'] or inputs['capability']!=batch['capability']:
        raise IntegrityFailure('Publication qualification differs from its pinned assessment')
    verify_original_inputs(context,resolved_run,typed)
    evaluation=evaluate_rule_snapshot(context['feature_manifest'],batch)
    if evaluation['outcome']=='failed' or evaluation['provenance'] is None or evaluation!=data['evaluation']:
        raise IntegrityFailure('Publication evaluation differs from the pinned feature assessment')
    verify_feature_reconciliation(context,typed)
    bundles=data['bundles']; candidates=evaluation['candidates']
    by_signal={b['signal_id']:b for b in bundles}
    if len(by_signal)!=len(bundles) or set(by_signal)!={c['signal_id'] for c in candidates}:
        raise IntegrityFailure('Every candidate requires exactly one evidence bundle')
    for candidate in candidates:
        bundle=by_signal[candidate['signal_id']]
        if bundle['candidate']!=candidate or bundle['feature_snapshot_id']!=run['snapshot_id']:
            raise IntegrityFailure('Published signal differs from its frozen evidence')
        recompute(bundle)
    artifact=data['analysis_artifact']
    if not verify_artifact(artifact):
        raise IntegrityFailure('Closed analysis artifact is unavailable')
    expected={c['signal_id']:(by_signal[c['signal_id']]['bundle_id'],c) for c in candidates}
    try:
        with duckdb.connect(str(artifact_path(artifact)),read_only=True) as reader:
            rows=reader.execute('SELECT signal_id,bundle_id,payload_json FROM signal_index').fetchall()
            evaluations=reader.execute('SELECT evaluation_id,payload_json FROM evaluation_index').fetchall()
        observed={key:(bundle,json.loads(payload)) for key,bundle,payload in rows}
        if len(observed)!=len(rows) or observed!=expected or evaluations!=[(evaluation['evaluation_id'],canonical_json(evaluation).decode())]:
            raise IntegrityFailure('Closed analytical index differs from verified publication records')
    except (duckdb.Error,ValueError,OSError) as exc:
        raise IntegrityFailure('Closed analysis artifact cannot be verified') from exc
    fingerprint,snapshot=_identities(artifact,context,evaluation,bundles)
    if data['fingerprint']!=fingerprint or data['snapshot_id']!=snapshot:
        raise IntegrityFailure('Snapshot identity differs from its completed outputs')


def prepare_snapshot(analysis_artifact: dict[str,object],context: dict[str,object],
                     bundles: list[dict[str,object]],run_id: str) -> dict[str,object]:
    """Close callers' DuckDB writers first; freeze the completion manifest last."""
    resolved=EvidenceContext.model_validate(context).model_dump()
    run=resolved['batch_context']['feature_context']
    assert_attempt_owner(run)
    # Standalone private scratch is not a semantic or retention dependency.
    if not run['owned_attempt']: run['build_root']=run['artifact_root']
    evaluation=evaluate_rule_snapshot(resolved['feature_manifest'],resolved['batch_context'])
    fingerprint,snapshot=_identities(analysis_artifact,resolved,evaluation,bundles)
    payload=PublicationPayload.model_validate({'contract_version':1,'snapshot_id':snapshot,'fingerprint':fingerprint,
        'run_id':run_id,'analysis_artifact':analysis_artifact,'context':resolved,'evaluation':evaluation,
        'bundles':sorted(bundles,key=lambda b:b['signal_id'])}).model_dump()
    _validate_outputs(payload)
    root=Path(resolved['artifact_root']); build=Path(resolved['build_root'])
    artifact=_freeze(payload,root,build,'completion.json')
    return json.loads(canonical_json(payload | {'manifest_hash':canonical_id('publication_manifest',payload),'manifest_artifact':artifact}))


def _register_artifact(cursor,artifact,format):
    if not verify_artifact(artifact): raise IntegrityFailure('Publication artifact is inaccessible or corrupt')
    identity=canonical_id('artifact',{'content_hash':artifact['sha256']})
    cursor.execute("""INSERT INTO artifact(artifact_id,content_hash,uri,bytes,format,completion_state)
        VALUES (%s,%s,%s,%s,%s,'complete') ON CONFLICT DO NOTHING""",
        (identity,artifact['sha256'],artifact['uri'],artifact['bytes'],format))
    cursor.execute('SELECT * FROM artifact WHERE artifact_id=%s FOR SHARE',(identity,))
    existing=cursor.fetchone()
    if existing is None or existing['content_hash']!=artifact['sha256'] or existing['uri']!=artifact['uri'] or existing['bytes']!=artifact['bytes'] or existing['completion_state']!='complete':
        raise IntegrityFailure('Artifact identity conflicts with immutable catalog provenance')
    return identity


def _check_existing(cursor,table,key,value,payload_hash,payload):
    from psycopg import sql
    cursor.execute(sql.SQL('SELECT payload_hash,payload FROM {} WHERE {}=%s').format(sql.Identifier(table),sql.Identifier(key)),(value,))
    row=cursor.fetchone()
    if row is None or row['payload_hash']!=payload_hash or row['payload']!=payload:
        raise IntegrityFailure('Immutable publication identity conflicts with existing payload')


def publish_snapshot(connection,manifest: dict[str,object],channel: str | None,
                     expected_generation: int | None) -> dict[str,object]:
    """Nested transaction preserves caller rollback; stale activation stays ready."""
    if (channel is None and expected_generation is not None) or (channel is not None and
        (not isinstance(channel,str) or not channel.strip() or channel!=channel.strip() or type(expected_generation) is not int or expected_generation<0)):
        raise ValueError('Channel activation requires an explicit nonnegative generation')
    model=PublicationManifest.model_validate(manifest); data=model.model_dump()
    payload=model.model_dump(exclude={'manifest_hash','manifest_artifact'})
    if data['manifest_hash']!=canonical_id('publication_manifest',payload) or not verify_artifact(data['manifest_artifact']) or artifact_path(data['manifest_artifact']).read_bytes()!=canonical_json(payload):
        raise IntegrityFailure('Publication completion manifest failed verification')
    _validate_outputs(payload)
    context=data['context']; evaluation=data['evaluation']; snapshot=data['snapshot_id']
    root=Path(context['artifact_root']); build=Path(context['build_root'])
    evaluation_artifact=_freeze(evaluation,root,build,'evaluation.json')
    summary={k:v for k,v in evaluation.items() if k not in ('units','candidates','lead_families')}
    summary['result_artifact']=evaluation_artifact
    summary_hash=canonical_id('evaluation_record',summary)
    signal_bundles={b['signal_id']:b for b in data['bundles']}
    catalog_summary={k:data[k] for k in ('snapshot_id','fingerprint','run_id','manifest_hash','manifest_artifact','analysis_artifact')}
    catalog_summary.update(feature_snapshot_id=context['batch_context']['feature_context']['snapshot_id'],
        signal_count=len(evaluation['candidates']),evaluation_id=evaluation['evaluation_id'],bundle_ids=sorted(b['bundle_id'] for b in data['bundles']))
    catalog_hash=canonical_id('snapshot_record',catalog_summary)
    snapshot_dependencies=[s['artifact'] for s in context['sources']]+[context['count_input']['facts']]
    snapshot_dependencies.extend(s['projection_origin'] for s in context['sources'] if s.get('projection_origin'))
    snapshot_dependencies.extend(_closed_artifact(o) for o in context['feature_manifest']['outputs'])
    objects=[(data['analysis_artifact'],'duckdb'),(data['manifest_artifact'],'publication_json'),
        (evaluation_artifact,'evaluation_json')]+[(a,'analysis_input') for a in snapshot_dependencies]
    for bundle in data['bundles']:
        objects.append((bundle['manifest_artifact'],'evidence_manifest_json'))
        objects.extend((f['artifact'],'evidence_payload') for f in bundle['files'])
        objects.extend((a,'evidence_payload') for a in bundle['retention_dependencies'])
    unique={}
    for artifact,format in objects:
        digest=artifact['sha256']
        if digest in unique and unique[digest][0]!=artifact:
            raise IntegrityFailure('One content identity has inconsistent artifact locations')
        unique.setdefault(digest,(artifact,format))
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        # Global content order prevents lock inversions between concurrent releases.
        registered={digest:_register_artifact(cursor,artifact,format)
            for digest,(artifact,format) in sorted(unique.items())}
        analysis_id=registered[data['analysis_artifact']['sha256']]
        completion_id=registered[data['manifest_artifact']['sha256']]
        evaluation_artifact_id=registered[evaluation_artifact['sha256']]
        # Whole-snapshot lock orders racing idempotent publishers before row inserts.
        cursor.execute('SELECT pg_advisory_xact_lock(%s)',(int(snapshot[:15],16),))
        cursor.execute('SELECT manifest_hash,state FROM snapshot WHERE snapshot_id=%s FOR UPDATE',(snapshot,))
        existing=cursor.fetchone(); reused=existing is not None
        if existing is not None and (existing['manifest_hash']!=data['manifest_hash'] or existing['state']!='ready'):
            raise IntegrityFailure('Snapshot identity conflicts with existing immutable release')
        cursor.execute("""INSERT INTO pipeline_run(run_id,fingerprint,attempt,resolved_inputs,stage,status,completed_at)
            VALUES (%s,%s,1,%s,'published','complete',now()) ON CONFLICT DO NOTHING""",
            (data['run_id'],data['fingerprint'],Jsonb({'snapshot_id':snapshot,'manifest_hash':data['manifest_hash']})))
        cursor.execute('SELECT fingerprint,resolved_inputs FROM pipeline_run WHERE run_id=%s FOR SHARE',(data['run_id'],))
        stored_run=cursor.fetchone()
        if stored_run is None or stored_run['fingerprint']!=data['fingerprint'] or stored_run['resolved_inputs']!={'snapshot_id':snapshot,'manifest_hash':data['manifest_hash']}:
            raise IntegrityFailure('Publication run conflicts with prior resolved inputs')
        if not reused:
            cursor.execute("INSERT INTO snapshot(snapshot_id,fingerprint,manifest_hash,artifact_id,state) VALUES (%s,%s,%s,%s,'building')",
                (snapshot,data['fingerprint'],data['manifest_hash'],analysis_id))
        for bundle in data['bundles']:
            artifact_id=registered[bundle['manifest_artifact']['sha256']]
            record_hash=canonical_id('evidence_record',bundle)
            cursor.execute("""INSERT INTO evidence_bundle(bundle_id,manifest_hash,artifact_id,source_snapshot_id,signal_id,payload_hash,payload)
                VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (bundle['bundle_id'],bundle['bundle_id'],artifact_id,bundle['feature_snapshot_id'],bundle['signal_id'],record_hash,Jsonb(bundle)))
            _check_existing(cursor,'evidence_bundle','bundle_id',bundle['bundle_id'],record_hash,bundle)
            artifacts=[f['artifact'] for f in bundle['files']]+bundle['retention_dependencies']
            for artifact in artifacts:
                retained=registered[artifact['sha256']]
                cursor.execute('INSERT INTO artifact_dependency(bundle_id,artifact_id) VALUES (%s,%s) ON CONFLICT DO NOTHING',(bundle['bundle_id'],retained))
        # Clean snapshots still retain their original, typed and feature inputs.
        for artifact in snapshot_dependencies:
            dependency_id=registered[artifact['sha256']]
            cursor.execute('INSERT INTO snapshot_dependency(snapshot_id,artifact_id) VALUES (%s,%s) ON CONFLICT DO NOTHING',(snapshot,dependency_id))
        provenance=evaluation['provenance']; counts=evaluation['counts']
        cursor.execute("""INSERT INTO rule_evaluation(snapshot_id,evaluation_id,run_id,rule_hash,config_hash,scope_hash,
            feature_snapshot_id,outcome,enumerated,triggered,nontriggered,not_evaluable,artifact_id,payload_hash,payload)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (snapshot,evaluation['evaluation_id'],data['run_id'],provenance['rule_hash'],provenance['config_hash'],canonical_id('evaluation_scope',provenance['scope']),
             provenance['feature_snapshot_id'],evaluation['outcome'],*([None]*4 if counts is None else [counts[k] for k in ('enumerated','triggered','nontriggered','not_evaluable')]),
             evaluation_artifact_id,summary_hash,Jsonb(summary)))
        cursor.execute('SELECT payload_hash,payload FROM rule_evaluation WHERE snapshot_id=%s AND evaluation_id=%s',(snapshot,evaluation['evaluation_id']))
        row=cursor.fetchone()
        if row is None or row['payload_hash']!=summary_hash or row['payload']!=summary: raise IntegrityFailure('Evaluation identity conflicts with existing assessment')
        for rank,candidate in enumerate(evaluation['candidates'],1):
            bundle=signal_bundles[candidate['signal_id']]; subject=candidate['subject']
            record_hash=canonical_id('published_signal',{'candidate':candidate,'bundle_id':bundle['bundle_id']})
            cursor.execute("""INSERT INTO signal(signal_id,snapshot_id,evidence_bundle_id,feature_snapshot_id,family_id,rule_hash,config_hash,subject_npi,role,program,payload_hash,payload)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (candidate['signal_id'],snapshot,bundle['bundle_id'],candidate['feature_snapshot_id'],candidate['lead_family_id'],candidate['rule_hash'],candidate['config_hash'],
                 subject['npi'],subject['role'],subject['program'],record_hash,Jsonb(candidate)))
            _check_existing(cursor,'signal','signal_id',candidate['signal_id'],record_hash,candidate)
            cursor.execute('INSERT INTO snapshot_signal(snapshot_id,signal_id,priority_rank) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',(snapshot,candidate['signal_id'],rank))
        cursor.execute('INSERT INTO snapshot_manifest(snapshot_id,artifact_id,payload_hash,payload) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING',(snapshot,completion_id,catalog_hash,Jsonb(catalog_summary)))
        _check_existing(cursor,'snapshot_manifest','snapshot_id',snapshot,catalog_hash,catalog_summary)
        # Fence and reverify the completion objects immediately before readiness.
        assert_attempt_owner(context['batch_context']['feature_context'])
        if not verify_artifact(data['analysis_artifact']) or not verify_artifact(data['manifest_artifact']):
            raise IntegrityFailure('Completed output changed before readiness')
        if not reused: cursor.execute("UPDATE snapshot SET state='ready' WHERE snapshot_id=%s",(snapshot,))
        activated=False; generation=None
        if channel is not None:
            if expected_generation==0:
                cursor.execute('INSERT INTO snapshot_channel(channel_name,snapshot_id,generation) VALUES (%s,%s,1) ON CONFLICT DO NOTHING RETURNING generation',(channel,snapshot))
            else:
                cursor.execute('UPDATE snapshot_channel SET snapshot_id=%s,generation=generation+1 WHERE channel_name=%s AND generation=%s RETURNING generation',(snapshot,channel,expected_generation))
            row=cursor.fetchone(); activated=row is not None
            cursor.execute('SELECT generation FROM snapshot_channel WHERE channel_name=%s',(channel,)); current=cursor.fetchone()
            generation=None if current is None else current['generation']
    return {'snapshot_id':snapshot,'state':'ready','manifest_hash':data['manifest_hash'],'signal_count':len(evaluation['candidates']),
        'channel':channel,'activated':activated,'generation':generation,'reused':reused}
