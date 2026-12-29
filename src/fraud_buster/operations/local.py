"""Explicit local container profile; shared OIDC and loopback-local rules stay intact."""
import os
import re
from pathlib import Path
import psycopg
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fraud_buster.operations.startup import load_settings
from fraud_buster.api.app import create_app
from fraud_buster.api.catalog import CatalogReads
from fraud_buster.api.connections import HttpConnections
from fraud_buster.api.demo_auth import register_demo_auth
from fraud_buster.contracts.errors import IntegrityFailure


def verify_external_raw(settings):
    if settings.get('external_raw'):
        root=Path(settings['raw_root'])
        if not os.access(root,os.R_OK|os.X_OK):raise ValueError('External raw directory is unreadable')
        # Open as the current application UID, without modifying or qualifying sources.
        with os.scandir(root) as entries:next(entries,None)


def load_local_settings(env:dict[str,str])->tuple[dict[str,object],bytes]:
    if env.get('FRAUD_BUSTER_LOCAL_DEMO')!='true':raise ValueError('Local startup requires explicit FRAUD_BUSTER_LOCAL_DEMO=true')
    for flag in ('FRAUD_BUSTER_EXTERNAL_RAW','FRAUD_BUSTER_SEED_DEMO','FRAUD_BUSTER_REAL_DEMO'):
        if env.get(flag,'true' if flag=='FRAUD_BUSTER_SEED_DEMO' else 'false') not in ('true','false'):
            raise ValueError(f'{flag} must be true or false')
    external=env.get('FRAUD_BUSTER_EXTERNAL_RAW')=='true';seed=env.get('FRAUD_BUSTER_SEED_DEMO','true')=='true'
    if external and seed:raise ValueError('External raw data requires disabling fictional seeding')
    real=env.get('FRAUD_BUSTER_REAL_DEMO')=='true'
    if real and (not external or seed or not re.fullmatch('[a-f0-9]{40}',env.get('FRAUD_BUSTER_BUILD_COMMIT',''))):
        raise ValueError('Real demo requires external sources, no fictional seeding and a pinned build commit')
    root=Path(env.get('FRAUD_BUSTER_SECRET_ROOT','/srv/fraud_buster/secrets'))/'identity'
    # Unit/operator settings can name a populated secret directory directly.
    if not root.exists():root=root.parent
    values=dict(env)
    values.update({'FRAUD_BUSTER_LOCAL_DEMO':'false','FRAUD_BUSTER_REAL_DEMO':'false','FRAUD_BUSTER_AUTH_MODE':'oidc',
        'FRAUD_BUSTER_OIDC_ISSUER':'https://local.fraud-buster.invalid','FRAUD_BUSTER_OIDC_AUDIENCE':'fraud-buster-local',
        'FRAUD_BUSTER_OIDC_JWKS_URL':'https://local.fraud-buster.invalid/keys',
        'FRAUD_BUSTER_CURSOR_SECRET_FILE':str(root/'cursor_secret')})
    if 'DATABASE_URL' not in env:values['DATABASE_URL_FILE']=str(root/'database_url')
    settings,secret=load_settings(values)
    settings.update(local_demo=True,seed_demo=seed,external_raw=external,signing_key=root/'signing_key',
                    require_worker=True,migrations_root=Path(env.get('FRAUD_BUSTER_MIGRATIONS_ROOT','/app/migrations')))
    settings.update(real_demo=real,build_commit=env.get('FRAUD_BUSTER_BUILD_COMMIT'))
    if real:
        from fraud_buster.operations.real_demo import profile
        settings['demo_cohort']='hhs-demo-'+profile(settings)['end_month']
    verify_external_raw(settings)
    return settings,secret


def make_local_app(settings,secret,services,private_key=None):
    if settings.get('local_demo') is not True:raise ValueError('Local factory requires explicit local settings')
    if private_key is None:private_key=load_pem_private_key(Path(settings['signing_key']).read_bytes(),password=None)
    api_services=dict(services,cursor_secret=secret,signing_key_resolver=lambda _:private_key.public_key())
    connections=HttpConnections(services)
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=["localhost","127.0.0.1","[::1]"],www_redirect=False)
    @app.exception_handler(RequestValidationError)
    async def invalid(request,exc):return JSONResponse({'code':'invalid_input','message':'Request fields are invalid'},status_code=400)
    @app.get('/health/live')
    def live():return {'state':'live'}
    @app.get('/health/ready')
    def ready():
        try:
            verify_external_raw(settings)
            from fraud_buster.operations.demo_seed import verify_local_receipt
            with connections.acquire() as connection:
                if 'migrations_root' in settings:
                    from fraud_buster.operations.bootstrap import verify_migrations
                    verify_migrations(connection,settings)
                verify_local_receipt(connection,settings)
                if settings.get('require_worker') and not worker_available(connection):raise ValueError('Local worker is unavailable')
            return {'state':'ready','fictional':not settings.get('real_demo',False)}
        except (psycopg.Error,OSError,ValueError,IntegrityFailure):
            return JSONResponse({'state':'unavailable','dependency':'local_bootstrap'},status_code=503)
    register_demo_auth(app,settings,private_key,services)
    app.mount('/',create_app(settings,api_services))
    return app


def create_local_application():
    settings,secret=load_local_settings(dict(os.environ))
    factory=lambda:psycopg.connect(settings['database_url'].get_secret_value(),autocommit=True)
    return make_local_app(settings,secret,{'catalog':CatalogReads(None),'connection_factory':factory})


def worker_available(connection):
    row=connection.execute("SELECT observed_at>now()-interval '120 seconds' FROM local_worker_heartbeat WHERE worker_id='query-export'").fetchone()
    return bool(row and row[0])


def worker_health():
    settings,_=load_local_settings(dict(os.environ))
    with psycopg.connect(settings['database_url'].get_secret_value(),autocommit=True) as connection:
        if not worker_available(connection):raise ValueError('Local worker heartbeat is unavailable')


if __name__=='__main__':worker_health()
