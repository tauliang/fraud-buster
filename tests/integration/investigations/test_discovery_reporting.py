"""Reporting overlap tests use hypothetical completed assessment outputs."""
import pytest
from fraud_buster.investigations.io import store_json,load_json
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.campaign import finish_campaign


def report(chain,*,different_conduct=False):
    e,inputs,a,v=chain;p=e['protocol'];s=e['settings']
    assessment=load_json(a['payload']['clusters'][0]);assessment|=dict(status='credible_cluster',corroborated_members=assessment['members'])
    a=make_manifest('assessments',p,dict(clusters=[store_json(assessment,s)],member_assessments=[]))
    cases=[dict(npi=n,case_key='known-'+n,eligible=True,known_at='2019-01-01',program='Medicaid',roles=['billing','servicing'],
        conduct_start='2018-01-01',conduct_end='2018-12-31',hcpcs_codes=['OTHER' if different_conduct else 'A0001']) for n in assessment['members']]
    refs=next(m for m in inputs if m['stage']=='references');replacement=make_manifest('references',p,refs['payload']|dict(case_benchmark=[store_json(cases,s)]))
    stages=[replacement if m['stage']=='references' else m for m in inputs]+[a,v]
    return load_json(finish_campaign(stages,p,s,1.)['payload']['findings'][0])


def test_established_conduct_does_not_satisfy_new_discovery(investigation_chain):
    findings=report(investigation_chain)
    assert findings['credible_clusters']==1
    assert findings['identification_goal_achieved'] is False
    assert findings['novel_credible_clusters']==0
    assert findings['known_case_scope_overlaps']


def test_same_provider_with_distinct_conduct_is_not_blanket_known_case(investigation_chain):
    findings=report(investigation_chain,different_conduct=True)
    assert findings['identification_goal_achieved'] is True
    assert findings['novel_credible_clusters']==1
    assert findings['known_case_scope_overlaps']==[]
