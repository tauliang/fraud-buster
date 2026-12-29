"""Whole-case history authorization must cover the event rows materialized."""
from concurrent.futures import ThreadPoolExecutor
import json
import psycopg
import pytest
from fraud_buster.cases.service import get_case,list_events
from fraud_buster.contracts.errors import Forbidden
from test_commands import actor,new_case
from test_records import execute,upload


@pytest.mark.parametrize('via_api',[False,True])
@pytest.mark.parametrize('after,limit',[(0,100),(1,1)])
def test_restricted_supplement_cannot_cross_event_history_authorization(api_env,monkeypatch,via_api,after,limit):
    """Attempt the real committed writer exactly after reader authorization."""
    import fraud_buster.cases.service as module
    e=api_env;case=new_case(e);narrow=actor(e)
    restricted=narrow['data_scopes'][0]|dict(cohort='restricted-history')
    broad=actor(e);broad['data_scopes'].append(restricted)
    path=e['db'].execute('SHOW search_path').fetchone()[0]
    original=module.get_case;attempts=[]
    canary='RESTRICTED-EVENT-HISTORY-CANARY'
    def publish():
        with psycopg.connect(e['db'].info.dsn,autocommit=True) as writer:
            writer.execute("SELECT set_config('search_path',%s,false)",(path,))
            writer.execute("SET lock_timeout='300ms'")
            try:
                execute(e|dict(db=writer),case,'attach_supplement',broad,**(upload(e)|dict(required_scopes=[restricted],title=canary)))
                return True
            except psycopg.errors.LockNotAvailable:
                return False
    with ThreadPoolExecutor(max_workers=1) as pool:
        def interleave(connection,case_id,who,*args,**kwargs):
            authorized=original(connection,case_id,who,*args,**kwargs)
            # Do not mock authorization: its real SQL/scope checks have completed.
            # A real second connection now attempts to commit new restricted rows.
            attempts.append(pool.submit(publish).result(timeout=10))
            return authorized
        monkeypatch.setattr(module,'get_case',interleave)
        url='/v1/cases/'+case['case_id']+'/events'
        if via_api:
            response=e['client'].get(url,params=dict(after=after,limit=limit))
            assert response.status_code==200,response.text
            events=response.json()['items']
        else:
            events=module.list_events(e['db'],case['case_id'],narrow,after,limit)
    monkeypatch.setattr(module,'get_case',original)
    # With the correction the writer waits for the history lock, then the same
    # native command commits after GET releases it. Old code commits before SELECT.
    if not attempts[0]:assert publish()
    with pytest.raises(Forbidden):get_case(e['db'],case['case_id'],narrow)
    with pytest.raises(Forbidden):list_events(e['db'],case['case_id'],narrow,after=0,limit=1)
    assert e['client'].get(url,params=dict(after=0,limit=1)).status_code==403
    assert {'parameters_leaked':any(canary in json.dumps(item['parameters']) for item in events),'result_leaked':any(canary in json.dumps(item['result']) for item in events)}==dict(parameters_leaked=False,result_leaked=False)
    assert attempts==[False]
    if via_api:assert response.json()['next_after'] is None
    assert [item['sequence'] for item in events]==([1] if after==0 else [])
    assert len(events)<=limit
    if events:
        assert {'event_id','case_id','sequence','actor','type','before_version','after_version','reason','parameters','result','occurred_at','body_hash','evidence_refs'}<=events[0].keys()
        assert events[0]['case_id']==case['case_id'] and events[0]['before_version']==0 and events[0]['after_version']==1
    # Authorized broad readers retain complete paginated history and HTTP scrubbing.
    first=list_events(e['db'],case['case_id'],broad,after=0,limit=1)
    second=list_events(e['db'],case['case_id'],broad,after=1,limit=1)
    assert [item['sequence'] for item in first+second]==[1,2]
    assert second[0]['parameters']['title']==canary and second[0]['result']['supplements'][0]['title']==canary
    headers={'Authorization':'Bearer '+e['token'](**broad)}
    page=e['client'].get(url,params=dict(after=1,limit=1),headers=headers)
    assert page.status_code==200 and page.json()['next_after']==2
    assert canary in page.text and 'file://' not in page.text and str(e['settings']['artifact_root']) not in page.text
