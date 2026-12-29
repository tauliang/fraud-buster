"""Bounded, non-cacheable protected review endpoints."""
from fastapi import Request
from fastapi.responses import JSONResponse
from fraud_buster.api.catalog import public
from fraud_buster.api.record_routes import bounded_json
from fraud_buster.cases.independent import start_independent_review,submit_independent_review,resolve_disagreement,independent_review_view


def register_independent(app,auth):
    def result(request,value):
        return JSONResponse(public(value)|{'request_id':request.state.request_id},headers={'Cache-Control':'no-store'})

    @app.post('/v1/cases/{case_id}/independent-reviews')
    async def start(case_id:str,request:Request):
        who=auth(request).model_dump();body=await bounded_json(request,limit=32768)
        return result(request,start_independent_review(request.state.connection,case_id,who,body,settings=app.state.settings))

    @app.post('/v1/cases/{case_id}/independent-reviews/{round_id}/submissions')
    async def submit(case_id:str,round_id:str,request:Request):
        who=auth(request).model_dump();body=await bounded_json(request,limit=32768)
        return result(request,submit_independent_review(request.state.connection,case_id,round_id,who,body,settings=app.state.settings))

    @app.post('/v1/cases/{case_id}/independent-reviews/{round_id}/resolutions')
    async def resolve(case_id:str,round_id:str,request:Request):
        who=auth(request).model_dump();body=await bounded_json(request,limit=32768)
        return result(request,resolve_disagreement(request.state.connection,case_id,round_id,who,body,settings=app.state.settings))

    @app.get('/v1/cases/{case_id}/independent-reviews')
    def view(case_id:str,request:Request):
        return result(request, independent_review_view(
            request.state.connection, case_id, auth(request).model_dump(), settings=app.state.settings,
            budget_bytes=app.state.settings.get('independent_review_limit_bytes', 100*1024**2),
            include_viewer_action=True,
        ))
