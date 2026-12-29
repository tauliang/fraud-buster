from copy import deepcopy
import json
import pytest

from fraud_buster.deep_dive import reviews
from test_reviews import ctx, vote, KEY, NOW, START


def decision(context, **args):
    return dict(question_id='volume',outcome='billing_error',rationale='Unit discrepancy',
                contrary='Care supported',citation=context['active']['notes'].edition().evidence_id) | args


def reviewed(context, state, line=KEY, outcome='billing_error'):
    reviews.change(state, 'review_start', START | dict(line_id=line), NOW, context)
    for sub in ('r1','r2'):
        vote(state,context,sub,outcome=outcome,amount_check='unavailable' if line!=KEY else 'verified')
    return state['reviews'][-1]['round_id']


def test_only_exact_resolved_round_and_edition_can_support_a_service_decision(ctx):
    state={}
    first=reviewed(ctx,state)
    other=reviewed(ctx,state,'ln_000000000003','supported_service')
    for fields in ({},dict(review_round_ids=[other]),dict(review_round_ids=['unknown']),
                   dict(review_round_ids=[first,first]),dict(review_round_ids=[first],claim_roots=['ln_000000000003'])):
        with pytest.raises(ValueError):
            reviews.change(state,'review_decision',decision(ctx,**fields),NOW,ctx)
    reviews.change(state,'review_decision',decision(ctx,review_round_ids=[first]),NOW,ctx)
    finding=state['decisions']['volume']
    assert finding['review_round_ids']==[first] and finding['claim_roots']==[KEY]
    assert sorted(finding['editions'])==['claims','growth','notes']
    assert all(len(e['digest'])==64 for e in finding['editions'].values())
    assert finding['rules'] and not any('protected-claim-' in str(d) for d in finding.values())
    old=deepcopy(finding)
    path=ctx['settings']['person_authority'].path
    config=json.loads(path.read_text())
    for entry in config['bindings']:
        if entry['sub']=='r2':
            entry['revision']='2'
    path.write_text(json.dumps(config))
    reviews.change(state,'review_start',START|dict(line_id='ln_000000000003',replaces_round_id=other,
                    reviewers=['r2','r3'],adjudicator='r1'),NOW,ctx)
    assert state['decisions']['volume']==old
    assert not reviews.ready(state,ctx)


def test_identifier_correction_preserves_volume_and_retires_only_its_decision(ctx):
    state={}
    first=reviewed(ctx,state)
    reviews.change(state,'review_decision',decision(ctx),NOW,ctx)
    reviews.change(state,'review_decision',decision(ctx,question_id='identifiers',outcome='reporting_defect',
                   citation=ctx['active']['handoff'].edition().evidence_id),NOW,ctx)
    assert reviews.ready(state,ctx)
    preserved=deepcopy(state['decisions']['volume'])
    reviews.invalidate(state,NOW,question='identifiers',source='handoff')
    assert state['decisions']=={'volume':preserved}
    assert state['reviews'][0]['round_id']==first and not state['reviews'][0]['retired_at']
