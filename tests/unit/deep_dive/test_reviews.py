from copy import deepcopy
from datetime import UTC, datetime
import json
from uuid import uuid4

import pytest

from fraud_buster.api.auth import principal
from fraud_buster.cases.independent import resolve_person
from fraud_buster.contracts.errors import Forbidden
from fraud_buster.deep_dive import clinical, payments, reviews
from fraud_buster.deep_dive.registry import Reference
from tests.integration.deep_fixtures.clinical import notes, plan
from tests.integration.deep_fixtures.payments import claims
from tests.integration.deep_fixtures.registry import reference
from tests.integration.deep_fixtures.volume import growth
from tests.integration.independent_fixture import authority_settings


NOW = datetime(2026, 12, 20, tzinfo=UTC)
KEY = 'ln_000000000001'
START = dict(line_id=KEY, reviewers=['r1', 'r2'], adjudicator='r3')


def as_user(context, sub, role='reviewer'):
    actor = principal(dict(sub=sub, roles=[role], data_scopes=[]))
    return context | dict(person=actor, identity=resolve_person(context['settings'], sub))


@pytest.fixture
def ctx(tmp_path):
    settings = authority_settings(dict(auth_mode='oidc', oidc_issuer='test'), tmp_path/'people.json')
    case = dict(case_id=str(uuid4()), assignee='fictional-analyst', state='in_review')
    scope = dict(program='Medicaid', dataset='hcpcs', provider_role='billing', cohort='fictional')
    active = {kind: Reference.model_validate(reference(case['case_id'], scope, source_type=kind, payload=data))
              for kind, data in [('claims', claims()), ('growth', growth()), ('notes', notes()), ('handoff', {})]}
    frozen = clinical.sample(claims(), growth(), plan())
    outcomes = [clinical.assess(claims(), frozen, notes()['records'][k]) for k in (KEY, 'ln_000000000003')]
    analysis = dict(payments=payments.reconcile(claims()),clinical=dict(sample=frozen,outcomes=outcomes))
    return as_user(dict(settings=settings, case=case, active=active, analysis=analysis,
                        proof=dict(source_sha256='abc')), case['assignee'], 'analyst')


def vote(state, ctx, sub, **changes):
    item = state['reviews'][-1]
    payload = dict(round_id=item['round_id'], outcome='billing_error', rationale=f'Independent opinion {sub}',
                   active_seconds=45, citations=item['basis']['material']['citations'], amount_check='verified')
    action = 'review_adjudicate' if 'resolved' in changes else 'review_vote'
    reviews.change(state, action, payload | changes, NOW, as_user(ctx, sub))


def test_separate_identities_roles_and_pending_opinions_hidden_even_from_aliases(ctx):
    state = {}
    for options in (dict(reviewers=['alias','r1']), dict(adjudicator='alias')):
        with pytest.raises(Forbidden):
            reviews.change(state, 'review_start', START | options, NOW, ctx)
    with pytest.raises(Forbidden):
        reviews.change(state, 'review_start', START, NOW, as_user(ctx, 'r1'))
    reviews.change(state, 'review_start', START, NOW, ctx)
    assert reviews.authorized(state, as_user(ctx, 'r2'))
    assert not reviews.authorized(state, as_user(ctx, 'r2', 'analyst'))
    assert not reviews.authorized(state, as_user(ctx, 'alias'))
    assert not reviews.authorized(state, as_user(ctx, 'r3'))
    assert reviews.blind(state, ctx) and reviews.blind(state, as_user(ctx, 'alias'))
    assert not reviews.blind(state, as_user(ctx, 'r3'))
    for sub in ('alias','r3'):
        with pytest.raises(Forbidden):
            vote(state, ctx, sub)
    with pytest.raises(Forbidden):
        vote(state, ctx, 'r3', resolved=True)
    with pytest.raises(ValueError):
        vote(state, ctx, 'r1', active_seconds=0)
    with pytest.raises(ValueError):
        vote(state, ctx, 'r1', citations=['not-this-case'])
    with pytest.raises(ValueError):
        vote(state, ctx, 'r1', citations=['attendance-00001'])
    vote(state, ctx, 'r1')
    with pytest.raises(Forbidden):
        vote(state, ctx, 'r1')
    for user in (ctx, as_user(ctx,'r1'), as_user(ctx,'r2')):
        report = reviews.project(state, user)
        assert report['totals'] is None and report['eligible_lines'] == []
        row, = report['rounds']
        assert row['opinions'] == [] and row['difference_cents'] is None
        assert row['can_vote'] == (user['person'].sub == 'r2')
        assert row['material']['net_paid_cents'] == 8000
        assert row['material']['allowable_cents'] == 6000
        for private in ('Independent opinion','attestation','targeted','random','assessment','rationale','p1'):
            assert private not in json.dumps(report)
    vote(state, ctx, 'r2')
    report = reviews.project(state, ctx)
    assert not reviews.blind(state, ctx)
    assert report['rounds'][0]['difference_cents'] == report['totals']['verified_difference_cents'] == 2000
    assert report['totals']['verified_lines'] == 1 and report['totals']['missing'] == 1
    assert len(report['rounds'][0]['opinions']) == 2
    assert report['rounds'][0]['disclosed_at'] == NOW.isoformat()
    assert reviews.authorized(state, as_user(ctx, 'r3'))
    with pytest.raises(Forbidden):
        vote(state, ctx, 'r3', resolved=True)


def test_disagreements_retain_opinions_pending_and_final_adjudication(ctx):
    state = {}
    reviews.change(state, 'review_start', START, NOW, ctx)
    vote(state, ctx, 'r1')
    vote(state, ctx, 'r2', outcome='supported_service', amount_check='disputed')
    old = deepcopy(state['reviews'][0]['opinions'])
    public = reviews.project(state, ctx)
    assert public['totals']['verified_difference_cents'] is None and public['totals']['disputed'] == 1
    assert public['rounds'][0]['status'] == 'disagreement'
    assert reviews.project(state, as_user(ctx, 'r3'))['rounds'][0]['can_adjudicate']
    with pytest.raises(Forbidden):
        vote(state, ctx, 'r1', resolved=True)
    with pytest.raises(ValueError):
        vote(state, ctx, 'r3', resolved=True, amount_check='disputed')
    vote(state, ctx, 'r3', resolved=False, amount_check='disputed')
    assert reviews.project(state, ctx)['totals']['disputed'] == 1
    vote(state, ctx, 'r3', resolved=True)
    result = reviews.project(state, ctx)
    assert result['totals']['verified_difference_cents'] == 2000
    assert result['rounds'][0]['opinions'] == old
    assert len(result['rounds'][0]['resolutions']) == 2


def test_one_check_cannot_establish_amount_even_after_adjudication(ctx):
    state = {}
    reviews.change(state, 'review_start', START, NOW, ctx)
    vote(state, ctx, 'r1', amount_check='disputed')
    vote(state, ctx, 'r2', amount_check='disputed')
    vote(state, ctx, 'r3', resolved=True)
    report = reviews.project(state, ctx)
    assert report['totals']['verified_difference_cents'] is None and report['totals']['disputed'] == 1


def test_expired_identity_or_changed_source_invalidates_verification(ctx):
    state = {}
    reviews.change(state, 'review_start', START, NOW, ctx)
    vote(state, ctx, 'r1')
    original = ctx['active']['notes']
    ctx['active']['notes'] = original.model_copy(update=dict(version='v2'))
    with pytest.raises(Forbidden):
        vote(state, ctx, 'r2')
    assert reviews.project(state, ctx)['rounds'][0]['status'] == 'stale'
    ctx['active']['notes'] = original
    vote(state, ctx, 'r2')
    prior = reviews.project(state, ctx)
    assert prior['totals']['verified_difference_cents'] == 2000
    ctx['settings']['person_authority'].path.unlink()
    stale = reviews.project(state, ctx)
    assert stale['rounds'][0]['status'] == 'stale'
    assert stale['totals']['verified_difference_cents'] is None
    reviews.invalidate(state, NOW)
    report = reviews.project(state, ctx)
    assert report['totals']['superseded'] == 1 and report['totals']['verified_difference_cents'] is None
    row, = report['rounds']
    assert row['prior_difference_cents'] == 2000 and row['difference_cents'] is None
    assert row['opinions'] == prior['rounds'][0]['opinions']


def test_missing_determinations_and_signed_negative_differences(ctx):
    state = {}
    ctx['analysis']['clinical']['outcomes'][0]['allowable_cents'] = 9001
    reviews.change(state,'review_start',START,NOW,ctx)
    with pytest.raises(ValueError):
        reviews.change(state,'review_start',START,NOW,ctx)
    vote(state,ctx,'r1')
    vote(state,ctx,'r2')
    reviews.change(state,'review_start',START | dict(line_id='ln_000000000003'),NOW,ctx)
    assert len(reviews.project(state,ctx)['rounds']) == 1
    with pytest.raises(ValueError):
        vote(state,ctx,'r1')
    for sub in ('r1','r2'):
        vote(state,ctx,sub,amount_check='unavailable',outcome='missing_evidence')
    result = reviews.project(state,ctx)
    assert result['totals']['missing'] == 1 and result['totals']['negative_cents'] == -1001
    assert result['totals']['positive_cents'] == 0 and result['totals']['verified_difference_cents'] == -1001
    assert result['rounds'][1]['difference_cents'] is None


def test_assignee_can_record_urgent_handoff_before_sample_without_monetary_claims(ctx):
    state = {}
    ctx['analysis']['clinical'] = None
    command = dict(scope='both',reason='Preserve the change log',unresolved='Independent records pending')
    reviews.change(state,'review_urgent',command,NOW,ctx)
    result = reviews.project(state,ctx)
    assert len(result['urgent']) == 1 and result['totals']['verified_difference_cents'] is None
    with pytest.raises(ValueError):
        reviews.change(state,'review_start',START,NOW,ctx)
    with pytest.raises(ValueError):
        reviews.change(state,'review_urgent',command | dict(reason='Recovered 2000'),NOW,ctx)
    with pytest.raises(Forbidden):
        reviews.change(state,'review_urgent',command,NOW,as_user(ctx,'r2'))
    with pytest.raises(ValueError):
        reviews.change(state,'review_other',{},NOW,ctx)
    ctx['case']['state'] = 'closed'
    with pytest.raises(Forbidden):
        reviews.change(state,'review_urgent',command,NOW,ctx)


def test_question_decisions_need_current_support_and_contrary_evidence(ctx):
    state = {}
    source = ctx['active']['handoff'].edition().evidence_id
    command = dict(question_id='identifiers',outcome='reporting_defect',citation=source,
                   rationale='Verified mapping correction',contrary='Incomplete comparison')
    reviews.change(state,'review_decision',command,NOW,ctx)
    assert 'volume' not in state['decisions']
    for invalid in (dict(citation='forged'),dict(outcome='billing_error'),dict(indicator='dated_alteration')):
        with pytest.raises(ValueError):
            reviews.change(state,'review_decision',command | invalid,NOW,ctx)
    volume = command | dict(question_id='volume',outcome='billing_error',
                            citation=ctx['active']['notes'].edition().evidence_id)
    with pytest.raises(ValueError):
        reviews.change(state,'review_decision',volume,NOW,ctx)
    concern = volume | dict(outcome='investigation_needed')
    with pytest.raises(ValueError):
        reviews.change(state,'review_decision',concern,NOW,ctx)
    reviews.change(state,'review_decision',concern | dict(indicator='dated_alteration',
        indicator_date='2023-09-01',rationale='Authorized source documents later edit'),NOW,ctx)
    reviews.change(state,'review_start',START,NOW,ctx)
    for reviewer in ('r1','r2'):
        vote(state,ctx,reviewer)
    reviews.change(state,'review_decision',volume,NOW,ctx)
    assert state['decisions']['volume']['outcome'] == 'billing_error'
    reviews.invalidate(state,NOW)
    assert state['decisions'] == {}


def test_ready_checks_all_rounds_even_if_submitter_cannot_see_a_pending_round(ctx):
    state = {}
    assert not reviews.ready(state, ctx)
    reviews.change(state, 'review_start', START, NOW, ctx)
    for sub in ('r1','r2'):
        vote(state, ctx, sub, outcome='supported_service')
    for key, finding, source in [('identifiers','reporting_defect','handoff'),
                                 ('volume','supported_service','notes')]:
        reviews.change(state, 'review_decision', dict(
            question_id=key, outcome=finding, citation=ctx['active'][source].edition().evidence_id,
            rationale='Evidence checked', contrary='Remaining limitations recorded'), NOW, ctx)
    assert reviews.ready(state, ctx)
    reviews.change(state, 'review_start', dict(line_id='ln_000000000003', reviewers=['r2','r3'],
                                               adjudicator='r1'), NOW, ctx)
    restricted = as_user(ctx, 'r1')
    visible, = reviews.project(state, restricted)['rounds']
    assert visible['status'] == 'resolved' and not reviews.ready(state, restricted)
    vote(state, ctx, 'r2', outcome='supported_service', amount_check='unavailable')
    vote(state, ctx, 'r3', outcome='billing_error', amount_check='unavailable')
    assert not reviews.ready(state, restricted)
    vote(state, ctx, 'r1', outcome='supported_service', amount_check='unavailable', resolved=True)
    assert reviews.ready(state, restricted)
    ctx['active']['handoff'] = ctx['active']['handoff'].model_copy(update=dict(version='v2'))
    assert not reviews.ready(state, restricted)


def test_owner_can_replace_only_a_stale_round_without_releasing_an_abandoned_vote(ctx):
    state = {}
    params = dict(line_id=KEY, reviewers=['r2', 'r3'], adjudicator='r1')
    reviews.change(state, 'review_start', params, NOW, ctx)
    vote(state, ctx, 'r2')
    first, = state['reviews']
    restart = params | dict(replaces_round_id=first['round_id'])
    with pytest.raises(ValueError):
        reviews.change(state, 'review_start', restart, NOW, ctx)

    authority = ctx['settings']['person_authority'].path
    people = json.loads(authority.read_text())
    next(b for b in people['bindings'] if b['sub'] == 'r3')['revision'] = '2'
    authority.write_text(json.dumps(people))
    stale, = reviews.project(state, ctx)['rounds']
    assert stale['status'] == 'stale' and stale['can_restart']
    assert 'can_restart' not in reviews.project(state, as_user(ctx, 'r2'))['rounds'][0]
    with pytest.raises(Forbidden):
        vote(state, ctx, 'r3')
    assert KEY not in [line['line_id'] for line in reviews.project(state, ctx)['eligible_lines']]
    with pytest.raises(ValueError, match='pending review'):
        reviews.change(state, 'review_start', params, NOW, ctx)
    with pytest.raises(ValueError, match='pending review'):
        reviews.change(state, 'review_start', params | dict(line_id='ln_000000000003'), NOW, ctx)
    snapshot = deepcopy(first)
    with pytest.raises(Forbidden):
        reviews.change(state, 'review_start', restart, NOW, as_user(ctx, 'r2'))
    with pytest.raises(Forbidden):
        reviews.change(state, 'review_start', restart | dict(adjudicator='reviewer'), NOW, ctx)
    with pytest.raises(ValueError):
        reviews.change(state, 'review_start', restart | dict(line_id='ln_000000000003'), NOW, ctx)
    original = ctx['proof']['source_sha256']
    ctx['proof']['source_sha256'] = 'changed'
    assert 'can_restart' not in reviews.project(state, ctx)['rounds'][0]
    with pytest.raises(ValueError):
        reviews.change(state, 'review_start', restart, NOW, ctx)
    assert first == snapshot
    ctx['proof']['source_sha256'] = original
    reviews.change(state, 'review_start', restart, NOW, ctx)
    assert first['retired_at'] == NOW.isoformat()
    assert first['disclosed_at'] is None and len(first['opinions']) == 1
    assert state['reviews'][1]['round_id'] != first['round_id']
    assert state['reviews'][1]['opinions'] == []

    assert first == snapshot | dict(retired_at=NOW.isoformat())
    with pytest.raises(ValueError):
        reviews.change(state, 'review_start', restart, NOW, ctx)
    with pytest.raises(Forbidden):
        vote(state, ctx, 'r2', round_id=first['round_id'])
    for sub in ('r2', 'r3'):
        vote(state, ctx, sub, rationale='Fresh finding')
    prior, current = reviews.project(state, ctx)['rounds']
    assert prior['status'] == 'superseded' and prior['opinions'] == []
    assert current['status'] == 'resolved' and len(current['opinions']) == 2


def test_blinded_assignee_cannot_restart_a_stale_first_pass(ctx):
    state = {}
    reviews.change(state, 'review_start', START, NOW, ctx)
    item, = state['reviews']
    item['participants'][1]['fingerprint'] = 'retired'
    assert reviews.blind(state, ctx)
    assert 'can_restart' not in reviews.project(state, ctx)['rounds'][0]
    with pytest.raises(Forbidden):
        reviews.change(state, 'review_start', START | dict(replaces_round_id=item['round_id']), NOW, ctx)
    assert item['retired_at'] is None


def test_replacing_stale_disclosed_review_reopens_only_dependent_service_decision(ctx):
    state = {'questions': {'volume': {'status': 'explained', 'citation': 'old'}}}
    reviews.change(state, 'review_start', START, NOW, ctx)
    for sub in ('r1', 'r2'):
        vote(state, ctx, sub, outcome='supported_service')
    item, = state['reviews']
    state['decisions'] = dict(identifiers=dict(outcome='reporting_defect'), volume=dict(outcome='supported_service'))
    item['adjudicator']['fingerprint'] = 'retired'
    assert reviews.project(state, ctx)['rounds'][0]['can_restart']
    reviews.change(state, 'review_start', START | dict(reviewers=['r2', 'r3'], adjudicator='r1',
                   replaces_round_id=item['round_id']), NOW, ctx)
    assert state['questions']['volume'] == dict(status='contested', citation=None)
    assert set(state['decisions']) == {'identifiers'} and not reviews.ready(state, ctx)
    result = reviews.project(state, ctx)
    assert result['rounds'][0]['opinions'] == item['opinions']
    assert result['totals']['verified_lines'] == 0
    assert result['totals']['verified_difference_cents'] is None
