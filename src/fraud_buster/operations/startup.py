"""Shared service startup: explicit validated settings and file-mounted secrets."""
import os
import json
from pathlib import Path
import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fraud_buster.runtime.config import validate_settings,_REQUIRED,_DEFAULTS,_OIDC
from fraud_buster.api.app import create_app
from fraud_buster.api.catalog import CatalogReads


def load_settings(env):
    if env.get("FRAUD_BUSTER_LOCAL_DEMO", "false") != "false" or env.get("FRAUD_BUSTER_REAL_DEMO", "false") != "false":
        raise ValueError("Shared startup refuses local demo configuration")
    if env.get('FRAUD_BUSTER_HOST_ROOTS_JSON'):
        from fraud_buster.operations.host_paths import check_attestation
        check_attestation(json.loads(env['FRAUD_BUSTER_HOST_ROOTS_JSON']))
    values={k:v for k,v in env.items() if k in _REQUIRED|_DEFAULTS.keys()|_OIDC}
    if env.get('DATABASE_URL_FILE'):
        values['DATABASE_URL']=Path(env['DATABASE_URL_FILE']).read_text().strip()
    settings=validate_settings(values)
    if env.get('FRAUD_BUSTER_PERSON_AUTHORITY_FILE'):
        settings['person_authority_file']=env['FRAUD_BUSTER_PERSON_AUTHORITY_FILE']
    if env.get('FRAUD_BUSTER_ROUTING_POLICY_FILE'):
        from fraud_buster.automation.routing import policy
        settings['routing_policy']=json.loads(Path(env['FRAUD_BUSTER_ROUTING_POLICY_FILE']).read_text())
        policy(settings)
    if env.get('FRAUD_BUSTER_DRAFT_TRIAL_FILE'):
        settings['draft_trial_file']=env['FRAUD_BUSTER_DRAFT_TRIAL_FILE']
    if settings['auth_mode']!='oidc':raise ValueError('Shared service entrypoint requires OIDC')
    secret=Path(env['FRAUD_BUSTER_CURSOR_SECRET_FILE']).read_bytes()
    if len(secret)<32:raise ValueError('Cursor signing secret must contain at least 32 bytes')
    return settings,secret


def make_app(settings,secret,connection_factory):
    application=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    @application.get('/health/live')
    def live():return {'state':'live'}
    @application.get('/health/ready')
    def ready():
        try:
            with connection_factory() as db:
                db.execute('SELECT snapshot_id FROM snapshot LIMIT 1')
            return {'state':'ready'}
        except psycopg.Error:
            return JSONResponse({'state':'unavailable','dependency':'catalog'},status_code=503)
    application.mount('/',create_app(settings,{'catalog':CatalogReads(None),'cursor_secret':secret,'connection_factory':connection_factory}))
    return application


def application():
    settings,secret=load_settings(os.environ)
    return make_app(settings,secret,lambda:psycopg.connect(settings['database_url'].get_secret_value(),autocommit=True))
