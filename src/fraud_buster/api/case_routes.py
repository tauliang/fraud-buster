"""Authenticated case decisions and durable export request/download routes."""
from fastapi import Request
from fraud_buster.api.record_routes import bounded_json
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from fraud_buster.api.catalog import public
from fraud_buster.cases.service import create_case, get_case, list_events
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.exports import request_export, get_export, download_export, download_summary_export
from fraud_buster.cases.export_summary import CSP

class ExportRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    expected_version:int=Field(ge=1)


def register_cases(app,auth):
    def envelope(request,result):
        return public(result)|{'request_id':request.state.request_id}

    @app.post('/v1/cases')
    async def create(request:Request):
        who=auth(request).model_dump();key=request.headers.get('Idempotency-Key')
        result=create_case(request.state.connection,who,key,await request.json(),settings=app.state.settings)
        return JSONResponse(envelope(request,result),status_code=201,headers={'Location':'/v1/cases/'+result['case_id']})

    @app.get('/v1/cases/{case_id}')
    def read(case_id:str,request:Request):
        return envelope(request,get_case(request.state.connection,case_id,auth(request).model_dump()))

    @app.get('/v1/cases/{case_id}/events')
    def events(case_id:str,request:Request,after:int=0,limit:int=100):
        result=list_events(request.state.connection,case_id,auth(request).model_dump(),after,limit)
        return envelope(request,{'contract_version':1,'items':result,'next_after':result[-1]['sequence'] if len(result)==limit else None})

    @app.post('/v1/cases/{case_id}/events')
    async def command(case_id:str,request:Request):
        who=auth(request).model_dump()
        body=await bounded_json(request)
        if not isinstance(body,dict) or body.get('type')=='attach_supplement':raise ValueError('Use the bounded supplemental upload endpoint')
        return envelope(request,apply_command(request.state.connection,case_id,who,body,settings=app.state.settings))

    @app.post('/v1/cases/{case_id}/exports')
    async def export(case_id:str,request:Request):
        who=auth(request).model_dump();body=ExportRequest.model_validate(await request.json())
        result=request_export(request.state.connection,case_id,who,body.expected_version,budget_bytes=app.state.settings.get('case_export_limit_bytes',100*1024**2),settings=app.state.settings)
        return JSONResponse(envelope(request,result),status_code=202,headers={'Location':'/v1/exports/'+result['job_id']})

    @app.get('/v1/exports/{job_id}')
    def status(job_id:str,request:Request):
        return envelope(request,get_export(request.state.connection,job_id,auth(request).model_dump()))

    @app.get('/v1/exports/{job_id}/download')
    def download(job_id:str,request:Request):
        content=download_export(request.state.connection,job_id,auth(request).model_dump(),settings=app.state.settings)
        return Response(content,media_type='application/json',headers={
            'Content-Disposition':f'attachment; filename="case-export-{job_id}.json"','Cache-Control':'no-store'})

    @app.get('/v1/exports/{job_id}/summary')
    def summary(job_id:str,request:Request):
        content=download_summary_export(request.state.connection,job_id,auth(request).model_dump(),settings=app.state.settings)
        return Response(content,media_type='text/html',headers={
            'Content-Disposition':f'attachment; filename="case-export-{job_id}.html"',
            'Cache-Control':'no-store','Content-Security-Policy':CSP,'X-Content-Type-Options':'nosniff'})
