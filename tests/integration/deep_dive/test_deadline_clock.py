from datetime import datetime, timedelta
from deep_fixtures.client import post
from deep_fixtures.sampled import sampled
from deep_fixtures.votes import agree
from fraud_buster.automation.deadlines import tick
from fraud_buster.automation.routing import inbox


def test_sponsor_clock_stays_separate_from_line_disclosure(dive):
    sampled(dive)
    post(dive,'approve',dict(date='2026-01-01'))
    row=agree(dive)['rounds'][0]
    now=datetime.fromisoformat(row['disclosed_at'])+timedelta(days=181)
    owner=dive['actor']
    sup=owner|dict(sub='r3',roles=['administrator'])
    settings=dive['app'].state.settings | dict(routing_policy=dict(enabled=True,revision='1',supervisor='r3',
        roster=[dict(actor,available=True,capacity=5) for actor in (owner,sup)]))
    result=tick(dive['db'],sup,settings=settings,now=now)
    assert result['monitored']>=7 and result['late_checks']>=2
    tasks=inbox(dive['db'],owner,settings=settings)
    assert len([t for t in tasks if t['kind']=='milestone'])==3
    assert len([t for t in tasks if t['kind']=='line_checkpoint'])==2
    assert tick(dive['db'],sup,settings=settings,now=now)['notices']==0
