from datetime import datetime,UTC,timedelta

from fraud_buster.api.auth import Authenticator
from fraud_buster.automation import metrics_routes, surveillance, preparation, intake
from tests.integration.cases.test_commands import reviewing


def test_admin_dashboard_uses_only_scoped_ledgers(api_env,operator,policy):
    e=api_env
    if not any('automation/metrics' in getattr(r,'path','') for r in e['app'].routes):
        metrics_routes.register_metrics(e['app'],Authenticator(e['settings'],e['services']))
    c=reviewing(e)
    db=e['db']
    run=surveillance.poll(db,operator,settings=policy)
    intake.consume(db,run['event_id'],operator)
    preparation.prepare(db,c['case_id'],operator,dict(as_of=policy['as_of']))
    now=datetime.now(UTC)
    db.execute("""INSERT INTO review_deadline(deadline_id,case_id,policy,first_check,last_check,due_at,status)
                  VALUES (%s,%s,'test',%s,%s,%s,'overdue')""",('e'*64,c['case_id'],now,now,now-timedelta(days=1)))
    path='/v1/automation/metrics'
    assert e['client'].get(path).status_code==403
    def get(actor,query=''):
        return e['client'].get(path+query,headers={'Authorization':'Bearer '+e['token'](**actor)})
    response=get(operator)
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    data=response.json()['dashboard']
    assert c['case_id'] in str(data) and c['assignee'] not in str(data)
    assert data['work']['overdue']==1 and data['work']['open']>0
    assert data['targets']['deadlines']['eligible']==1
    assert data['targets']['ingestion']['done']==1
    assert data['targets']['investigation']['eligible']>0
    assert data['runs']['last_success']
    assert get(operator,'?team=unauthorized').status_code==400
    assert c['case_id'] not in get(operator,'?leadership=true').text
    denied=get(operator|dict(data_scopes=[])).json()['dashboard']
    assert not denied['tasks'] and not denied['runs']['last_success']


def test_trusted_matched_study_is_scoped_and_never_part_of_masked_view(api_env,operator):
    from tests.unit.automation.test_evaluation import fixture,SCOPE
    from fraud_buster.automation import metrics,evaluation
    protocol,sample,manual,outcomes,assisted=fixture()
    # Exercise the investigator-only branch with fictional fixtures.
    protocol['classification']='investigator'
    for row in outcomes:
        row['finding']['classification']='investigator'
    settings=dict(evaluation_study=dict(frozen=evaluation.freeze(protocol,sample,manual),
                  outcomes=outcomes,assisted=assisted))
    db=api_env['db']
    actor=operator|dict(data_scopes=[SCOPE])
    detail=metrics.fetch(db,actor,settings)
    assert detail['evaluation']['effort']['pairs']==8
    assert detail['targets']['effort']['status']=='met'
    assert detail['evaluation']['recommendation']=='hold'
    assert not metrics.fetch(db,operator|dict(data_scopes=[]),settings)['evaluation']
    masked=metrics.fetch(db,actor,settings,leadership=True)
    assert not masked['evaluation'] and masked['targets']['effort']['status']=='unmeasured'
    receipt=db.execute('SELECT summary FROM automation_dashboard_receipt WHERE snapshot=%s',
                       (detail['snapshot'],)).fetchone()[0]
    assert 'tasks' not in receipt and 'evaluation' not in receipt and 'subgroups' not in str(receipt)
