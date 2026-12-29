"""Read route contracts and bound input validation."""
from datetime import date
from uuid import UUID
from fastapi import APIRouter, Request
from fraud_buster.api.cursors import encode,decode
from fraud_buster.curation.common import npi as validate_npi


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


    from fraud_buster.playbook.compare_routes import register_comparison
    register_comparison(routes,app,auth,answer)

    @routes.get('/snapshots/{identity}/status-context')
    def status_contexts(identity:str,request:Request,subject:str|None=None,after:str|None=None,limit:int=50):
        from fraud_buster.references.publication import list_status_context
        if subject is not None and validate_npi(subject)[1]!='structurally_valid':raise ValueError('Invalid provider identifier')
        return answer(request,list_status_context(request.state.catalog,hash_id(identity),auth(request),subject,hash_id(after) if after else None,limit),identity)

    @routes.get('/status-context/{identity}')
    def status_context(identity:str,request:Request):
        from fraud_buster.references.publication import read_status_context
        return answer(request,read_status_context(request.state.catalog,hash_id(identity),auth(request)))

    @routes.get('/relationship-snapshots')
    def relationship_snapshots(request:Request):
        from fraud_buster.features.relationship_publication import list_relationships
        return answer(request,list_relationships(request.state.catalog,auth(request)))

    @routes.get('/relationship-snapshots/{identity}/neighborhood')
    def neighborhood(identity:str,request:Request,npi:str,role:str,raw_ndc:str,start_month:str,end_month:str,nodes:int=100,edges:int=500):
        from fraud_buster.queries.neighborhood import neighborhood_context,select_neighborhood
        with neighborhood_context(request.state.catalog,auth(request)):
            body=select_neighborhood(hash_id(identity),{'npi':npi,'role':role,'raw_ndc':raw_ndc,'start_month':start_month,'end_month':end_month},{'nodes':nodes,'edges':edges})
        return answer(request,body,identity)

    @routes.get('/session')
    def session(request:Request):
        trial = app.state.services.get('draft_trial') or app.state.settings.get('draft_trial_file')
        capabilities = {'draft_trial': True} if trial else {}
        return answer(request,{'principal':auth(request).model_dump(), **capabilities})

    @routes.get('/snapshots')
    def snapshots(request:Request,limit:int=100):
        if not 1<=limit<=100: raise ValueError('Invalid snapshot limit')
        person=auth(request);person.require_action('read')
        from psycopg.rows import dict_row
        from psycopg.types.json import Jsonb
        with request.state.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute('''SELECT DISTINCT s.snapshot_id,e.payload->'provenance'->'scope' AS scope,
                e.rule_hash,e.config_hash,COALESCE(c.channel_name,'historical') AS channel
                FROM snapshot s JOIN rule_evaluation e USING(snapshot_id)
                LEFT JOIN snapshot_channel c USING(snapshot_id)
                WHERE s.state='ready' AND EXISTS (SELECT 1 FROM jsonb_array_elements(%s::jsonb) a
                    WHERE e.payload->'provenance'->'scope' @> a)
                ORDER BY s.snapshot_id LIMIT %s''',
                (Jsonb([scope.model_dump() for scope in person.data_scopes]),limit))
            return answer(request,{'items':cursor.fetchall()})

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

    @routes.get('/signals/{identity}/preview')
    def preview(identity:str,request:Request,limit:int=100):
        return answer(request,request.state.catalog.preview(hash_id(identity),auth(request),limit))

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
