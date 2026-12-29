"""Scoped supervisor read. No free-form filtering or export interface."""
import os

from fastapi import Request
from fastapi.responses import JSONResponse

from fraud_buster.automation.metrics import fetch, load_reporting


def register_metrics(app,auth):
    app.state.settings.update(load_reporting(os.environ,app.state.settings.get("auth_mode")))

    @app.get('/v1/automation/metrics')
    def metrics(request: Request, leadership: bool=False):
        actor=auth(request).model_dump()
        if set(request.query_params)-{'leadership'} or len(request.query_params.getlist('leadership'))>1:
            raise ValueError('Unrecognized view')
        data=fetch(request.state.connection,actor,app.state.settings,leadership=leadership)
        return JSONResponse(dict(contract_version=1,request_id=request.state.request_id,dashboard=data),
                            headers={'Cache-Control':'no-store'})
