"""Authenticated durable submission and separately authorized result/cancel operations."""
from fastapi import APIRouter,Request
from fastapi.responses import JSONResponse
from fiscal_sentry.jobs.requests import accept_request,get_request,cancel_request
from fiscal_sentry.jobs.query_worker import get_result


def register_writes(app,auth):
    routes=APIRouter(prefix='/v1')
    async def submit(request,endpoint):
        actor=auth(request).model_dump()
        try: body=await request.json()
        except ValueError: raise ValueError('Body must be JSON') from None
        if not isinstance(body,dict) or 'endpoint' in body: raise ValueError('Invalid request body')
        response=accept_request(request.state.connection,actor,request.headers.get('Idempotency-Key'),body|{'endpoint':endpoint})
        return JSONResponse(response,status_code=202,headers={'Location':response['location']})

    @routes.post('/analysis-runs')
    async def analysis(request:Request): return await submit(request,'analysis')

    @routes.post('/query-jobs')
    async def query(request:Request): return await submit(request,'query')

    @routes.get('/query-jobs/{identity}')
    def job(identity:str,request:Request): return get_request(request.state.connection,auth(request).model_dump(),identity)

    @routes.get('/query-jobs/{identity}/result')
    def result(identity:str,request:Request): return get_result(request.state.connection,identity,auth(request).model_dump())

    @routes.post('/query-jobs/{identity}/cancel')
    @routes.post('/analysis-runs/{identity}/cancel')
    async def cancel(identity:str,request:Request):
        if await request.body(): raise ValueError('Cancellation accepts no actor or other fields')
        return cancel_request(request.state.connection,auth(request).model_dump(),identity)
    app.include_router(routes)
