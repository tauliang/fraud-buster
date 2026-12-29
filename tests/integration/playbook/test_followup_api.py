"""Use real PostgreSQL, authenticated HTTP and frozen provider review records."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from api_fixture import api_clean, api_env, api_publication, signing_key
from independent_fixture import authority_settings, qualified
from provider_fixture import provider_input

from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.independent import independent_review_view
from fraud_buster.cases.provider_cases import create_provider_case, register_provider_dossier
from fraud_buster.cases.service import get_case
from fraud_buster.evidence.provider import build_provider_dossier


@pytest.fixture
def exercise(api_env, provider_input, tmp_path, request):
    e = api_env
    s = e['settings']
    s.update(authority_settings(s, tmp_path / 'authority.json'))
    s['provider_source_roots'] = [provider_input['source']['root']]
    bundle = build_provider_dossier(**(provider_input | {'artifact_root': s['artifact_root']}))
    actor = dict(sub='fictional-analyst', roles=['analyst'], data_scopes=[provider_input['scope']])
    register_provider_dossier(e['db'], actor, bundle, s)
    case = create_provider_case(
        e['db'], actor, 'exercise', dict(dossier_id=bundle['dossier_id'], title='Test case')
    )
    for kind in ['triage', 'start_review']:
        case = apply_command(
            e['db'],
            case['case_id'],
            actor,
            dict(
                command_id=str(uuid4()),
                type=kind,
                expected_version=case['version'],
                reason='Synthetic workflow check',
                evidence_refs=[],
                parameters={},
            ),
            settings=s,
        )
    for question in getattr(request, 'param', []):
        case = apply_command(
            e['db'],
            case['case_id'],
            actor,
            dict(
                command_id=str(uuid4()),
                type='create_evidence_request',
                expected_version=case['version'],
                reason='Synthetic records request',
                evidence_refs=[],
                parameters=dict(question=question, records='Original ledger', owner='analyst'),
            ),
            settings=s,
        )
    case = qualified(e['db'], case, actor, s)
    rid = case['independent_review']['round_id']
    path = '/v1/cases/' + case['case_id'] + '/independent-reviews/' + rid + '/followup'
    scope = {k: provider_input['scope'][k] for k in ('dataset', 'cohort', 'program', 'provider_role')}
    source = dict(
        classification='synthetic',
        case_id=case['case_id'],
        round_id=rid,
        question_id='case',
        authority='payer',
        finding_id='A:42',
        source_record='ledger:37',
        version='1',
        effective_start='2018-01-01',
        effective_end='2018-12-31',
        available_at='2019-02-01T00:00:00Z',
        scope=scope,
        outcome='unresolved',
    )
    location = tmp_path / 'approved.json'

    def publish(*findings):
        s['followup_file'] = location
        location.write_text(json.dumps(dict(contract_version=1, findings=findings)))

    return e, case, actor, path, source, publish


def test_append_correction_conflict_and_replay_without_rewriting_study(exercise):
    e, case, actor, path, source, publish = exercise
    client, db = e['client'], e['db']

    def original():
        return independent_review_view(db, case['case_id'], actor, settings=e['settings'])

    frozen = original()
    first = client.get(path).json()
    assert first['approved'] == [] and first['classification'] is None
    assert datetime.fromisoformat(first['decision_at']) == datetime.fromisoformat(
        frozen['rounds'][0]['disclosed_at']
    )
    assert first['original_opinions'] == ['explained', 'explained']
    assert first['current']['missing_evidence'] == 1
    day90, day180 = first['checkpoints']
    assert day90['status'] == day180['status'] == 'pending'
    assert datetime.fromisoformat(day90['due_at']) == datetime.fromisoformat(
        first['decision_at']
    ) + timedelta(days=90)
    publish(source)
    evidence_id = client.get(path).json()['approved'][0]['evidence_id']
    payload = dict(evidence_id=evidence_id, expected_version=case['version'])
    assert client.post(path, json=payload | dict(actor='r2')).status_code == 400
    assert client.post(path, json=payload | dict(expected_version=1)).status_code == 412
    response = client.post(path, json=payload)
    assert response.status_code == 200 and response.headers['Cache-Control'] == 'no-store'
    linked = response.json()
    assert linked['current']['counts']['unresolved'] == 1 and linked['approved'] == []
    assert linked['history'][0]['actor'] == actor['sub'] and linked['classification'] == 'synthetic'
    assert linked['audit']['action'] == 'record'
    replay = client.post(path, json=payload).json()
    assert replay['history'] == linked['history'] and replay['audit']['action'] == 'replay'
    corrected = source | dict(
        outcome='independently_supported',
        version='2',
        supersedes='1',
        source_record='ledger:38',
        available_at='2019-03-01T00:00:00Z',
    )
    publish(source, source | dict(source_record='reprint'), corrected)

    def admit():
        choices = client.get(path).json()['approved']
        assert len(choices) == 1
        return client.post(path, json=payload | dict(evidence_id=choices[0]['evidence_id'])).json()

    second = admit()
    assert second['history'][0] == linked['history'][0] and second['history'][1]['supersedes'] == '1'
    assert second['current']['counts']['independently_supported'] == 1
    publish(
        source
        | dict(
            finding_id='B:20', authority='independent_audit', source_record='audit:17', outcome='data_defect'
        )
    )
    third = admit()
    assert third['current']['items'][0]['conflict']
    assert third['current']['counts']['unresolved'] == 1 and third['current']['denominator'] == 1
    export = client.get(path + '/export')
    assert 'attachment' in export.headers['Content-Disposition']
    report = export.json()
    assert report['history'] == third['history'] and 'approved' not in report
    audit = report['audit']
    assert audit['action'] == 'export'
    assert db.execute(
        'SELECT actor,snapshot_hash FROM followup_access WHERE audit_id=%s', (audit['audit_id'],)
    ).fetchone() == (actor['sub'], audit['snapshot_hash'])
    assert frozen == original() and case == get_case(db, case['case_id'], actor)
    with pytest.raises(psycopg.Error), db.transaction():
        db.execute('DELETE FROM followup_evidence')
    with pytest.raises(psycopg.Error), db.transaction():
        db.execute("UPDATE followup_access SET actor='changed'")


def test_scope_rechecked_on_read_export_and_replay(exercise):
    e, case, actor, path, source, publish = exercise
    client = e['client']
    sensitive = source['scope'] | dict(dataset='restricted')
    publish(source | dict(scope=sensitive))
    assert client.get(path).json()['approved'] == []
    original = client.headers['Authorization']
    client.headers['Authorization'] = 'Bearer ' + e['token'](data_scopes=[source['scope'], sensitive])
    payload = dict(
        evidence_id=client.get(path).json()['approved'][0]['evidence_id'], expected_version=case['version']
    )
    assert client.post(path, json=payload).status_code == 200
    for header in [
        original,
        'Bearer ' + e['token'](data_scopes=[]),
        'Bearer ' + e['token'](roles=['administrator'], data_scopes=[source['scope'], sensitive]),
        'Bearer ' + e['token'](sub='unknown', data_scopes=[source['scope'], sensitive]),
    ]:
        client.headers['Authorization'] = header
        assert client.get(path).status_code == 403
        assert client.get(path + '/export').status_code == 403
        assert client.post(path, json=payload).status_code == 403
    client.headers.clear()
    assert client.get(path).status_code == 401


def test_invalid_future_mismatched_and_revoked_approvals(exercise):
    e, case, actor, path, source, publish = exercise
    client = e['client']
    assert client.get(path.replace(source['round_id'], str(uuid4()))).status_code == 403
    publish(source)
    payload = dict(
        evidence_id=client.get(path).json()['approved'][0]['evidence_id'], expected_version=case['version']
    )
    client.headers['Authorization'] = 'Bearer ' + e['token'](sub='r2', roles=['reviewer'])
    assert client.post(path, json=payload).status_code == 403
    client.headers['Authorization'] = 'Bearer ' + e['token']()
    publish(
        source | dict(available_at=(datetime.now(UTC) + timedelta(days=1)).isoformat()),
        source | dict(question_id='unknown'),
        source | dict(case_id=str(uuid4())),
        source | dict(classification='investigator'),
        source | dict(version='2', supersedes='1'),
    )
    assert client.get(path).json()['approved'] == []
    assert client.post(path, json=payload).status_code == 403
    publish(source | dict(authority='AI'))
    assert client.get(path).json()['catalog_status'] == 'unavailable'
    assert client.post(path, json=payload).status_code == 403


@pytest.mark.parametrize('exercise', [['Was this reversed?', 'Who paid?']], indirect=True)
def test_frozen_request_denominator_and_export_budget(exercise):
    e, case, actor, path, source, publish = exercise
    client = e['client']
    q1, q2 = case['evidence_requests']
    publish(source, source | dict(question_id=q1['request_id'], outcome='explained'))
    pending = client.get(path).json()
    assert len(pending['approved']) == 1 and pending['current']['denominator'] == 2
    record = dict(evidence_id=pending['approved'][0]['evidence_id'], expected_version=case['version'])
    result = client.post(path, json=record).json()
    for snapshot in [result['current'], *result['checkpoints']]:
        assert snapshot['missing_evidence'] == 1 and snapshot['counts']['explained'] == 1
        assert snapshot['items'][0]['question'] == q1['question']
        assert snapshot['items'][1]['question_id'] == q2['request_id']
    e['settings']['case_export_limit_bytes'] = 128
    assert client.get(path + '/export').status_code == 429
    assert client.get(path).status_code == 200
