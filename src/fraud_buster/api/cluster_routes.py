"""Whole-dossier authorization; omitted clusters disclose no hidden membership."""
from fastapi import Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fraud_buster.api.catalog import public
from fraud_buster.cases.cluster_cases import pin_cluster,create_cluster_case
from fraud_buster.investigations.io import parquet_sql
from fraud_buster.investigations.network_context import network_context
import duckdb


def register_clusters(app,auth):
    @app.get('/v1/investigation-clusters')
    def listing(request:Request,after:str='',limit:int=20):
        person=auth(request);person.require_action('read')
        if not 1<=limit<=100 or after and (len(after)!=64 or any(c not in '0123456789abcdef' for c in after)):raise ValueError('Invalid cluster page')
        scopes=[s.model_dump() for s in person.data_scopes]
        with request.state.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute("""SELECT snapshot_id,cluster_id,payload->'assessment'->>'status' AS status,payload->'assessment'->'scope' AS scope
                FROM investigation_snapshot s WHERE snapshot_id>%s AND %s::jsonb @> (payload->'required_scopes')
                AND EXISTS(SELECT 1 FROM investigation_channel c WHERE c.run_id=s.run_id) ORDER BY snapshot_id LIMIT %s""",(after,Jsonb(scopes),limit+1));rows=cursor.fetchall()
        return dict(contract_version=1,request_id=request.state.request_id,items=rows[:limit],next_after=rows[limit-1]['snapshot_id'] if len(rows)>limit else None)

    @app.get('/v1/investigation-clusters/{snapshot_id}')
    def detail(snapshot_id:str,request:Request):
        if len(snapshot_id)!=64 or any(c not in '0123456789abcdef' for c in snapshot_id):raise ValueError('Invalid cluster snapshot')
        item=pin_cluster(request.state.connection,snapshot_id,auth(request));b=item['bundle']
        with duckdb.connect(config={'threads':2,'memory_limit':'256MB','autoinstall_known_extensions':False,'autoload_known_extensions':False}) as db:
            source=parquet_sql([b['row_map']]);total=db.execute(f'SELECT count(*) FROM {source}').fetchone()[0]
            cells=db.execute(f'''SELECT source_row_id,source_revision_id,row_group,row_in_group,billing_npi,servicing_npi,hcpcs,service_month,released_lines,beneficiaries
                FROM {source} LIMIT 200''').to_arrow_table().to_pylist()
            context=network_context(request.state.connection,item,db,source)
        return public(dict(network_context=context,contract_version=1,request_id=request.state.request_id,snapshot_id=snapshot_id,cluster_id=item['cluster_id'],assessment=b['assessment'],graph=b['graph'],model_promotion=b['model_promotion'],
            similarity=b.get('similarity',[]),source_cells=cells,source_cells_total=total,source_preview_truncated=total>len(cells),
            evidence=dict(verification='full_population_reconciled_at_publication_bounded_request_checks',bundle_id=b['bundle_id'],row_map=b['row_map'],sources=b['sources'])))

    @app.post('/v1/cluster-cases')
    async def create(request:Request):
        result=create_cluster_case(request.state.connection,auth(request).model_dump(),request.headers.get('Idempotency-Key'),await request.json())
        return JSONResponse(public(result)|{'request_id':request.state.request_id},status_code=201,headers={'Location':'/v1/cases/'+result['case_id']})
