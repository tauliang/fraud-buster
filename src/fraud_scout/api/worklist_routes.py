"""Authenticated case discovery; related route cannot collide with UUID reads."""
from fastapi import Request
from fraud_scout.cases.worklist import list_cases, related_cases


def register_worklist(app, auth, secret):
    def read(request, related):
        params = dict(request.query_params)
        if len(params) != len(request.query_params.multi_items()):
            raise ValueError('Duplicate filters')
        limit = int(params.pop('limit', '50'))
        cursor = params.pop('cursor', None)
        service = related_cases if related else list_cases
        result = service(request.state.connection, auth(request).model_dump(), params, cursor, limit, secret=secret)
        return result | dict(request_id=request.state.request_id)

    @app.get('/v1/cases')
    def cases(request: Request):
        return read(request, False)

    @app.get('/v1/related-cases')
    def related(request: Request):
        return read(request, True)
