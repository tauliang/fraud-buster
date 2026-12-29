"""The investigator can select a reference without uploading the protected response."""
from fraud_buster.cases.service import get_case
from fraud_buster.oig import packet, release, requests
from independent_fixture import authority_settings
from test_adjudication import LINE, ledger, offer
from test_origin import client, command
from test_packet import operator, bundle  # noqa: F401


def test_restricted_response_and_download_revocation(db, tmp_path, bundle):
    ctx, items = bundle
    item = items['O40']
    body = item['packet']
    route = dict(account='private_account', payer='private_plan',
                 custodian='custodian', authority='approved', due='2027-03-01')
    locators = [dict(month=m, ordinal=i, sha256='4'*64, code='D0001', reasons=['test'])
                for i,m in enumerate(item['episode']['months'])]
    draft = requests.draft('O40', locators, ['Trace transaction'], routing=route)
    body['evidence']['requests'] = dict(draft=draft, locators=locators, selected=len(locators))
    item['episode']['evidence_refs'] = [release.identity(body)]
    op = operator()
    [row] = packet.publish(db, op, dict(cohort='test', classification='synthetic'), ctx['run_id'], items)
    cid = row['case_id']
    scope = op['data_scopes'][0] | dict(dataset='private')
    owner = op | dict(sub='analyst', data_scopes=[*op['data_scopes'],scope])
    current = get_case(db,cid,owner)
    for kind in ('claim','triage','start_review'):
        current = command(db,current,kind,actor=owner)
    settings = authority_settings(dict(auth_mode='local',oidc_issuer='synthetic',
        person_identity_namespace='synthetic',oig_registry={}),tmp_path/'authority.json')
    record = dict(contract_version=1,case_id=cid,case_version=current['version'],pin=row['pin'],
                  classification='synthetic',sequence=1,supersedes=None,scope=scope,
                  available_at='2024-04-01T00:00:00Z',expires_at='2099-01-01T00:00:00Z',
                  ledger=ledger(LINE | dict(service_date='2022-10-05')),eligibility=None,
                  **{k:draft[k] for k in ('slot','payer','account','authority','custodian','period')})
    submission = offer(settings,record) | dict(slot=draft['slot'])
    path = '/v1/oig/'+cid
    with client(db,owner) as api:
        api.app.state.settings.update(settings)
        [candidate] = api.get(path).json()['receipts']
        assert candidate['reference']==submission['reference']
        assert api.post(path+'/receive',json=submission|dict(raw=record)).status_code==400
        for _ in range(2):
            assert api.post(path+'/receive',json=submission).json()['version']==5
        protected = api.get(path)
        assert protected.headers['Cache-Control']=='no-store'
        [receipt] = protected.json()['history']
        assert receipt['changes']['payment']['after']['status']=='single_root'
        assert 'protected_member' not in protected.text and 'private_account' not in protected.text
        export = api.get(path+'/summary')
        assert export.status_code==200 and 'net_cents' not in export.text
        settings['oig_registry'].clear()
        assert api.get(path).status_code==api.get(path+'/summary').status_code==403
