"""Composition root with safe versioned errors and server-generated request IDs."""
from uuid import uuid4
import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from fraud_buster.api.auth import Authenticator
from fraud_buster.api.connections import HttpConnections
from fraud_buster.api.read_routes import register_reads
from fraud_buster.contracts.errors import FraudBusterError


def create_app(settings:dict[str,object],services:dict[str,object])->FastAPI:
    from fraud_buster.cases.independent import FilePersonAuthority
    if settings.get("person_authority_file"):
        settings["person_authority"]=FilePersonAuthority(settings["person_authority_file"])
    elif services.get("person_authority") is not None:
        settings["person_authority"]=services["person_authority"]
    auth=Authenticator(settings,services)
    secret=services.get('cursor_secret')
    if not isinstance(secret,bytes) or len(secret)<32: raise ValueError('Cursor signing secret must contain at least 32 bytes')
    catalog=services['catalog']
    connections=HttpConnections(services)
    app=FastAPI(title='Fraud Buster',version='1',docs_url=None,redoc_url=None)
    app.state.auth=auth;app.state.services=services;app.state.settings=settings

    @app.middleware('http')
    async def request_identity(request,call_next):
        request.state.request_id=str(uuid4())
        try:
            with connections.acquire() as connection:
                request.state.connection=connection
                request.state.catalog=catalog.bind(connection,settings)
                response=await call_next(request)
        except psycopg.Error:
            response=error(request,'dependency_unavailable','Catalog is temporarily unavailable',503,True)
        response.headers['X-Request-ID']=request.state.request_id
        return response

    def error(request,code,message,status,retryable=False):
        identity=getattr(request.state,'request_id',str(uuid4()))
        return JSONResponse({'code':code,'message':message,'request_id':identity,'retryable':retryable},
            status_code=status,headers={'X-Request-ID':identity,'Cache-Control':'no-store'})

    @app.exception_handler(FraudBusterError)
    async def domain(request,exc): return error(request,exc.code,str(exc),exc.http_status)

    @app.exception_handler(ValueError)
    @app.exception_handler(RequestValidationError)
    async def invalid(request,exc): return error(request,'invalid_input','Request fields are invalid',400)

    @app.exception_handler(psycopg.Error)
    async def database(request,exc): return error(request,'dependency_unavailable','Catalog is temporarily unavailable',503,True)

    @app.exception_handler(HTTPException)
    async def protocol(request,exc): return error(request,'not_found' if exc.status_code==404 else 'invalid_input','Request is unavailable',exc.status_code)

    @app.exception_handler(Exception)
    async def unexpected(request,exc): return error(request,'internal_failure','Request could not be completed',500)

    register_reads(app,catalog,auth,secret)
    from fraud_buster.api.write_routes import register_writes
    register_writes(app,auth)
    from fraud_buster.api.worklist_routes import register_worklist
    register_worklist(app,auth,secret)
    from fraud_buster.oig.workspace import register as register_oig
    register_oig(app,auth,secret)
    from fraud_buster.api.case_routes import register_cases
    register_cases(app,auth)
    from fraud_buster.automation.intake import register_intake
    register_intake(app,auth)
    from fraud_buster.automation.preparation import register_preparation
    register_preparation(app,auth)
    from fraud_buster.automation.metrics_routes import register_metrics
    register_metrics(app,auth)
    from fraud_buster.automation.brief_routes import register_briefs
    register_briefs(app,auth)
    from fraud_buster.automation.links import register_links
    register_links(app,auth)
    from fraud_buster.api.payment_routes import register_payments
    register_payments(app,auth)
    from fraud_buster.api.request_routes import register_requests
    register_requests(app,auth)
    from fraud_buster.api.record_routes import register_records
    register_records(app,auth)
    from fraud_buster.api.linkage_routes import register_linkage
    register_linkage(app,auth)
    from fraud_buster.api.cluster_routes import register_clusters
    register_clusters(app,auth)
    from fraud_buster.api.provider_routes import register_providers
    register_providers(app,auth)
    from fraud_buster.api.independent_routes import register_independent
    register_independent(app,auth)
    from fraud_buster.playbook.draft_routes import register_drafts
    register_drafts(app,auth)
    from fraud_buster.playbook.followup_routes import register_followup
    register_followup(app,auth)
    from fraud_buster.deep_dive.routes import register_deep_dive
    register_deep_dive(app,auth)
    return app
