from fiscal_sentry.jobs.requests import accept_request
from fiscal_sentry.operations.worker import work_once

def test_worker_executes_accepted_query(api_env):
    e=api_env;scope={k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}
    who={'sub':'fictional-worker','roles':['analyst'],'data_scopes':[scope]}
    body={'endpoint':'query','template_id':'provider_history_detail','snapshot_id':e['publication']['snapshot_id'],
        'parameters':{'role':'billing','dataset':'hcpcs','npi':e['publication']['bundles'][0]['candidate']['subject']['npi'],'start_month':'2018-01','end_month':'2020-01'}}
    request=accept_request(e['db'],who,'worker-fixture',body)
    result=work_once(e['db'],e['settings'])
    assert result['request_id']==request['request_id'] and result['status']=='complete'
    assert work_once(e['db'],e['settings'])=={'status':'idle'}
