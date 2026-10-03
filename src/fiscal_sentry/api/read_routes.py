"""Read route contracts and bound input validation."""
from datetime import date
from uuid import UUID
from fastapi import APIRouter, Request
from fiscal_sentry.api.cursors import encode,decode
from fiscal_sentry.curation.common import npi as validate_npi


def hash_id(value):
    import re
    if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{64}',value): raise ValueError('Invalid identifier')
    return value


def months(start,end):
    try:
        a=date.fromisoformat(start+'-01');b=date.fromisoformat(end+'-01')
        if len(start)!=7 or len(end)!=7 or a>b or (b.year-a.year)*12+b.month-a.month>=120: raise ValueError
        return a,b
    except (ValueError,TypeError): raise ValueError('Month range must span at most 120 months') from None


def register_reads(app,catalog,auth,secret):
    routes=APIRouter(prefix='/v1')
    def answer(request,body,snapshot=None):
        return {'contract_version':1,'request_id':request.state.request_id,**body,**({'snapshot_id':snapshot} if snapshot else {})}

    @routes.get('/datasets')
    def datasets(request:Request,dataset:str|None=None):
        return answer(request,{'items':request.state.catalog.datasets(auth(request),dataset)})

    @routes.get('/signals')
    def signals(request:Request,snapshot:str,rule:str|None=None,subject:str|None=None,queue:str|None=None,limit:int=50,cursor:str|None=None):
        hash_id(snapshot)
        if not 1<=limit<=100: raise ValueError('Limit must be between 1 and 100')
        filters={'rule':rule,'subject':subject,'queue':queue}
        binding={'snapshot':snapshot,'filters':filters,'sort_version':'priority-v1'}
        after=decode(secret,cursor,binding) if cursor else 0
        items,last=request.state.catalog.signals(snapshot,auth(request),filters,after,limit)
        return answer(request,{'items':items,'next_cursor':encode(secret,binding|{'last':last}) if last else None},snapshot)

    @routes.get('/signals/{identity}')
    def signal(identity:str,request:Request):
        return answer(request,request.state.catalog.signal(hash_id(identity),auth(request)))

    @routes.get('/snapshots/{identity}/quality')
    def quality(identity:str,request:Request):
        return answer(request,request.state.catalog.quality(hash_id(identity),auth(request)),identity)

    @routes.get('/providers/{identity}/history')
    def history(identity:str,request:Request,snapshot:str,role:str,dataset:str,start_month:str,end_month:str):
        if validate_npi(identity)[1]!='structurally_valid': raise ValueError('Invalid provider identifier')
        start,end=months(start_month,end_month)
        return answer(request,request.state.catalog.history(hash_id(snapshot),auth(request),identity,role,dataset,start,end),snapshot)

    @routes.get('/analysis-runs/{identity}')
    def run(identity:str,request:Request):
        UUID(identity)
        return answer(request,request.state.catalog.run(identity,auth(request)))
    app.include_router(routes)
