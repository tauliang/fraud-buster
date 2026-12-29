"""Bounded supplemental admission and whole-case authorized attachment retrieval."""
import json
from urllib.parse import quote
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse, Response
from fraud_buster.api.catalog import public, NotFound
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.records import supplement_limit, supplement_bytes
from fraud_buster.cases.service import get_case

METADATA_BYTES = 64 * 1024

async def bounded_json(request,limit=METADATA_BYTES):
    content=bytearray()
    async for chunk in request.stream():
        if len(content)+len(chunk)>limit:raise HTTPException(413,'Record exceeds byte budget')
        content.extend(chunk)
    return json.loads(content)


def register_records(app,auth):
    @app.post('/v1/cases/{case_id}/supplements')
    async def attach(case_id:str,request:Request):
        who=auth(request).model_dump()
        get_case(request.state.connection,case_id,who)
        limit=supplement_limit(app.state.settings)
        body=await bounded_json(request,4*((limit+2)//3)+METADATA_BYTES)
        if not isinstance(body,dict) or set(body)-{'command_id','expected_version','reason','parameters','evidence_refs'}:
            raise ValueError('Invalid supplemental command')
        result=apply_command(request.state.connection,case_id,who,body|{'type':'attach_supplement'},settings=app.state.settings)
        return JSONResponse(public(result)|{'request_id':request.state.request_id},status_code=201)

    @app.get('/v1/cases/{case_id}/supplements/{supplement_id}/download')
    def download(case_id:str,supplement_id:str,request:Request):
        case=get_case(request.state.connection,case_id,auth(request).model_dump())
        item=next((s for s in case.get('supplements',[]) if s['supplement_id']==supplement_id),None)
        if item is None:raise NotFound('Supplemental record is unavailable')
        content=supplement_bytes(item)
        return Response(content,media_type='application/octet-stream',headers={
            'Content-Disposition':"attachment; filename*=UTF-8''"+quote(item['filename'],safe=''),
            'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"sandbox; default-src 'none'"})
