"""Scoped exclusion intake through the ordinary case, review and export services."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
import pytest

from fraud_buster.api.app import create_app
from fraud_buster.api.catalog import CatalogReads
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.export_worker import run_export
from fraud_buster.cases.exports import download_export, request_export
from fraud_buster.cases.independent import start_independent_review, submit_independent_review
from fraud_buster.cases.service import get_case, list_events
from fraud_buster.cases.worklist import list_cases
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict
from fraud_buster.oig.origin import dispatch, intake
from independent_fixture import authority_settings

SCOPES = [dict(dataset='hcpcs', program='Medicaid', provider_role=r, cohort='fixture')
          for r in ('billing', 'servicing')]
OP = dict(sub='analyst', roles=['administrator', 'analyst'], data_scopes=SCOPES)
RUN = dict(scopes=SCOPES, release_family='test-hcpcs', run_id='f'*64, classification='synthetic')
EP = dict(tag='O06', subject_key='a'*64, start='2022-02-05', end=None,
          months=['2023-02', '2023-01'], roles=['billing', 'servicing'],
          codes=[f'D000{i}' for i in range(3)], evidence_refs=['b'*64])
SECRET = b'for-case-origin-tests-only-32-bytes'


def command(db, case, kind, *, settings=None, actor=OP, **params):
    return apply_command(db, case['case_id'], actor, dict(command_id=str(uuid4()), type=kind,
        reason='Synthetic test', expected_version=case['version'], parameters=params,
        evidence_refs=[case['oig_refs'][-1]['bundle_id']]), settings=settings)


def client(db, actor):
    app = create_app(dict(auth_mode='local', bind='127.0.0.1'), dict(
        catalog=CatalogReads(db), connection=db, cursor_secret=SECRET, development_principal=actor))
    return TestClient(app, client=('127.0.0.1', 5050))


def test_role_aware_queue_and_versioned_evidence(db):
    servicing = EP | dict(tag='O02', subject_key='2'*64, roles=['servicing'], codes=['S0001'])
    unknown = EP | dict(tag='O03', subject_key='3'*64, roles=['billing'], unknown_servicer=True,
                        months=[f'2023-0{i}' for i in range(1, 8)])
    a, b, c = dispatch(db, OP, episodes=[EP, servicing, unknown], **RUN)
    assert all(x['action']=='created' for x in [a, b, c])
    with client(db, OP) as api:
        def listing(query):
            return api.get('/v1/cases', params=query).json()['items']
        assert len(listing(dict(origin='oig'))) == 3
        assert [r['case_id'] for r in listing(dict(matched_role='billing'))] == [a['case_id'], c['case_id']]
        rows = listing(dict(code='S0001', end_month='2023-02'))
        assert len(rows) == 1 and rows[0]['oig_summary']['roles'] == ['servicing']
        assert not listing(dict(code='S0001', matched_role='billing'))
        assert not listing(dict(billing_npi='1234567890'))
        summary = listing(dict(oig_tag='O03'))[0]['oig_summary']
        assert summary['unknown_servicer'] and len(summary['months']) == 7
        data = api.get('/v1/cases/'+a['case_id']).json()
        assert data['signals'] == [] and 'provider_refs' not in data
        assert EP['subject_key'] not in json.dumps(data) and 'O06' in data['title']
        assert data['oig_refs'][0]['evidence_refs'] == EP['evidence_refs']
    new = EP | dict(evidence_refs=['c'*64])
    updated = intake(db, OP, episode=new, **(RUN | dict(run_id='1'*64)))
    assert updated['case_id']==a['case_id'] and updated['action']=='appended'
    assert intake(db, OP, episode=EP, **RUN)['action']=='reused'
    events = list_events(db, a['case_id'], OP)
    assert [len(e['result']['oig_refs']) for e in events] == [1,2]
    assert [e['evidence_refs'] for e in events] == [[a['pin']], [updated['pin']]]
    assert EP['subject_key'] not in json.dumps(events)
    assert db.execute('SELECT count(*) FROM oig_pin').fetchone()[0] == 4
    with pytest.raises(psycopg.IntegrityError):
        db.execute('DELETE FROM oig_pin')


def test_concurrent_deduplication_and_protected_case(db):
    path = db.execute('SHOW search_path').fetchone()[0]
    barrier = Barrier(2)

    def insert(index):
        with psycopg.connect(db.info.dsn, autocommit=True) as other:
            other.execute("SELECT set_config('search_path',%s,false)", (path,))
            barrier.wait(timeout=10)
            return intake(other, OP, episode=EP | dict(roles=EP['roles'][::(-1)**index]), **RUN)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(insert, range(2))
    assert {a['action'], b['action']} == {'created','reused'} and a['case_id']==b['case_id']
    for table in ('review_case','oig_episode','oig_pin','review_event'):
        assert db.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone() == (1,)
    claimed = command(db, get_case(db, a['case_id'], OP), 'claim')
    with pytest.raises(IdempotencyConflict):
        command(db, claimed, 'attach_signal', signal_id='9'*64)
    assert intake(db, OP, episode=EP, **RUN)['action']=='reused'
    for _ in range(2):
        held = intake(db, OP, episode=EP | dict(evidence_refs=['8'*64]), **RUN)
        assert held['reason']=='protected_review' and held['action']=='exception'
    assert db.execute('SELECT count(*) FROM oig_exception').fetchone()==(1,)
    assert get_case(db, a['case_id'], OP) == claimed


def test_distinct_grants_episodes_and_ambiguous_inputs(db):
    first = EP | dict(end='2023-02-28')
    second = EP | dict(start='2023-04-01', months=['2023-05'])
    prev = intake(db, OP, episode=first, **RUN)
    next_case = intake(db, OP, episode=second, **RUN)
    assert next_case['case_id'] != prev['case_id']
    assert intake(db, OP, episode=EP, **RUN)['reason'] == 'multiple_episodes'
    for change in (dict(ambiguous=True), dict(subject_key='b'*64), dict(tag='O15')):
        assert intake(db, OP, episode=second | change, **RUN)['reason']=='ambiguous_identity'
    for key, value in [('program','Medicare'), ('cohort','separate')]:
        other = [s | {key:value} for s in SCOPES]
        result = intake(db, OP | dict(data_scopes=other), episode=first, **(RUN | dict(scopes=other)))
        assert result['action']=='created' and result['case_id']!=prev['case_id']
    assert list_cases(db, OP, secret=SECRET)['total']==2


def test_export_and_complete_revocation_hide_existence(db, tmp_path):
    row = intake(db, OP, episode=EP, **RUN)
    cid = row['case_id']
    jid = request_export(db, cid, OP, 1)['job_id']
    assert run_export(db, jid, tmp_path)['state']=='complete'
    body = download_export(db, jid, OP)
    assert EP['subject_key'].encode() not in body and row['pin'].encode() in body
    revoked = OP | dict(data_scopes=SCOPES[:1])
    with pytest.raises(Forbidden):
        intake(db, revoked, episode=EP, **RUN)
    with pytest.raises(Forbidden):
        intake(db, OP | dict(roles=['analyst']), episode=EP, **RUN)
    with client(db, revoked) as api:
        assert api.get('/v1/cases?oig_tag=O06').json()['total']==0
        for path in ('/cases/{}', '/cases/{}/events', '/cases/{}/automation',
                     '/cases/{}/independent-reviews', '/exports/{}', '/exports/{}/download'):
            real = api.get('/v1'+path.format(jid if 'exports' in path else cid))
            absent = api.get('/v1'+path.format(uuid4()))
            assert real.status_code==absent.status_code==404
            assert real.json()['message']==absent.json()['message']
        denied = api.post(f'/v1/cases/{cid}/exports', json={'expected_version':99})
        assert denied.status_code==404


@pytest.mark.parametrize('change', [
    dict(tag='1234567890'), dict(months=['2023-13']), dict(start='2023-02-30'),
    dict(roles=['prescribing']), dict(end='2021-01-01'), dict(codes=[]), dict(subject_key=''),
    dict(evidence_refs=[]), dict(extra='unknown')])
def test_malformed_evidence_is_rejected_before_insertion(db, change):
    with pytest.raises(ValueError):
        intake(db, OP, episode=EP | change, **RUN)
    assert db.execute('SELECT count(*) FROM review_case').fetchone()==(0,)


def test_grants_are_explicit(db):
    for scopes in ([], SCOPES[:1], [SCOPES[0],SCOPES[1]|dict(program='other')]):
        with pytest.raises(ValueError):
            intake(db, OP, episode=EP, **(RUN | dict(scopes=scopes)))


def test_qualification_is_bound_to_oig_material(db, tmp_path):
    settings = authority_settings(dict(auth_mode='oidc',oidc_issuer='synthetic'), tmp_path/'registry')
    item = intake(db, OP, episode=EP, **RUN)
    cid = item['case_id']
    case = get_case(db, cid, OP)
    for kind in ('claim', 'triage', 'start_review'):
        case = command(db, case, kind)
    with pytest.raises(Forbidden):
        command(db, case, 'request_external_readiness', settings=settings, conclusion='Eligibility check')
    ack = start_independent_review(db, cid, OP, dict(command_id=str(uuid4()),
        expected_version=case['version'], reviewers=['r2', 'r3']), settings=settings)
    assert db.execute('SELECT material FROM independent_round').fetchone()[0]['oig_refs']==case['oig_refs']
    for reviewer in ['r2', 'r3']:
        case = get_case(db, cid, OP)
        submit_independent_review(db, cid, ack['round_id'], OP | dict(sub=reviewer, roles=['reviewer']),
            dict(command_id=str(uuid4()), expected_version=case['version'], outcome='explained',
                 rationale='Synthetic correction', evidence_refs=[item['pin']]), settings=settings)
    requested = command(db, get_case(db, cid, OP), 'request_external_readiness',
                        settings=settings, conclusion='Eligibility check')
    assert requested['readiness']['independent_review']['round_id']==ack['round_id']


def test_upgrade_rolls_back_atomically_and_preserves_existing_payload(db):
    # Nested schema simulates an existing catalog with migration 029 already applied.
    with db.transaction(force_rollback=True):
        db.execute('CREATE SCHEMA upgrade_oig')
        db.execute('SET LOCAL search_path TO upgrade_oig')
        for file in sorted(Path('migrations').glob('0[0-2][0-9]_*.sql')):
            db.execute(file.read_text())
        cid = str(uuid4())
        legacy = dict(signals=[dict(scope=SCOPES[0])])
        db.execute("""INSERT INTO review_case(case_id,principal_id,idempotency_key,body_hash,
                    original_response,state,assignee,version,payload)
                    VALUES(%s,'old','legacy',%s,%s,'open','old',1,%s)""",
                    (cid, 'f'*64, Jsonb(legacy), Jsonb(legacy)))
        migration = Path('migrations/030_oig_origin.sql').read_text()
        with db.transaction(force_rollback=True):
            db.execute(migration)
            assert intake(db, OP, episode=EP, **RUN)['action']=='created'
        assert db.execute("SELECT to_regclass('oig_episode')").fetchone()==(None,)
        db.execute(migration)
        assert db.execute('SELECT payload,case_worklist_scopes(payload) FROM review_case').fetchall()==[(legacy,SCOPES[:1])]
        assert intake(db, OP, episode=EP, **RUN)['action']=='created'


def test_dispatch_reuses_handoff_and_requires_all_role_grants(db, tmp_path):
    from fraud_buster.automation.routing import inbox

    settings = authority_settings(dict(auth_mode='oidc',oidc_issuer='synthetic'), tmp_path/'registry')
    roster = [dict(sub=sub, roles=['reviewer'], data_scopes=SCOPES, programs=['Medicaid'],
                   capacity=2, available=True, conflicts=[]) for sub in ('r1','r2','r3')]
    roster[0]['data_scopes'] = SCOPES[:1]
    settings['routing_policy'] = dict(enabled=True, revision='v1', supervisor='r3', roster=roster)
    a,b = dispatch(db, OP, episodes=[EP, EP], settings=settings, **RUN)
    assert [x['routing']['status'] for x in (a,b)]==['assigned','existing']
    assert a['routing']['owner']==b['routing']['owner']=='r2'
    assert not inbox(db, roster[0], settings=settings)
    [task] = inbox(db, roster[1], settings=settings)
    assert task['evidence_refs']==[a['pin']]
    assert db.execute('SELECT count(*) FROM review_task').fetchone()==(1,)
