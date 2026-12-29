"""Opt-in actual public data with explicitly unqualified demonstration actions.

This launcher never migrates, imports or seeds data. The trusted local operator
must prepare an isolated runtime and native screening receipt before readiness.
"""
import argparse
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
from threading import Event, Thread
from urllib.parse import urlsplit
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
import jwt
import psycopg
from pydantic import BaseModel, ConfigDict
from starlette.middleware.trustedhost import TrustedHostMiddleware

from fraud_buster.api.app import create_app
from fraud_buster.api.catalog import CatalogReads
from fraud_buster.api.connections import HttpConnections
from fraud_buster.contracts.errors import FraudBusterError
from fraud_buster.operations.bootstrap import verify_migrations
from fraud_buster.operations.local import verify_external_raw, worker_available
from fraud_buster.operations.startup import load_settings

_COHORT = 'hhs-screen-2026-12-11'
_PRIMARY = ('hcpcs', 'Medicaid', 'billing')
_ALLOWED_SCOPES = {_PRIMARY, ('enrollment', 'Medicaid', 'provider'), ('revoked', 'Medicare', 'provider')}
_ENV_FIELDS = {'HHS_DATA_ROOT', 'FRAUD_BUSTER_BUILD_ROOT', 'FRAUD_BUSTER_ARTIFACT_ROOT',
    'FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT', 'FRAUD_BUSTER_SPILL_LIMIT', 'FRAUD_BUSTER_ANALYTICS_THREADS',
    'FRAUD_BUSTER_BUILD_CONCURRENCY', 'FRAUD_BUSTER_QUERY_TIMEOUT_SECONDS', 'FRAUD_BUSTER_QUERY_ROW_LIMIT',
    'FRAUD_BUSTER_QUERY_OUTPUT_LIMIT'}
_REPO = Path(__file__).resolve().parents[3]


def _path(value, *, directory=False, exists=True, external=True):
    if not isinstance(value, str):raise ValueError('Expected an absolute configured path')
    path = Path(value)
    if not path.is_absolute() or path.resolve() != path or (external and path.is_relative_to(_REPO)):
        raise ValueError('Configured paths must be canonical and external to the checkout')
    if exists and not (path.is_dir() if directory else path.is_file()):
        raise ValueError('Configured path is unavailable')
    return path


def _scopes(values=None):
    if values is None:values = [dict(zip(('dataset','program','provider_role'), _PRIMARY), cohort=_COHORT)]
    if not isinstance(values, list) or not 1 <= len(values) <= len(_ALLOWED_SCOPES):
        raise ValueError('Demo scopes are outside the approved bounded profile')
    result=[];seen=set()
    for scope in values:
        if not isinstance(scope, dict) or set(scope) != {'dataset','program','provider_role','cohort'} or any(not isinstance(v,str) for v in scope.values()):
            raise ValueError('Demo scope fields are invalid')
        identity=tuple(scope[k] for k in ('dataset','program','provider_role'))
        if identity not in _ALLOWED_SCOPES or scope['cohort'] != _COHORT or identity in seen:
            raise ValueError('Demo scopes are outside the approved profile')
        seen.add(identity);result.append(dict(scope))
    if _PRIMARY not in seen:raise ValueError('The original screening scope is required')
    return result


def load_demo_config(config_path):
    """Read a strict operator-only JSON file; never inherit process authority."""
    path=Path(config_path)
    if path.stat().st_size > 64*1024:raise ValueError('Demo configuration is oversized')
    value=json.loads(path.read_text())
    allowed={'contract_version','actual_public_data','settings','database_url_file','cursor_secret_file',
        'owner_file','receipt_path','provider_source_roots','cohort','schema','port','frontend_root','data_scopes'}
    if not isinstance(value, dict) or set(value)-allowed or value.get('contract_version') != 1 or value.get('actual_public_data') is not True:
        raise ValueError('Actual public data demonstration requires explicit opt-in')
    env=value.get('settings')
    if not isinstance(env, dict) or set(env)-_ENV_FIELDS:raise ValueError('Unsupported demo settings')
    if value.get('cohort',_COHORT) != _COHORT:raise ValueError('Unsupported demo cohort')
    schema=value.get('schema')
    if schema is not None and (not isinstance(schema,str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,62}',schema) or schema in {'public','information_schema'} or schema.startswith('pg_')):
        raise ValueError('A dedicated named schema is required')
    database_file=_path(value.get('database_url_file'));cursor_file=_path(value.get('cursor_secret_file'))
    if any(p.stat().st_mode & 0o077 for p in (database_file,cursor_file)):
        raise ValueError('Demo secret files must have private permissions')
    database=database_file.read_text().strip();dsn=urlsplit(database)
    if dsn.scheme not in {'postgres','postgresql'} or dsn.hostname != '127.0.0.1' or dsn.query or dsn.fragment:
        raise ValueError('The demo database must use an explicit isolated loopback DSN')
    if schema is None:
        owner=json.loads(_path(value.get('owner_file')).read_text())
        if not isinstance(owner,dict) or any(owner.get(k)!=expected for k,expected in {
            'purpose':'epic93-owned-isolated-ui-demo','owner_uid':os.getuid(),'host':'127.0.0.1',
            'port':55493,'database':'fraud_buster_epic93'}.items()) or dsn.port != 55493 or dsn.path != '/fraud_buster_epic93':
            raise ValueError('Database ownership metadata does not match the isolated runtime')
    port=value.get('port',8093)
    if type(port) is not int or not 1024 <= port <= 65535 or port == 8080:raise ValueError('Invalid dedicated demo API port')
    settings,secret=load_settings(dict(env, DATABASE_URL=database,FRAUD_BUSTER_AUTH_MODE='oidc',
        FRAUD_BUSTER_BIND='127.0.0.1',FRAUD_BUSTER_OIDC_ISSUER='https://actual-demo.fraud-buster.invalid',
        FRAUD_BUSTER_OIDC_AUDIENCE='fraud-buster-actual-demo',FRAUD_BUSTER_OIDC_JWKS_URL='https://actual-demo.fraud-buster.invalid/keys',
        FRAUD_BUSTER_CURSOR_SECRET_FILE=str(cursor_file)))
    for field in ('raw_root','build_root','artifact_root'):_path(str(settings[field]),directory=True)
    source_roots=value.get('provider_source_roots')
    if not isinstance(source_roots,list) or not 1 <= len(source_roots) <= 8:raise ValueError('Explicit bounded provider source roots are required')
    settings.update(actual_public_data=True,local_demo=True,seed_demo=False,external_raw=True,require_worker=True,
        demo_cohort=_COHORT,cohort=_COHORT,demo_data_scopes=_scopes(value.get('data_scopes')),
        provider_source_roots=[_path(root,directory=True) for root in source_roots],
        intake_receipt=_path(value.get('receipt_path'),exists=False),schema=schema,port=port,
        migrations_root=_REPO/'migrations')
    if value.get('frontend_root') is not None:settings['frontend_root']=_path(value['frontend_root'],directory=True,external=False)
    verify_external_raw(settings)
    return settings,secret


def connection_factory(settings):
    """Pin an optional isolated schema on every API/worker connection."""
    def connect():
        connection=psycopg.connect(settings['database_url'].get_secret_value(),autocommit=True,connect_timeout=5)
        try:
            if settings.get('schema'):
                connection.execute("SELECT set_config('search_path',%s,false)",(f'"{settings["schema"]}", pg_catalog',))
            return connection
        except BaseException:
            connection.close();raise
    return connect


class _Session(BaseModel):
    model_config=ConfigDict(extra='forbid')
    persona: str


def make_review_demo_app(settings, secret, services, private_key=None, *, receipt_verifier=None, managed_worker=False):
    """Compose the native API; trusted tests can inject the receipt verifier only."""
    if (settings.get('actual_public_data') is not True or settings.get('bind') != '127.0.0.1'
        or settings.get('seed_demo') is not False or settings.get('external_raw') is not True or settings.get('auth_mode') != 'oidc'):
        raise ValueError('The actual-data profile requires opt-in, literal loopback and no fictional seeding')
    # The fixed demo profile can never inherit a real person's qualification.
    settings={k:v for k,v in settings.items() if k not in {'person_authority','person_authority_file'}}
    services={k:v for k,v in services.items() if k != 'person_authority'}
    settings['demo_data_scopes']=_scopes(settings.get('demo_data_scopes'))
    private_key=private_key or rsa.generate_private_key(public_exponent=65537,key_size=2048)
    api=create_app(settings,dict(services,cursor_secret=secret,signing_key_resolver=lambda _:private_key.public_key()))
    connections=HttpConnections(services)
    actor={'sub':'actual-demo-health','roles':['analyst'],'data_scopes':settings['demo_data_scopes']}
    @asynccontextmanager
    async def lifespan(app):
        stop=Event();thread=None
        if managed_worker:
            from fraud_buster.operations.worker import main as run_worker
            thread=Thread(target=run_worker,kwargs={'settings':settings,'stop':stop,'connection_factory':services['connection_factory']},daemon=True,name='actual-demo-query-export')
            thread.start()
        try:yield
        finally:
            stop.set()
            if thread is not None:thread.join(timeout=5)
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    app.state.api=api
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','[::1]'],www_redirect=False)
    def envelope(**body):return {'contract_version':1,'request_id':str(uuid4()),**body}
    def local_client(request):
        try:return request.client is not None and ipaddress.ip_address(request.client.host).is_loopback
        except ValueError:return False
    @app.exception_handler(RequestValidationError)
    async def invalid(request,exc):return JSONResponse(envelope(code='invalid_input',message='Request fields are invalid'),status_code=400)
    @app.get('/health/live')
    def live():return {'state':'live'}
    @app.get('/health/ready')
    def ready():
        try:
            verify_external_raw(settings)
            verifier=receipt_verifier
            if verifier is None:
                from fraud_buster.operations.screening_intake import verify_intake_receipt
                verifier=verify_intake_receipt
            with connections.acquire() as connection:
                verify_migrations(connection,settings)
                verifier(connection,settings['intake_receipt'],actor,settings)
                if not worker_available(connection):raise ValueError('Demo worker is unavailable')
            return {'state':'ready','data_provenance':'actual_public_hhs','workflow_mode':'demonstration','independent_human_review':False}
        except (psycopg.Error,OSError,ValueError,FraudBusterError):
            return JSONResponse({'state':'unavailable','dependency':'actual_data_intake'},status_code=503)
    @app.get('/v1/demo/config')
    def config(request:Request):
        if not local_client(request):return JSONResponse(envelope(code='forbidden',message='Loopback client required'),status_code=403)
        return JSONResponse(envelope(enabled=True,personas=['analyst','reviewer'],fictional=False,seeded=False,
            starting_points=None,data_provenance='actual_public_hhs',workflow_mode='demonstration',independent_human_review=False),headers={'Cache-Control':'no-store'})
    @app.post('/v1/demo/session')
    def session(request:Request,body:_Session):
        if not local_client(request):return JSONResponse(envelope(code='forbidden',message='Loopback client required'),status_code=403)
        if body.persona not in ('analyst','reviewer'):return JSONResponse(envelope(code='invalid_input',message='Choose a configured demonstration persona'),status_code=400)
        now=datetime.now(timezone.utc);expiry=now+timedelta(minutes=30)
        token=jwt.encode({'iss':settings['oidc_issuer'],'aud':settings['oidc_audience'],'sub':'actual-demo-'+body.persona,
            'iat':now,'exp':expiry,'roles':[body.persona],'data_scopes':settings['demo_data_scopes']},private_key,algorithm='RS256',headers={'kid':'actual-demo-ephemeral'})
        return JSONResponse(envelope(access_token=token,expires_at=expiry.isoformat()),headers={'Cache-Control':'no-store'})
    # Keep the native API's middleware and /v1 paths while allowing static assets
    # after every API route. The outer mount's root_path is not an API prefix.
    async def native_api(scope,receive,send):
        await api(dict(scope,root_path=scope.get('app_root_path','')),receive,send)
    app.mount('/v1',native_api)
    if settings.get('frontend_root'):
        root=Path(settings['frontend_root'])
        if not root.is_dir() or not (root/'index.html').is_file():raise ValueError('Compiled frontend is unavailable')
        app.mount('/',StaticFiles(directory=root,html=True),name='compiled-frontend')
    return app


def main(argv=None):
    parser=argparse.ArgumentParser(description='Run an isolated actual-public-data workflow demonstration')
    parser.add_argument('--config',required=True,type=Path)
    args=parser.parse_args(argv)
    try:
        settings,secret=load_demo_config(args.config)
        app=make_review_demo_app(settings,secret,{'catalog':CatalogReads(None),'connection_factory':connection_factory(settings)},managed_worker=True)
    except (OSError,ValueError):
        print('Actual-data demo configuration is invalid or unavailable')
        return 2
    import uvicorn
    uvicorn.run(app,host='127.0.0.1',port=settings.get('port',8093),proxy_headers=False,access_log=False)
    return 0


if __name__=='__main__':raise SystemExit(main())
