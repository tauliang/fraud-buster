"""The isolated control goes from a real Parquet window through OIDC and PostgreSQL."""

from copy import deepcopy
import json
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from api_fixture import api_clean, api_env, api_publication, signing_key
from independent_fixture import authority_settings

from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.service import list_events
from fraud_buster.cases.exports import request_export, download_export
from fraud_buster.cases.export_worker import run_export
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.curation.common import npi
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.evidence.provider import verify_provider_dossier
from fraud_buster.investigations.curation import qualify_population
from fraud_buster.investigations.references import qualify_references
from fraud_buster.investigations.features import build_investigation_features
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.io import store
from fraud_buster.storage.mounts import artifact_path
from fraud_buster.playbook.review import freeze_workload
from fraud_buster.playbook.review_packets import admit_observation
from fraud_buster.playbook.review_metrics import report_workload


@pytest.fixture
def plan(investigation_env):
    e = investigation_env
    valid = [str(i) for i in range(1000000000, 1000000700) if npi(str(i))[1] == 'structurally_valid']
    data = [
        e['rows'][0]
        | dict(
            BILLING_PROVIDER_NPI_NUM=provider,
            CLAIM_FROM_MONTH=f'2022-{m:02}',
            TOTAL_CLAIM_LINES=120 if i < 22 and m > 6 else 20,
        )
        for i, provider in enumerate(valid)
        for m in range(1, 10)
    ]
    protocol = e['prepare'](data)
    settings = e['settings']
    q = qualify_population(protocol, settings)
    r = qualify_references(protocol, settings)
    f = build_investigation_features(q, r, protocol, settings)
    rows = [
        row
        for source in f['payload']['feature_partitions']
        for row in pq.read_table(artifact_path(source)).to_pylist()
        if row['eligibility'] == 'evaluable'
    ]
    path = Path(settings['build_root']) / 'model.parquet'
    pq.write_table(
        pa.Table.from_pylist(
            [
                dict(
                    observation_id=x['observation_id'],
                    billing_npi=x['billing_npi'],
                    family=x['family'],
                    hcpcs=x['hcpcs'],
                    service_month=x['service_month'],
                    training_member=False,
                    anomaly_percentile=i / len(rows),
                )
                for i, x in enumerate(rows)
            ]
        ),
        path,
    )
    scores = make_manifest(
        'scores',
        protocol,
        dict(score_partitions=[store(path, settings['artifact_root'])], model_artifacts=[], selection=[]),
        dict(scored_observations=len(rows)),
        inputs=[f['manifest_id']],
    )
    args = dict(
        protocol=protocol,
        qualified=q,
        references=r,
        features=f,
        scores=scores,
        settings=settings,
        rule=resolve_rule('R001', dict(implementation_commit='a' * 40)),
        release_date='2026-02-09',
        decision_cutoff='2026-10-20',
        max_seconds=7200,
        cohort='fictional',
        synthetic=True,
    )
    return args, freeze_workload(**args)


def threshold_fixture(args, original):
    """120 lines is exactly 6× a 20-line baseline. Every original is lost."""
    import hashlib
    from fraud_buster.playbook.thresholds import Replay, Run
    from fraud_buster.playbook.comparison import compare
    from fraud_buster.playbook.threshold_study import _freeze

    cfg = args['protocol']['payload']['config']
    parts = args['features']['payload']['feature_partitions']
    paths = tuple(str(artifact_path(p)) for p in parts)
    rows = [row for path in paths for row in pq.read_table(path).to_pylist()
            if row['eligibility'] == 'evaluable' and row['minimum_scoring_lines'] >= 100]
    baseline = tuple(Run(r['billing_npi'], r['hcpcs'], (r['service_month'],), (r['observation_id'],))
                     for r in rows)
    assert len(baseline) == 22
    versions = {i: resolve_rule('R001', dict(implementation_commit=cfg['transform_commit'],
                ratio_multiplier=str(i)))['config_hash'] for i in (4, 6)}
    source = Replay(original['source']['sha256'], versions, {4: baseline, 6: ()},
                    dict(as_of=cfg['as_of'], release_date=args['release_date'],
                         feature_hash=hashlib.sha256(b''.join(bytes.fromhex(p['sha256']) for p in parts)).hexdigest()),
                    paths)
    options = dict(synthetic=True, seed=77, max_seconds=7200, queue_size=2, diagnostic_size=1,
                   minimum_entities=1, selection_date=cfg['as_of'],
                   showcase_receipt=None)
    changes = compare(source, 6, {})
    def build(**overrides):
        return _freeze(source, changes, 6, args['settings'],
                       {k: args[k] for k in ('protocol', 'features', 'qualified', 'references')},
                       **(options | overrides))
    with pytest.raises(ValueError):
        build(max_seconds=0)
    with pytest.raises(IntegrityFailure):
        build(selection_date='2020-01-01')
    study = build()
    assert study['sample_id'] != original['sample_id']
    assert len(original['observations']) == 60
    return study


@pytest.fixture
def trial(api_env, plan, tmp_path, request):
    e = api_env
    args, study = plan
    s = e['settings']
    s.update(authority_settings(s, tmp_path / 'people.json'))
    s['artifact_root'] = Path(args['settings']['artifact_root'])
    s['provider_source_roots'] = [args['settings']['raw_root']]
    actor = dict(sub='fictional-analyst', roles=['analyst'], data_scopes=[e['scope']])
    if getattr(request, 'param', None) == 'threshold':
        study = threshold_fixture(args, study)
        obs = study['draws']['lost']['parents'][0]
    else:
        obs = study['groups']['controls'][0]
    case = admit_observation(e['db'], actor, study, obs, s)
    assert case == admit_observation(e['db'], actor, study, obs, s)
    assert not case.get('signals') and not case.get('cluster_refs')
    for kind in ['triage', 'start_review']:
        case = apply_command(
            e['db'],
            case['case_id'],
            actor,
            dict(
                command_id=str(uuid4()),
                type=kind,
                expected_version=case['version'],
                reason='Synthetic exercise',
                evidence_refs=[],
                parameters={},
            ),
        )
    return e, study, obs, actor, case


@pytest.mark.parametrize('trial', ['original','threshold'], indirect=True)
def test_isolated_control_blinding_authorization_timings_and_adjudication(trial):
    e, study, obs, actor, case = trial
    packet = case['provider_refs'][0]['bundle']
    assert packet['origin'] == 'review_observation' and packet['contract_version'] == 2
    assert verify_provider_dossier(packet) and 'trigger' not in packet['calculation']
    assert not verify_provider_dossier(packet | dict(rank=1))
    assert not verify_provider_dossier(packet | dict(hypothesis='Wrong context'))
    admin = actor | dict(roles=['administrator'])

    def report():
        if study.get('kind') == 'threshold_study_v1':
            from fraud_buster.playbook.threshold_study import report as evaluate
            with pytest.raises(Forbidden):
                evaluate(e['db'], actor, study, e['settings'])
            result = evaluate(e['db'], admin, study, e['settings'])
            assert result['status'] == 'unmeasured'
            row = result['diagnostics']['lost']
            return dict(groups=dict(controls=row | dict(review_seconds=row['seconds'])))
        return report_workload(e['db'], admin, study, e['settings'])

    with pytest.raises(Forbidden):
        report_workload(e['db'], actor, study, e['settings'])
    assert report()['groups']['controls']['pending'] == 1
    base = '/v1/cases/' + case['case_id']
    reviews = base + '/independent-reviews'

    def post(sub, path, version, **options):
        auth = {'Authorization': 'Bearer ' + e['token'](sub=sub, roles=['reviewer'])}
        return e['client'].post(
            path, headers=auth, json=dict(command_id=str(uuid4()), expected_version=version, **options)
        )

    assert post('fictional-analyst', reviews, 3, reviewers=['r1', 'alias']).status_code == 403
    active = post('fictional-analyst', reviews, 3, reviewers=['r1', 'r2']).json()
    path = reviews + '/' + active['round_id']
    body = dict(outcome='explained', rationale='Secret first opinion', evidence_refs=[packet['bundle_id']])
    assert post('r1', path + '/submissions', 4, **body).status_code == 400
    body['review_seconds'] = 65
    assert post('r3', path + '/submissions', 4, **body).status_code == 403
    assert post('r1', path + '/submissions', 4, **body).status_code == 200
    job = request_export(e['db'], case['case_id'], actor, 5, settings=e['settings'])
    assert run_export(e['db'], job['job_id'], e['settings']['artifact_root'])['state'] == 'complete'
    summary = download_export(e['db'], job['job_id'], actor, summary=True).decode()
    assert 'Monthly counts and median' in summary and 'Review question' in summary
    assert 'trigger' not in summary.lower() and 'R001' not in summary
    views = [
        e['client'].get(route) for route in (base, reviews, '/v1/provider-dossiers/' + packet['dossier_id'])
    ]
    assert all(v.status_code == 200 for v in views)
    raw = json.dumps(
        [
            *[v.json() for v in views],
            summary,
            list_events(e['db'], case['case_id'], actor),
            json.loads(download_export(e['db'], job['job_id'], actor)),
        ]
    )
    assert all(
        x not in raw
        for x in (
            'Secret first opinion',
            'anomaly_percentile',
            '"rank"',
            '"controls"',
            '"borderline"',
            '"flagged"',
            '"review_seconds"',
            '"candidate_runs"',
            '"category": "lost"',
            '"cutoff"',
            '"surviving_windows"',
            'threshold_study_v1',
        )
    )
    assert report()['groups']['controls']['reviewed'] == 0
    assert post('r2', path + '/submissions', 4, **body).status_code == 412
    assert post('r2', path + '/submissions', 5, **(body | dict(outcome='data_defect'))).status_code == 200
    metrics = report()['groups']['controls']
    assert metrics['unresolved'] == 1 and metrics['review_seconds'] == 130
    assert post('r1', path + '/resolutions', 6, status='resolved', **body).status_code == 403
    assert post('r3', path + '/resolutions', 6, status='resolved', **body).status_code == 200
    result = report()
    m = result['groups']['controls']
    if study.get('kind'):
        assert m['unresolved'] == 0 and m['initial_disagreements'] == 1 and m['review_seconds'] == 195
        assert m['reviewed'] == 1 and m['supported_concerns'] == 0
        return
    assert m['unresolved'] == 0 and m['initial_agreement'] == 0 and m['review_seconds'] == 195
    assert m['reviewed'] == 1 and m['unavailable'] == 9
    assert result['status'] == 'shadow' and 'synthetic' in result['reasons']
    assert len(result['outcome_known_at'][obs]) == 3
    assert len(e['client'].get(reviews).json()['rounds'][0]['submissions']) == 2


def test_tampering_stale_evidence_and_mismatched_selection_fail_closed(trial):
    e, study, obs, actor, case = trial
    bad = deepcopy(study)
    bad['groups']['controls'].remove(obs)
    with pytest.raises(IntegrityFailure):
        admit_observation(e['db'], actor, bad, obs, e['settings'])
    with pytest.raises(ValueError):
        admit_observation(e['db'], actor, study, 'foreign observation', e['settings'])
    with pytest.raises(Forbidden):
        admit_observation(e['db'], actor | dict(data_scopes=[]), study, obs, e['settings'])
    packet = case['provider_refs'][0]['bundle']
    path = '/v1/cases/' + case['case_id'] + '/independent-reviews'
    started = e['client'].post(
        path, json=dict(command_id=str(uuid4()), reviewers=['r1', 'r2'], expected_version=3)
    )
    artifact_path(packet['row_map']).rename(Path(e['settings']['artifact_root']) / 'removed.parquet')
    response = e['client'].post(
        path + '/' + started.json()['round_id'] + '/submissions',
        headers={'Authorization': 'Bearer ' + e['token'](sub='r1', roles=['reviewer'])},
        json=dict(
            command_id=str(uuid4()),
            expected_version=4,
            outcome='explained',
            rationale='Check',
            evidence_refs=[packet['bundle_id']],
            review_seconds=48,
        ),
    )
    assert response.status_code == 409
    assert (
        report_workload(e['db'], actor | dict(roles=['administrator']), study, e['settings'])['groups'][
            'controls'
        ]['unavailable']
        == 10
    )


def test_release_and_snapshot_controls_and_role_free_packets(plan, api_env):
    args, study = plan
    assert study['mode'] == 'point_in_time'
    assert freeze_workload(**(args | dict(decision_cutoff='2023-09-01')))['mode'] == 'retrospective'
    with pytest.raises(ValueError):
        freeze_workload(**(args | dict(synthetic=False)))
    with pytest.raises(ValueError):
        freeze_workload(**(args | dict(max_seconds=0)))
    e = api_env
    actor = dict(sub='fictional-analyst', roles=['analyst'], data_scopes=[e['scope']])
    s = e['settings'] | dict(provider_source_roots=[args['settings']['raw_root']])
    for group in ['baseline', 'model', 'borderline']:
        obs = study['groups'][group][0]
        c = admit_observation(e['db'], actor, study, obs, s)
        packet = c['provider_refs'][0]['bundle']
        assert packet['calculation']['outcome'] == 'unclassified' and not packet['rule']
        assert study['observations'][obs]['billing_npi'] == packet['subject']['npi']


def test_no_scores_still_retains_growth_and_reports_other_budgets(plan):
    args, study = plan
    no_scores = make_manifest(
        'scores',
        args['protocol'],
        dict(model_artifacts=[], score_partitions=[], selection=[]),
        inputs=[args['features']['manifest_id']],
    )
    limited = freeze_workload(**(args | dict(scores=no_scores)))
    assert limited['groups']['baseline'] == study['groups']['baseline']
    assert limited['shortfall'] == dict(baseline=0, model=20, borderline=10, controls=10)
    with pytest.raises(ValueError):
        freeze_workload(**(args | dict(rule=resolve_rule('R001', dict(implementation_commit='b' * 40)))))
    with pytest.raises(ValueError):
        freeze_workload(**(args | dict(qualified=args['references'])))
    with pytest.raises(ValueError):
        freeze_workload(**(args | dict(release_date='2022-01-01')))


def test_heldout_training_members_are_rejected(plan):
    args, _ = plan
    path = Path(args['settings']['build_root']) / 'leak.parquet'
    scores = args['scores']
    table = pq.read_table(artifact_path(scores['payload']['score_partitions'][0]))
    rows = table.to_pylist()
    rows[0]['training_member'] = True
    pq.write_table(pa.Table.from_pylist(rows), path)
    bad = make_manifest(
        'scores',
        args['protocol'],
        dict(
            model_artifacts=[],
            score_partitions=[store(path, args['settings']['artifact_root'])],
            selection=[],
        ),
        dict(scored_observations=len(rows)),
        inputs=[args['features']['manifest_id']],
    )
    with pytest.raises(IntegrityFailure, match='leakage'):
        freeze_workload(**(args | dict(scores=bad)))


def test_private_archive_ignores_subsequent_outcomes_and_corrections(plan):
    from fraud_buster.playbook.review import freeze_archive

    args, study = plan
    control = {k: args[k] for k in ('cohort', 'synthetic', 'decision_cutoff', 'max_seconds')}
    first = {k: v for k, v in args.items() if k not in control}
    late = deepcopy(first)
    late['release_date'] = '2026-12-01'
    late['scores']['payload']['score_partitions'].clear()
    assert freeze_archive([first, late], **control) == study


def test_reference_timing_qualified_benchmark_and_unavailable_history(plan):
    from fraud_buster.investigations.io import store_json
    from fraud_buster.playbook.review import reference_evidence

    args, study = plan
    obs = study['groups']['baseline'][0]
    provider = study['observations'][obs]['billing_npi']
    fact = dict(
        npi=provider,
        fact_id='first',
        known_at='2026-03-01',
        program='Medicaid',
        roles=['billing'],
        start='2022-09-01',
        end='2022-10-01',
        kind='exclusion',
        authoritative=True,
        match_basis='exact_npi',
        history_coverage='qualified_historical_intervals',
    )
    late = fact | dict(fact_id='later', known_at='2026-11-01')
    unknown = fact | dict(fact_id='unqualified', history_coverage='current_active_snapshot')
    expected = {obs: {'first': '2026-03-01'}}
    artifact = store_json([late, fact, unknown], args['settings'])
    assert reference_evidence(study['observations'], [artifact], study['decision_cutoff']) == expected
    assert reference_evidence(study['observations'], [artifact], '2026-02-01') == {}


def test_role_free_queue_and_stale_material(trial):
    from fraud_buster.playbook.review_packets import intake_order

    e, study, obs, actor, case = trial
    assert sorted(intake_order(study)) == sorted(study['observations'])
    assert intake_order(study) != list(study['observations'])
    with pytest.raises(Forbidden):
        admit_observation(e['db'], actor, study, obs, e['settings'] | dict(provider_source_roots=[]))
    apply_command(
        e['db'],
        case['case_id'],
        actor,
        dict(
            command_id=str(uuid4()),
            type='add_note',
            expected_version=case['version'],
            reason='Subsequent note',
            evidence_refs=[],
            parameters={'note': 'Changed material'},
        ),
    )
    report = report_workload(e['db'], actor | dict(roles=['administrator']), study, e['settings'])
    assert report['groups']['controls']['unavailable'] == 10


@pytest.mark.parametrize('trial', ['original','threshold'], indirect=True)
def test_signed_exact_observation_review_and_stale_round_time(trial, monkeypatch):
    import jwt
    import time
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from fraud_buster.contracts.identity import canonical_id
    from fraud_buster.cases.service import get_case

    e, study, old_obs, actor, _ = trial
    study = {k: v for k, v in study.items() if k != 'sample_id'}
    threshold = study.get('kind') == 'threshold_study_v1'
    obs = study['draws']['lost']['parents'][0] if threshold else study['groups']['baseline'][0]
    study['corroboration'] = {obs: {'fact': '2026-05-01'}}
    study['sample_id'] = canonical_id(study.get('kind','review_comparison_v1'), study)
    case = admit_observation(e['db'], actor, study, obs, e['settings'])
    for kind in ['triage', 'start_review']:
        case = apply_command(
            e['db'],
            case['case_id'],
            actor,
            dict(
                command_id=str(uuid4()),
                type=kind,
                expected_version=case['version'],
                reason='Synthetic exercise',
                evidence_refs=[],
                parameters={},
            ),
        )
    packet = case['provider_refs'][0]['bundle']
    path = '/v1/cases/' + case['case_id'] + '/independent-reviews'
    started = e['client'].post(
        path, json=dict(command_id=str(uuid4()), reviewers=['r1', 'r2'], expected_version=3)
    )
    rid = started.json()['round_id']
    for idx, sub in enumerate(['r1', 'r2']):
        response = e['client'].post(
            path + '/' + rid + '/submissions',
            headers={'Authorization': 'Bearer ' + e['token'](sub=sub, roles=['reviewer'])},
            json=dict(
                command_id=str(uuid4()),
                expected_version=4 + idx,
                outcome='supported_concern',
                rationale='Review dated activity context',
                evidence_refs=[packet['bundle_id']],
                review_seconds=48,
            ),
        )
        assert response.status_code == 200
    admin = actor | dict(roles=['administrator'])

    def report(tokens=None):
        if threshold:
            from fraud_buster.playbook.threshold_study import report as evaluate
            result = evaluate(e['db'], admin, study, e['settings'], attestations=tokens)
            assert result['status'] == 'unmeasured' and result['live_cutoff'] == 4
            assert not result['promotion_allowed']
            assert result['sampled_lost_leads']['supported_concerns'] == result['diagnostics']['lost']['supported_concerns']
            row = result['diagnostics']['lost']
            return dict(groups=dict(baseline=row | dict(review_seconds=row['seconds'])))
        return report_workload(e['db'], admin, study, e['settings'], attestations=tokens)

    result = report()
    assert result['groups']['baseline']['supported_concerns'] == 0
    key = Ed25519PrivateKey.generate()
    monkeypatch.setenv(
        'FRAUD_BUSTER_REVIEW_PUBLIC_KEY',
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode(),
    )
    now = int(time.time())

    def signed(**options):
        body = dict(
            iss='fraud-buster-review-events',
            aud='review-corroboration-v1',
            iat=now,
            exp=now + 3600,
            sample_id=study['sample_id'],
            observation_id=obs,
            round_id=rid,
            bundle_id=packet['bundle_id'],
            sub='r3',
            person_id='p3',
            fact_id='fact',
            mechanism='dated_exclusion_activity_context',
            rationale='Reviewed the exact service period and both decisions against the qualified historical interval.',
            review_seconds=18,
        )
        return {obs: jwt.encode(body | options, key, algorithm='EdDSA')}

    assert report(signed())['groups']['baseline']['supported_concerns'] == 1
    assert report(signed())['groups']['baseline']['review_seconds'] == 114
    for patch in [
        dict(observation_id='unselected' if threshold else old_obs),
        dict(sub='alias', person_id='p1'),
        dict(round_id=str(uuid4())),
        dict(fact_id='unrelated'),
        dict(mechanism='different'),
    ]:
        with pytest.raises(IntegrityFailure):
            report(signed(**patch))
    case = get_case(e['db'], case['case_id'], actor)
    apply_command(
        e['db'],
        case['case_id'],
        actor,
        dict(
            command_id=str(uuid4()),
            type='create_evidence_request',
            expected_version=case['version'],
            reason='Missing evidence',
            evidence_refs=[],
            parameters=dict(
                question='Which payer adjudicated these records?',
                records='Original adjudication records',
                owner='team',
            ),
        ),
    )
    stale = report(signed())
    if threshold:
        assert stale['groups']['baseline']['supported_concerns'] == 0
        assert stale['groups']['baseline']['unavailable'] == 1
        assert stale['groups']['baseline']['review_seconds'] == 114
        return
    assert 'material_changed' in stale['excluded'][obs]
    assert stale['groups']['baseline']['review_seconds'] == 114
    assert stale['groups']['baseline']['supported_concerns'] == 0
    assert stale['groups']['baseline']['unavailable'] == 20
