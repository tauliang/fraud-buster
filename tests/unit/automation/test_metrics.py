"""Scoped dashboards, corrections and small-cell suppression over a known ledger."""
from datetime import datetime, UTC, timedelta

import pytest

from fraud_buster.automation.metrics import dashboard
from fraud_buster.contracts.errors import IntegrityFailure

SCOPE=dict(dataset='test',cohort='new',program='Medicaid',provider_role='billing')
NOW=datetime(2026,4,9,12,tzinfo=UTC)


def event(number,**overrides):
    return dict(event_id=str(number),case_id='case-'+str(number),scopes=[SCOPE],
                at=NOW-timedelta(hours=number),stage='in_review',team='North',owned=True,
                blocked=False,overdue=False,open_questions=1,metrics={'investigation':dict(
                    done=3,eligible=5,excluded=2)}, secret='protected note')|overrides


def report(events,**options):
    return dashboard(events,now=NOW,scopes=[SCOPE],**options)


def test_scoped_replay_and_coverage_status():
    queued=event(1,owned=False,overdue=True,blocked=True,corrections=1,unsupported_citations=2,
                 overturned=1,false_merges=1)
    closed=event(2,stage='closed',outcome='no_issue')
    private=event(3,scopes=[SCOPE,SCOPE|dict(dataset='other')])
    late=event(5,at=NOW+timedelta(seconds=1))
    report1=report([queued,closed,queued,private,late])
    assert report1==report([closed,queued])
    assert 'protected note' not in str(report1) and 'case-3' not in str(report1)
    w=report1['work']
    assert (w['open'],w['overdue'],w['blocked'],w['unowned'],w['completed'])==(1,1,1,1,1)
    assert w['outcomes']=={'no_issue':1} and w['teams']=={'North':1}
    assert report1['tasks'][0]['case_id']=='case-1'
    assert report1['quality']['unsupported_citations']==2
    metrics=report1['targets']
    assert len(metrics)==10
    assert metrics['investigation']['done']==6 and metrics['investigation']['eligible']==10
    assert metrics['investigation']['excluded']==4 and metrics['investigation']['status']=='missed'
    assert metrics['screening']['done'] is None and metrics['effort']['status']=='unmeasured'
    assert report1['runs']['last_success'] is None
    with pytest.raises(IntegrityFailure):
        report([queued,queued|dict(owned=True)])
    with pytest.raises(IntegrityFailure):
        report([event(1,metrics={'brief':dict(done=10,eligible=1,excluded=0)})])


def test_no_totals_from_masked_teams_or_small_cells_or_drilldown():
    one=report([event(1)],leadership=True)
    assert one['work']['open'] is None and one['targets']['investigation']['eligible'] is None
    rows=[event(i) for i in range(1,9)]
    rows[0]['overdue']=True
    result=report(rows,leadership=True,min_cell=3)
    assert result['work']['open']==8 and result['work']['overdue'] is None
    assert 'case-' not in str(result) and 'North' not in str(result) and not result['tasks']
    assert not result['work']['teams']
    assert 'snapshot' in result
    with pytest.raises(ValueError):
        report([],min_cell=1)


def test_run_status_partial_retries_and_zero_eligible():
    rows=[event(1,case_id=None,run='partial',attempts=3,metrics={}),
          event(2,case_id=None,run='empty',metrics={'screening':dict(done=0,eligible=0,excluded=3)}),
          event(3,case_id=None,run='blocked',metrics={})]
    result=report(rows,stale_hours=1)
    assert result['runs']['failures']==1 and result['runs']['partial']==1 and result['runs']['retries']==2
    assert result['runs']['stale'] and result['runs']['lag_hours']==2
    assert result['targets']['screening']['eligible']==0
    assert result['targets']['screening']['status']=='unmeasured'


def test_verified_financial_records_only_reversals_and_partial_recovery():
    def record(key,category,amount,**kw):
        return dict(record_id=key,category=category,cents=amount,final=True,
                    evidence_digest='d'*64,verified=True)|kw
    ledger=[record('one','source',400),record('two','improper',300),
            record('three','recovered',50),record('four','recovered',20),
            record('five','possible',80,final=False)]
    revised=record('six','recovered',0,supersedes='three')
    rows=[event(1,verified_finance=ledger+[revised]),event(2,verified_finance=ledger)]
    assert report(rows)['finance']==dict(source=400,improper=300,recovered=20,possible=None)
    assert all(v is None for v in report(rows,leadership=True)['finance'].values())
    with pytest.raises(IntegrityFailure):
        report([event(1,verified_finance=[revised])])
    with pytest.raises(IntegrityFailure):
        report([event(1,verified_finance=ledger+[ledger[0]|dict(cents=1)])])
    assert report([])['finance']['source'] is None


def test_distinct_historical_and_synthetic_evidence_cannot_qualify_as_a_pilot():
    rows=[event(i,classification='historical' if i<=5 else 'synthetic') for i in range(1,10)]
    detail=report(rows)
    assert detail['cohorts']==dict(historical=5,synthetic=4,other=0)
    masked=report(rows,leadership=True)
    # A small complementary cell cannot be deduced from the total.
    assert all(number is None for number in masked['cohorts'].values())
    assert masked['targets']['effort']['status']=='unmeasured'
    assert masked['evaluation'] is None
    assert report(rows+[event(10,classification='synthetic')],leadership=True)['cohorts']['historical']==5


def test_file_gate_and_validation(tmp_path):
    from fraud_buster.automation.metrics import load_reporting
    import json

    path=tmp_path/'reporting.json'
    env={'FRAUD_BUSTER_METRICS_FILE':str(path)}
    assert load_reporting({},'oidc')=={}
    with pytest.raises(ValueError):
        load_reporting(env,'local')
    with pytest.raises(ValueError):
        load_reporting({'FRAUD_BUSTER_METRICS_FILE':'relative.json'},'oidc')
    for bad in ('{"auth_mode":"local"}','{"metrics_min_cell":1}',
                '{"metrics_min_cell":5,"metrics_min_cell":6}','{"finance_records":[{}]}'):
        path.write_text(bad)
        with pytest.raises(ValueError):
            load_reporting(env,'oidc')
    settings=dict(metrics_min_cell=6,metrics_stale_hours=12,metrics_teams={'a':'North'},
                  finance_records=[dict(record_id='abc',final=True,verified=True,scopes=[SCOPE],
                  verified_at=NOW.isoformat(),category='recovered',evidence_digest='a'*64,cents=100)])
    path.write_text(json.dumps(settings))
    assert load_reporting(env,'oidc')==settings
