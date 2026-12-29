"""The actual-data demo is an explicitly unqualified, loopback-only composition."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from tests.unit.operations.test_startup import environment


def config(tmp_path):
    env=environment(tmp_path)
    database=tmp_path/'database';database.write_text('postgresql://demo@127.0.0.1:55493/fraud_buster_epic93');database.chmod(0o600)
    secret=tmp_path/'cursor';secret.chmod(0o600)
    owner=tmp_path/'owner.json';owner.write_text(json.dumps({'purpose':'epic93-owned-isolated-ui-demo','owner_uid':__import__('os').getuid(),'host':'127.0.0.1','port':55493,'database':'fraud_buster_epic93'}))
    for key in ['DATABASE_URL','FRAUD_BUSTER_AUTH_MODE','FRAUD_BUSTER_BIND','FRAUD_BUSTER_OIDC_ISSUER','FRAUD_BUSTER_OIDC_AUDIENCE','FRAUD_BUSTER_OIDC_JWKS_URL','FRAUD_BUSTER_CURSOR_SECRET_FILE','PATH']:env.pop(key)
    return {'contract_version':1,'actual_public_data':True,'settings':env,'database_url_file':str(database),'cursor_secret_file':str(secret),'owner_file':str(owner),'receipt_path':str(tmp_path/'receipt.json'),'provider_source_roots':[env['HHS_DATA_ROOT']]}


def test_config_requires_opt_in_fixed_bind_isolation_and_explicit_settings(tmp_path,monkeypatch):
    from fraud_buster.operations.review_demo import load_demo_config
    cfg=config(tmp_path);path=tmp_path/'config.json'
    def load(value):path.write_text(json.dumps(value));return load_demo_config(path)
    settings,secret=load(cfg)
    assert settings['bind']=='127.0.0.1' and settings['external_raw'] and not settings['seed_demo']
    assert settings['demo_cohort']=='hhs-screen-2026-12-11' and settings['require_worker'] and len(secret)==32
    assert settings['migrations_root']==Path('migrations').resolve()
    monkeypatch.setenv('FRAUD_BUSTER_PERSON_AUTHORITY_FILE','/private/genuine-persons.json')
    assert 'person_authority_file' not in load(cfg)[0]
    for change in [{'actual_public_data':False},{'unknown':True},{'port':8080},{'cohort':'other'},{'schema':'public'},{'settings':cfg['settings']|{'FRAUD_BUSTER_BIND':'0.0.0.0'}},{'settings':cfg['settings']|{'FRAUD_BUSTER_PERSON_AUTHORITY_FILE':'/private/people'}}]:
        with pytest.raises(ValueError):load(cfg|change)
    for field in ['database_url_file','cursor_secret_file','owner_file']:
        with pytest.raises(ValueError):load(cfg|{field:str(tmp_path/'missing')})
    Path(cfg['database_url_file']).write_text('postgresql://demo@127.0.0.1:5432/postgres')
    with pytest.raises(ValueError):load(cfg)


def app_settings(tmp_path):
    from fraud_buster.operations.review_demo import load_demo_config
    path=tmp_path/'config.json';path.write_text(json.dumps(config(tmp_path)));return load_demo_config(path)


def test_factory_guards_hosts_clients_claims_and_keeps_authority_absent(tmp_path,monkeypatch):
    import jwt
    from fraud_buster.operations.review_demo import make_review_demo_app
    settings,secret=app_settings(tmp_path);original=dict(settings)
    settings['person_authority_file']='/private/people';settings['person_authority']=object()
    services={'catalog':SimpleNamespace(),'connection_factory':lambda:None,'person_authority':object()}
    app=make_review_demo_app(settings,secret,services)
    assert settings['person_authority_file']=='/private/people' and services['person_authority'] is not None
    assert 'person_authority' not in app.state.api.state.settings and 'person_authority_file' not in app.state.api.state.settings
    local=TestClient(app,base_url='http://127.0.0.1',client=('127.0.0.1',50000))
    cfg=local.get('/v1/demo/config').json()
    assert cfg['data_provenance']=='actual_public_hhs' and cfg['workflow_mode']=='demonstration'
    assert cfg['independent_human_review'] is False and cfg['fictional'] is False and cfg['starting_points'] is None
    for persona in ['analyst','reviewer']:
        response=local.post('/v1/demo/session',json={'persona':persona});assert response.status_code==200
        claims=jwt.decode(response.json()['access_token'],options={'verify_signature':False})
        assert claims['exp']-claims['iat']==1800
        assert claims['roles']==[persona] and claims['sub']=='actual-demo-'+persona
        assert claims['data_scopes']==[{'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','cohort':'hhs-screen-2026-12-11'}]
        assert not any('person' in k for k in claims)
    for body in [{'persona':'administrator'},{'persona':'analyst','roles':['administrator']},{'persona':'analyst','data_scopes':[]}]:
        assert local.post('/v1/demo/session',json=body).status_code==400
    assert local.get('/v1/demo/config',headers={'Host':'evil.example'}).status_code==400
    remote=TestClient(app,base_url='http://127.0.0.1',client=('192.0.2.9',50000))
    for endpoint in ['/v1/demo/config','/v1/demo/session']:
        response=remote.post(endpoint,json={'persona':'analyst'},headers={'X-Forwarded-For':'127.0.0.1'}) if endpoint.endswith('session') else remote.get(endpoint,headers={'X-Forwarded-For':'127.0.0.1'})
        assert response.status_code==403
    for changes in [{'actual_public_data':False},{'bind':'localhost'},{'seed_demo':True},{'external_raw':False},{'auth_mode':'local'}]:
        with pytest.raises(ValueError):make_review_demo_app(original|changes,secret,services)


def test_ready_requires_native_intake_migrations_and_worker_and_hides_private_errors(tmp_path,monkeypatch):
    from fraud_buster.operations import review_demo as module
    from fraud_buster.api.connections import HttpConnections
    from contextlib import contextmanager
    settings,secret=app_settings(tmp_path);calls=[];failure={'stage':None}
    @contextmanager
    def acquire(self):yield 'connection'
    monkeypatch.setattr(HttpConnections,'acquire',acquire)
    def verify(db,path,actor,settings):
        calls.append(('intake',db,path,actor,settings))
        if failure['stage']=='intake':raise ValueError('/private/source credential')
        return {'selection_id':'a'*64,'counts':{'accepted':24,'duplicate':0,'failed':0}}
    def migrations(db,settings):
        calls.append(('migrations',db))
        if failure['stage']=='migrations':raise ValueError('/private/migrations')
    monkeypatch.setattr(module,'verify_migrations',migrations)
    monkeypatch.setattr(module,'worker_available',lambda db:failure['stage']!='worker')
    client=TestClient(module.make_review_demo_app(settings,secret,{'catalog':SimpleNamespace(),'connection_factory':lambda:None},receipt_verifier=verify),base_url='http://127.0.0.1',client=('127.0.0.1',1))
    assert client.get('/health/live').json()=={'state':'live'}
    assert client.get('/health/ready').status_code==200
    assert calls[-1][0]=='intake' and calls[-1][3]['data_scopes'][0]['cohort']=='hhs-screen-2026-12-11'
    for stage in ['intake','migrations','worker']:
        failure['stage']=stage;response=client.get('/health/ready');assert response.status_code==503 and '/private/' not in response.text
    failure['stage']=None;assert client.get('/health/ready').status_code==200


def test_frontend_is_optional_and_registered_after_real_api_routes(tmp_path,monkeypatch):
    from fraud_buster.operations.review_demo import make_review_demo_app
    settings,secret=app_settings(tmp_path);front=tmp_path/'dist';front.mkdir();(front/'index.html').write_text('<h1>Compiled app</h1>')
    client=TestClient(make_review_demo_app(settings|{'frontend_root':front},secret,{'catalog':SimpleNamespace(),'connection_factory':lambda:None}),base_url='http://127.0.0.1',client=('127.0.0.1',1))
    assert 'Compiled app' in client.get('/').text
    assert client.get('/v1/demo/config').json()['data_provenance']=='actual_public_hhs'
    assert client.get('/__test__/seed').status_code==404
    with pytest.raises(ValueError):make_review_demo_app(settings|{'frontend_root':tmp_path/'missing'},secret,{'catalog':None,'connection_factory':lambda:None})


def test_connection_factory_pins_schema_on_every_acquisition_and_closes_on_error(tmp_path,monkeypatch):
    from fraud_buster.operations import review_demo as module
    settings,secret=app_settings(tmp_path);created=[]
    class Connection:
        def execute(self,sql,params):self.params=params
        def close(self):self.closed=True
    def connect(*args,**kwargs):c=Connection();created.append(c);return c
    monkeypatch.setattr(module.psycopg,'connect',connect)
    factory=module.connection_factory(settings|{'schema':'review_demo_93'})
    assert factory() is not factory() and all(c.params==('"review_demo_93", pg_catalog',) for c in created)
    def broken(self,*args):raise ValueError('schema unavailable')
    monkeypatch.setattr(Connection,'execute',broken)
    with pytest.raises(ValueError):factory()
    assert created[-1].closed


def test_cli_dispatch_uses_fixed_loopback_and_disables_proxy_headers(tmp_path,monkeypatch):
    from fraud_buster.operations import review_demo as module
    import uvicorn
    settings,secret=app_settings(tmp_path);calls=[]
    monkeypatch.setattr(module,'load_demo_config',lambda path:(settings,secret))
    monkeypatch.setattr(module,'make_review_demo_app',lambda *args,**kwargs:'app')
    monkeypatch.setattr(uvicorn,'run',lambda app,**kwargs:calls.append((app,kwargs)))
    assert module.main(['--config',str(tmp_path/'config.json')])==0
    assert calls[0][1]['host']=='127.0.0.1' and calls[0][1]['proxy_headers'] is False and calls[0][1]['port']==8093
    monkeypatch.setattr(module,'load_demo_config',lambda path:(_ for _ in ()).throw(ValueError('/private/credential')))
    assert module.main(['--config',str(tmp_path/'config.json')])==2


def test_bounded_scopes_and_other_configuration_failures(tmp_path):
    from fraud_buster.operations.review_demo import load_demo_config,_scopes
    cfg=config(tmp_path);path=tmp_path/'config.json'
    def load(value):path.write_text(json.dumps(value));return load_demo_config(path)
    primary={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','cohort':'hhs-screen-2026-12-11'}
    contextual=[primary,primary|{'dataset':'enrollment','provider_role':'provider'},primary|{'dataset':'revoked','program':'Medicare','provider_role':'provider'}]
    assert len(load(cfg|{'data_scopes':contextual})[0]['demo_data_scopes'])==3
    for scopes in [[],{},[primary,primary],[primary|{'cohort':'fictional'}],[primary|{'dataset':'arbitrary'}],[primary|{'extra':'field'}],[primary|{'dataset':[]}],[contextual[1]]]:
        with pytest.raises(ValueError):_scopes(scopes)
    for change in [{'schema':'pg_catalog'},{'schema':'a";bad'},{'schema':5},{'port':True},{'provider_source_roots':[]},{'provider_source_roots':['relative']},{'settings':None}]:
        with pytest.raises(ValueError):load(cfg|change)
    front=tmp_path/'dist';front.mkdir();(front/'index.html').write_text('compiled')
    assert load(cfg|{'frontend_root':str(front),'schema':'demo_93'})[0]['schema']=='demo_93'
    Path(cfg['cursor_secret_file']).chmod(0o644)
    with pytest.raises(ValueError):load(cfg)
    Path(cfg['cursor_secret_file']).chmod(0o600)
    link=tmp_path/'link';link.symlink_to(Path(cfg['database_url_file']))
    with pytest.raises(ValueError):load(cfg|{'database_url_file':str(link)})
    path.write_text('x'*65537)
    with pytest.raises(ValueError,match='oversized'):load_demo_config(path)


def test_worker_lifecycle_reuses_settings_factory_and_stops_with_app(tmp_path,monkeypatch):
    from threading import Event
    from fraud_buster.operations import review_demo as module,worker
    settings,secret=app_settings(tmp_path);started=Event();stopped=Event();factory=lambda:None
    def run_worker(*,settings,stop,connection_factory):
        assert settings['seed_demo'] is False and connection_factory is factory
        started.set();stop.wait(5);stopped.set()
    monkeypatch.setattr(worker,'main',run_worker)
    app=module.make_review_demo_app(settings,secret,{'catalog':SimpleNamespace(),'connection_factory':factory},managed_worker=True)
    with TestClient(app,base_url='http://127.0.0.1'):
        assert started.wait(2)
    assert stopped.wait(2)


def test_native_receipt_verifier_is_the_default_health_dependency(tmp_path,monkeypatch):
    import sys
    from contextlib import contextmanager
    from fraud_buster.operations import review_demo as module
    from fraud_buster.api.connections import HttpConnections
    settings,secret=app_settings(tmp_path);calls=[]
    @contextmanager
    def acquire(self):yield 'db'
    monkeypatch.setattr(HttpConnections,'acquire',acquire)
    monkeypatch.setitem(sys.modules,'fraud_buster.operations.screening_intake',SimpleNamespace(verify_intake_receipt=lambda *args:calls.append(args)))
    monkeypatch.setattr(module,'verify_migrations',lambda *args:None)
    monkeypatch.setattr(module,'worker_available',lambda db:True)
    client=TestClient(module.make_review_demo_app(settings,secret,{'catalog':SimpleNamespace(),'connection_factory':lambda:None}),base_url='http://127.0.0.1')
    assert client.get('/health/ready').status_code==200 and calls[0][0]=='db'
    # Invalid and absent peer addresses never become loopback via forwarded headers.
    for peer in [('testclient',1),None]:
        client=TestClient(client.app,base_url='http://127.0.0.1',client=peer)
        assert client.get('/v1/demo/config').status_code==403
