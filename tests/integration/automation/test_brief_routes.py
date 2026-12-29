from fraud_buster.automation import brief_routes,brief,packet,quality
from fraud_buster.api.auth import Authenticator
from fraud_buster.contracts.identity import canonical_id
from psycopg.types.json import Jsonb
from tests.integration.cases.test_commands import reviewing, actor, command


def test_immutable_authenticated_review(api_env):
    e=api_env
    if not any('automation/brief' in getattr(r,'path','') for r in e['app'].routes):
        brief_routes.register_briefs(e['app'],Authenticator(e['settings'],e['services']))
    c=reviewing(e)
    from fraud_buster.cases.service import get_case
    case=get_case(e['db'],c['case_id'],actor(e))
    evidence=packet.build(case,dict(actor=actor(e),as_of='2026-12-01'))
    data=[case,evidence,dict(checks=[]),[],dict(status='unavailable'),dict(status='available')]
    result=brief.prepare(*data,quality.check(*data))
    snapshot=dict(case_id=case['case_id'],version=case['version'],brief=result,packet=evidence)
    snapshot['digest']=canonical_id('preparation',snapshot)
    e['db'].execute('INSERT INTO automation_packet(case_id,version,digest,payload) VALUES(%s,%s,%s,%s)',
                    (case['case_id'],case['version'],snapshot['digest'],Jsonb(snapshot)))
    path=f"/v1/cases/{case['case_id']}/automation/brief"
    action=dict(brief_id=result['brief_id'],action='attest',choice='records',active_seconds=40)
    post=lambda body, **kw:e['client'].post(path,json=body,**kw)
    assert post(action,headers={'Authorization':'Bearer '+e['token'](data_scopes=[])}).status_code==403
    assert post(action,headers={'Authorization':'Bearer '+e['token'](sub='other')}).status_code==403
    assert post(action|dict(brief_id='f'*64)).status_code==412
    assert post(action|dict(choice='fabricated prose')).status_code in {400,422}
    saved=post(action)
    assert saved.status_code==200 and saved.json()['review']['action']=='attest'
    assert post(action).json()['review']==saved.json()['review']
    assert post(action|dict(action='reject')).status_code==409
    assert e['db'].execute('SELECT count(*) FROM automation_brief_review').fetchone()[0]==1
    command(e,c,'add_note',note='New material')
    assert post(action).status_code==412
