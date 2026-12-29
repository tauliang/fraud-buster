"""Authenticated case discovery; related route cannot collide with UUID reads."""
from fastapi import Request
from fastapi.responses import JSONResponse
from fraud_buster.cases.worklist import list_cases, related_cases


def register_worklist(app, auth, secret):
    def read(request, related):
        params = dict(request.query_params)
        if len(params) != len(request.query_params.multi_items()):
            raise ValueError('Duplicate filters')
        limit = int(params.pop('limit', '50'))
        cursor = params.pop('cursor', None)
        service = related_cases if related else list_cases
        result = service(request.state.connection, auth(request).model_dump(), params, cursor, limit, secret=secret,
                         **({} if related else {'settings': app.state.settings}))
        return result | dict(request_id=request.state.request_id)

    @app.get('/v1/cases')
    def cases(request: Request):
        return JSONResponse(read(request, False), headers={'Cache-Control': 'no-store'})

    @app.get('/v1/related-cases')
    def related(request: Request):
        return read(request, True)

    @app.get('/v1/tasks')
    def tasks(request: Request):
        from fraud_buster.automation.routing import inbox
        rows = inbox(request.state.connection, auth(request).model_dump(), settings=app.state.settings)
        return JSONResponse(dict(contract_version=1,request_id=request.state.request_id,items=rows),
                            headers={'Cache-Control':'no-store'})

    @app.post('/v1/tasks/{task_id}')
    async def respond_to_task(task_id:str, request: Request):
        from fraud_buster.api.record_routes import bounded_json
        from fraud_buster.automation.routing import respond
        result = respond(request.state.connection,task_id,auth(request).model_dump(),
                         await bounded_json(request),settings=app.state.settings)
        return JSONResponse(dict(contract_version=1,request_id=request.state.request_id,**result),
                            headers={'Cache-Control':'no-store'})

    @app.post('/v1/tasks/{task_id}/reassess')
    async def reassess(task_id:str, request: Request):
        from fraud_buster.api.record_routes import bounded_json
        from fraud_buster.automation.reassessment import resolve
        result = resolve(request.state.connection,task_id,auth(request).model_dump(),
                         await bounded_json(request),settings=app.state.settings)
        return JSONResponse(dict(contract_version=1,request_id=request.state.request_id,**result),
                            headers={'Cache-Control':'no-store'})
