"""Bounded authorized intake reads; registration is an operator-only function."""
from fastapi import Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import pyarrow.parquet as pq
from fraud_buster.api.catalog import public
from fraud_buster.cases.provider_cases import pin_provider,create_provider_case
from fraud_buster.storage.mounts import artifact_path


def register_providers(app,auth):
    @app.get('/v1/provider-dossiers')
    def listing(request:Request,after:str='',limit:int=20):
        person=auth(request);person.require_action('read')
        if not 1<=limit<=100 or after and (len(after)!=64 or any(c not in '0123456789abcdef' for c in after)):raise ValueError('Invalid dossier page')
        scopes=[s.model_dump() for s in person.data_scopes]
        with request.state.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute("""SELECT dossier_id,bundle_id,payload->'subject' AS subject,payload->'window' AS window,payload->>'review_status' AS review_status
                FROM provider_dossier WHERE dossier_id>%s AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(payload->'required_scopes') s
                WHERE NOT %s::jsonb @> jsonb_build_array(s - 'revision_ids')) ORDER BY dossier_id LIMIT %s""",(after,Jsonb(scopes),limit+1));rows=cursor.fetchall()
        return dict(contract_version=1,request_id=request.state.request_id,items=rows[:limit],next_after=rows[limit-1]['dossier_id'] if len(rows)>limit else None)

    @app.get('/v1/provider-dossiers/{dossier_id}')
    def detail(dossier_id:str,request:Request):
        item=pin_provider(request.state.connection,dossier_id,auth(request));bundle=item['bundle']
        with pq.ParquetFile(artifact_path(bundle['row_map'])) as source:
            cells=next(source.iter_batches(batch_size=200)).to_pylist()
        return public(dict(contract_version=1,request_id=request.state.request_id,dossier=bundle,source_cells=cells,source_cells_total=bundle['rows'],source_preview_truncated=bundle['rows']>len(cells)))

    @app.post('/v1/provider-cases')
    async def create(request:Request):
        result=create_provider_case(request.state.connection,auth(request).model_dump(),request.headers.get('Idempotency-Key'),await request.json())
        return JSONResponse(public(result)|dict(request_id=request.state.request_id),status_code=201,headers={'Location':'/v1/cases/'+result['case_id']})
