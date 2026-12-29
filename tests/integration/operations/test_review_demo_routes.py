"""The actual-demo wrapper uses the native authenticated API, without person attestation."""
from fastapi.testclient import TestClient
import pytest
from fraud_buster.api.catalog import CatalogReads
from fraud_buster.cases.independent import resolve_person
from fraud_buster.contracts.errors import Forbidden
from fraud_buster.operations.review_demo import make_review_demo_app


def test_real_routes_validate_demo_signatures_and_refuse_human_qualification(db,tmp_path):
    raw=tmp_path/'raw';raw.mkdir();frontend=tmp_path/'dist';frontend.mkdir();(frontend/'index.html').write_text('Compiled frontend')
    settings={'actual_public_data':True,'local_demo':True,'seed_demo':False,'external_raw':True,'bind':'127.0.0.1',
        'auth_mode':'oidc','oidc_issuer':'https://actual-demo.fraud-buster.invalid','oidc_audience':'actual-demo',
        'oidc_jwks_url':'https://actual-demo.fraud-buster.invalid/keys','raw_root':raw,'frontend_root':frontend,
        'person_authority':object(),'person_authority_file':'/private/genuine-people'}
    app=make_review_demo_app(settings,b'x'*32,{'catalog':CatalogReads(None),'connection':db,'person_authority':object()})
    client=TestClient(app,base_url='http://127.0.0.1',client=('127.0.0.1',12345))
    assert client.get('/').text=='Compiled frontend'
    assert client.get('/v1/session').status_code==401
    for persona in ['analyst','reviewer']:
        token=client.post('/v1/demo/session',json={'persona':persona}).json()['access_token']
        response=client.get('/v1/session',headers={'Authorization':'Bearer '+token})
        assert response.status_code==200,response.text
        assert response.json()['principal']['sub']=='actual-demo-'+persona
        assert client.get('/v1/cases?view=unassigned',headers={'Authorization':'Bearer '+token}).status_code==200
        with pytest.raises(Forbidden,match='Verified human identity mapping is required'):
            resolve_person(app.state.api.state.settings,'actual-demo-'+persona)
    # A key is scoped to this app process; restarting invalidates old tokens.
    restarted=make_review_demo_app(settings,b'x'*32,{'catalog':CatalogReads(None),'connection':db})
    assert TestClient(restarted,base_url='http://127.0.0.1').get('/v1/session',headers={'Authorization':'Bearer '+token}).status_code==401
    assert db.execute('SELECT count(*) FROM review_case').fetchone()[0]==0
