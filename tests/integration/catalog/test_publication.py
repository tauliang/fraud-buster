"""Real PostgreSQL publication, rollback, immutable evidence and pinned DuckDB readers."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

import duckdb
import psycopg
from psycopg import sql
import pytest

from fiscal_sentry.catalog.publication import prepare_snapshot, publish_snapshot
from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_json
from fiscal_sentry.detection.registry import resolve_rule
from fiscal_sentry.detection.batch import evaluate_rule_snapshot
from fiscal_sentry.evidence.bundles import package_evidence
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.storage.artifacts import commit_artifact


def build_publication(case,root,minimum_lines=100,preview_limit=1000):
    context=deepcopy(case['context'])
    context['preview_limit']=preview_limit
    context['batch_context']['rule']=resolve_rule('R001',{'implementation_commit':'c'*40,'minimum_lines':minimum_lines})
    evaluation=evaluate_rule_snapshot(context['feature_manifest'],context['batch_context'])
    bundles=[package_evidence(c,context) for c in evaluation['candidates']]
    by_signal={b['signal_id']:b['bundle_id'] for b in bundles}
    staged=root/'analysis.duckdb'
    with duckdb.connect(str(staged)) as writer:
        writer.execute('CREATE TABLE signal_index(signal_id VARCHAR, bundle_id VARCHAR, payload_json VARCHAR)')
        writer.execute('CREATE TABLE evaluation_index(evaluation_id VARCHAR, payload_json VARCHAR)')
        for candidate in evaluation['candidates']:
            writer.execute('INSERT INTO signal_index VALUES (?,?,?)',
                [candidate['signal_id'],by_signal[candidate['signal_id']],canonical_json(candidate).decode()])
        writer.execute('INSERT INTO evaluation_index VALUES (?,?)',[evaluation['evaluation_id'],canonical_json(evaluation).decode()])
    artifact=commit_artifact(staged,Path(context['artifact_root']),hashlib.sha256(staged.read_bytes()).hexdigest())
    return prepare_snapshot(artifact,context,bundles,str(uuid4()))


@pytest.fixture(scope='module')
def publication(evidence_case,tmp_path_factory):
    return build_publication(evidence_case,tmp_path_factory.mktemp('publication'))


@pytest.fixture(scope='module')
def clean_publication(evidence_case,tmp_path_factory):
    return build_publication(evidence_case,tmp_path_factory.mktemp('clean-publication'),minimum_lines=1000)


def count_signals(db,snapshot):
    return db.execute('SELECT count(*) FROM snapshot_signal WHERE snapshot_id=%s',(snapshot,)).fetchone()[0]


def test_crash_retry_and_stale_activation(db,publication,clean_publication):
    first=publish_snapshot(db,publication,'pilot',0)
    assert first['activated'] is True and first['generation']==1
    assert count_signals(db,publication['snapshot_id'])==2
    with duckdb.connect(str(artifact_path(publication['analysis_artifact'])),read_only=True) as reader:
        old_expected=reader.execute('SELECT signal_id FROM signal_index ORDER BY signal_id').fetchall()
        second=publish_snapshot(db,clean_publication,'pilot',0)
        assert second['activated'] is False and second['state']=='ready'
        assert count_signals(db,clean_publication['snapshot_id'])==0
        assert reader.execute('SELECT signal_id FROM signal_index ORDER BY signal_id').fetchall()==old_expected
    assert db.execute("SELECT snapshot_id FROM snapshot_channel WHERE channel_name='pilot'").fetchone()[0]==publication['snapshot_id']
    activated=publish_snapshot(db,clean_publication,'pilot',1)
    assert activated['activated'] is True and activated['generation']==2
    assert count_signals(db,publication['snapshot_id'])==2


def test_repeated_execution(db,publication):
    first=publish_snapshot(db,publication,'pilot',0)
    second=publish_snapshot(db,publication,'pilot',0)
    assert first['snapshot_id']==second['snapshot_id']
    assert second['reused'] is True and second['activated'] is False
    assert count_signals(db,publication['snapshot_id'])==2
    for table,want in [('signal',2),('evidence_bundle',2),('rule_evaluation',1),('snapshot',1)]:
        assert db.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()[0]==want


def test_changed_input_version(db,publication,clean_publication):
    assert publication['snapshot_id']!=clean_publication['snapshot_id']
    publish_snapshot(db,publication,None,None); publish_snapshot(db,clean_publication,None,None)
    assert db.execute('SELECT count(*) FROM snapshot WHERE state=\'ready\'').fetchone()[0]==2
    assert count_signals(db,publication['snapshot_id'])==2
    assert count_signals(db,clean_publication['snapshot_id'])==0


def test_partial_failure_is_visible(db,publication,clean_publication):
    publish_snapshot(db,clean_publication,'pilot',0)
    db.execute("""CREATE FUNCTION fail_signal_insert() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'injected database failure'; END $$""")
    db.execute('CREATE TRIGGER injected BEFORE INSERT ON signal FOR EACH ROW EXECUTE FUNCTION fail_signal_insert()')
    with pytest.raises(psycopg.errors.RaiseException): publish_snapshot(db,publication,'pilot',1)
    assert db.execute('SELECT count(*) FROM snapshot WHERE snapshot_id=%s',(publication['snapshot_id'],)).fetchone()[0]==0
    assert db.execute('SELECT count(*) FROM evidence_bundle').fetchone()[0]==0
    assert db.execute("SELECT snapshot_id,generation FROM snapshot_channel WHERE channel_name='pilot'").fetchone()==(clean_publication['snapshot_id'],1)
    db.execute('DROP TRIGGER injected ON signal')
    assert publish_snapshot(db,publication,'pilot',1)['activated'] is True
    assert count_signals(db,publication['snapshot_id'])==2


def test_missing_evidence_fails_before_registration(db,publication):
    changed=deepcopy(publication); changed['bundles'][0]['files'][0]['artifact']['sha256']='f'*64
    with pytest.raises((IntegrityFailure,ValueError)): publish_snapshot(db,changed,'pilot',0)
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==0
    assert db.execute('SELECT count(*) FROM snapshot_channel').fetchone()[0]==0


@pytest.mark.parametrize('channel,generation',[('pilot',None),('pilot',True),('pilot',-1),('',0),(None,0)])
def test_invalid_activation_precondition(db,publication,channel,generation):
    with pytest.raises(ValueError): publish_snapshot(db,publication,channel,generation)
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==0


@pytest.mark.parametrize('table',['signal','evidence_bundle','rule_evaluation','snapshot_signal','artifact_dependency','snapshot_manifest'])
def test_published_payloads_are_immutable_in_database(db,publication,table):
    publish_snapshot(db,publication,None,None)
    with pytest.raises(psycopg.errors.CheckViolation):
        with db.transaction(): db.execute(sql.SQL('DELETE FROM {}').format(sql.Identifier(table)))


def test_outer_transaction_owns_rollback(db,publication):
    with pytest.raises(RuntimeError):
        with db.transaction():
            publish_snapshot(db,publication,'pilot',0)
            raise RuntimeError('caller rollback')
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==0
    assert db.execute('SELECT count(*) FROM signal').fetchone()[0]==0


def test_old_duckdb_reader_runs_during_activation(db,publication,clean_publication):
    publish_snapshot(db,publication,'pilot',0)
    stop=Event(); started=Event(); observations=[]; errors=[]
    def read_old():
        try:
            with duckdb.connect(str(artifact_path(publication['analysis_artifact'])),read_only=True) as reader:
                started.set()
                while not stop.is_set():
                    observations.append(reader.execute('SELECT count(*) FROM signal_index').fetchone()[0])
                    stop.wait(.01)
        except Exception as exc: errors.append(exc); started.set()
    thread=Thread(target=read_old); thread.start(); assert started.wait(5)
    try: assert publish_snapshot(db,clean_publication,'pilot',1)['activated'] is True
    finally: stop.set(); thread.join(5)
    assert observations and set(observations)=={2} and not errors and not thread.is_alive()


def test_stored_evaluation_and_retention_are_complete(db,publication):
    result=publish_snapshot(db,publication,None,None)
    assert result['state']=='ready'
    summary=db.execute('SELECT payload FROM rule_evaluation').fetchone()[0]
    assert summary['counts']=={'enumerated':10,'triggered':2,'nontriggered':0,'not_evaluable':8}
    assert 'units' not in summary and 'candidates' not in summary
    assert db.execute('SELECT count(*) FROM artifact_dependency').fetchone()[0]>=8
    assert db.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema=current_schema() AND table_name='review_case'").fetchone()[0]==0


def test_clean_snapshot_still_verifies_original_source_identity(clean_publication):
    context=deepcopy(clean_publication['context']); context['sources'][0]['revision_id']='f'*64
    with pytest.raises(IntegrityFailure):
        prepare_snapshot(clean_publication['analysis_artifact'],context,[],str(uuid4()))


def test_clean_snapshot_retains_source_inputs(db,clean_publication):
    publish_snapshot(db,clean_publication,None,None)
    assert db.execute('SELECT count(*) FROM snapshot_dependency WHERE snapshot_id=%s',(clean_publication['snapshot_id'],)).fetchone()[0]>=4
    with pytest.raises(psycopg.errors.CheckViolation):
        with db.transaction(): db.execute('DELETE FROM snapshot_dependency')


def test_changed_evidence_with_same_signal_id_conflicts(db,publication,evidence_case,tmp_path):
    other=build_publication(evidence_case,tmp_path,preview_limit=0)
    assert other['evaluation']['candidates'][0]['signal_id']==publication['evaluation']['candidates'][0]['signal_id']
    assert other['snapshot_id']!=publication['snapshot_id']
    publish_snapshot(db,publication,'pilot',0)
    with pytest.raises(IntegrityFailure): publish_snapshot(db,other,'pilot',1)
    assert count_signals(db,publication['snapshot_id'])==2
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==1
    assert db.execute('SELECT count(*) FROM evidence_bundle').fetchone()[0]==2


def test_run_identity_conflict_preserves_prior_record(db,publication):
    db.execute("INSERT INTO pipeline_run(run_id,fingerprint,attempt,resolved_inputs,stage,status) VALUES (%s,%s,1,'{}','fixture','queued')",
        (publication['run_id'],'f'*64))
    with pytest.raises(IntegrityFailure): publish_snapshot(db,publication,'pilot',0)
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==0


def test_closed_analytical_index_must_match_evidence(evidence_case,tmp_path):
    path=tmp_path/'wrong.duckdb'
    with duckdb.connect(str(path)) as writer:
        writer.execute('CREATE TABLE signal_index(signal_id VARCHAR,bundle_id VARCHAR,payload_json VARCHAR)')
        writer.execute('CREATE TABLE evaluation_index(evaluation_id VARCHAR,payload_json VARCHAR)')
    root=Path(evidence_case['context']['artifact_root'])
    artifact=commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest())
    bundles=[package_evidence(c,evidence_case['context']) for c in evidence_case['evaluation']['candidates']]
    with pytest.raises(IntegrityFailure): prepare_snapshot(artifact,evidence_case['context'],bundles,str(uuid4()))


def test_initial_activation_has_single_winner(db,publication,clean_publication,postgres_url):
    schema=db.execute('SELECT current_schema()').fetchone()[0]
    ready=Event(); results=[]; errors=[]
    def publish(value):
        try:
            with psycopg.connect(postgres_url,autocommit=True) as connection:
                connection.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
                ready.wait(5)
                results.append(publish_snapshot(connection,value,'racing-pilot',0))
        except Exception as exc: errors.append(exc)
    threads=[Thread(target=publish,args=(value,)) for value in (publication,clean_publication)]
    for thread in threads: thread.start()
    ready.set()
    for thread in threads: thread.join(15)
    assert not errors and all(not thread.is_alive() for thread in threads)
    assert len(results)==2 and sum(r['activated'] for r in results)==1
    assert all(r['state']=='ready' for r in results)
    assert db.execute("SELECT generation FROM snapshot_channel WHERE channel_name='racing-pilot'").fetchone()[0]==1


def test_original_counts_prevent_resealed_false_clean_result(evidence_case,tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from fiscal_sentry.contracts.identity import canonical_id
    case=deepcopy(evidence_case); context=case['context']
    output=context['feature_manifest']['outputs'][0]
    table=pq.read_table(artifact_path(output))
    false_counts=[25 if row['month'].month>=7 else row['lines'] for row in table.to_pylist()]
    table=table.set_column(table.schema.get_field_index('lines'),'lines',pa.array(false_counts,type=pa.int64()))
    path=tmp_path/'false-counts.parquet'; pq.write_table(table,path)
    output.update(commit_artifact(path,Path(output['root']),hashlib.sha256(path.read_bytes()).hexdigest()))
    context['batch_context']['feature_manifest_hash']=canonical_id('feature_manifest',context['feature_manifest'])
    # The hand-checked original counts trigger twice; manipulated features trigger zero times.
    assert len(evidence_case['evaluation']['candidates'])==2
    assert evaluate_rule_snapshot(context['feature_manifest'],context['batch_context'])['outcome']=='completed_without_signals'
    folder=tmp_path/'publication'; folder.mkdir()
    with pytest.raises(IntegrityFailure): build_publication(case,folder)
