"""Scoped reads from operational indexes and verified immutable artifacts."""
from datetime import date
from decimal import Decimal
import json
from copy import copy
from tempfile import TemporaryDirectory
from pathlib import Path
import duckdb
from psycopg.rows import dict_row
from fiscal_sentry.api.auth import Principal
from fiscal_sentry.contracts.errors import FiscalSentryError, Forbidden, IntegrityFailure
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.storage.artifacts import verify_artifact


class NotFound(FiscalSentryError):
    code='not_found'; http_status=404


def public(value):
    if isinstance(value,dict):
        return {k:public(v) for k,v in value.items() if not k.endswith('_uri') and k not in {'root','uri','build_root','artifact_root','owner_token','database_url'}}
    if isinstance(value,(list,tuple)): return [public(v) for v in value]
    if isinstance(value,Decimal): return str(value)
    if isinstance(value,(date,)): return value.isoformat()
    return value


def load_json(artifact):
    if artifact['bytes']>100*1024**2 or not verify_artifact(artifact):
        raise IntegrityFailure('Immutable artifact is unavailable')
    try: return json.loads(artifact_path(artifact).read_bytes())
    except (OSError,ValueError): raise IntegrityFailure('Immutable artifact cannot be read') from None


DATASET_IDS={'hcpcs':'medicaid-provider-spending','ndc':'medicaid-provider-spending-ndc',
    'enrollment':'medicaid-provider-enrollment-segments','revoked':'medicare-revoked-providers-and-suppliers'}


class CatalogReads:
    def __init__(self,connection,settings=None):
        self.connection=connection;self.query_settings=settings or {}

    def bind(self,connection,settings):
        service=copy(self);service.connection=connection;service.query_settings=settings
        return service

    def one(self,query,args=()):
        with self.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(query,args); result=cursor.fetchone()
        if result is None: raise NotFound('Entity is unavailable')
        return result

    def snapshot(self,identity,actor):
        row=self.one("""SELECT m.payload FROM snapshot_manifest m JOIN snapshot s USING(snapshot_id)
            WHERE m.snapshot_id=%s AND s.state='ready'""",(identity,))
        payload=load_json(row['payload']['manifest_artifact'])
        scope=payload['context']['count_input']['ledger']['scope']
        actor.require_action('read'); actor.require_scope(scope)
        return payload

    def datasets(self,actor,dataset=None):
        actor.require_action('read')
        permitted=sorted({s.dataset for s in actor.data_scopes})
        if dataset and dataset not in permitted: raise Forbidden('Identity has no access to this dataset')
        with self.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute('SELECT revision_id,dataset_id,integrity_state,release_label,provenance FROM dataset_revision WHERE dataset_id=ANY(%s) ORDER BY dataset_id,revision_id',([DATASET_IDS.get(k,k) for k in ([dataset] if dataset else permitted)],))
            rows=cursor.fetchall()
        authorized=[]
        for row in rows:
            key=next((k for k,v in DATASET_IDS.items() if v==row['dataset_id']),row['dataset_id'])
            scope=row['provenance'].get('scope',{})
            # Missing metadata does not become a wildcard authorization grant.
            dimensions={'dataset':key,'program':scope.get('program'),
                'provider_role':scope.get('role'),'cohort':scope.get('cohort')}
            try: actor.require_scope(dimensions)
            except Forbidden: continue
            authorized.append(row|{'dataset':key})
        if dataset and rows and not authorized: raise Forbidden('Identity has no access to these revisions')
        return public(authorized)

    def signals(self,snapshot,actor,filters,after,limit):
        self.snapshot(snapshot,actor)
        if filters['queue'] not in (None,'growth'): raise ValueError('Unknown queue')
        with self.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute('''SELECT s.payload,ss.priority_rank FROM snapshot_signal ss JOIN signal s USING(signal_id)
                WHERE ss.snapshot_id=%s AND ss.priority_rank>%s
                AND (%s::text IS NULL OR s.payload->>'rule_id'=%s)
                AND (%s::text IS NULL OR s.subject_npi=%s)
                ORDER BY ss.priority_rank,s.signal_id LIMIT %s''',
                (snapshot,after,filters['rule'],filters['rule'],filters['subject'],filters['subject'],limit+1))
            rows=cursor.fetchall()
        more=len(rows)>limit
        return [public(row['payload']) for row in rows[:limit]],rows[limit-1]['priority_rank'] if more else None

    def signal(self,identity,actor):
        row=self.one('SELECT payload,evidence_bundle_id,snapshot_id FROM signal WHERE signal_id=%s',(identity,))
        self.snapshot(row['snapshot_id'],actor)
        bundle=self.one('SELECT payload FROM evidence_bundle WHERE bundle_id=%s',(row['evidence_bundle_id'],))['payload']
        from fiscal_sentry.evidence.verify import verify_bundle
        if not verify_bundle(bundle): raise IntegrityFailure('Pinned signal evidence is unavailable')
        return public(row['payload']|{'snapshot_id':row['snapshot_id'],'evidence':bundle,'evidence_status':'available'})

    def preview(self,identity,actor,limit):
        """Bounded source/typed exhibits; raw values remain text, including NaN."""
        if not 1<=limit<=1000: raise ValueError('Preview limit must be between 1 and 1000')
        signal=self.signal(identity,actor)
        bundle=self.one('SELECT payload FROM evidence_bundle WHERE bundle_id=%s',(signal['evidence']['bundle_id'],))['payload']
        import pyarrow.parquet as pq
        def rows(name):
            item=next(f for f in bundle['files'] if f['path']==name)
            if item['artifact']['bytes']>100*1024**2: raise IntegrityFailure('Preview input exceeds the pilot budget')
            result=[]
            try:
                for batch in pq.ParquetFile(artifact_path(item['artifact'])).iter_batches(batch_size=limit):
                    result.extend({k:None if v is None else str(v) for k,v in row.items()} for row in batch.to_pylist())
                    break
            except (OSError,ValueError): raise IntegrityFailure('Preview input is unavailable') from None
            return result,item['rows']
        original,preview_count=rows('exhibits/source-preview.parquet')
        normalized,total=rows('lineage/contributing-rows.parquet')
        return {'snapshot_id':signal['snapshot_id'],'scope':signal['scope'],'original':original,
                'normalized':normalized,'preview_rows':preview_count,'evidence_rows':total,
                'truncated':len(original)<total or len(normalized)<total,'limit':limit}

    def quality(self,snapshot,actor):
        payload=self.snapshot(snapshot,actor); count=payload['context']['count_input']
        return public({'checks':count['foundation_checks'],'ledger':count['ledger'],'capability':count['capability'],
            'evaluation':{k:v for k,v in payload['evaluation'].items() if k not in {'units','candidates','lead_families'}}})

    def history(self,snapshot,actor,npi,role,dataset,start,end):
        payload=self.snapshot(snapshot,actor); scope=payload['context']['count_input']['ledger']['scope']
        if role!=scope['provider_role'] or dataset!=scope['dataset']: raise Forbidden('Provider role or dataset differs from snapshot')
        outputs=payload['context']['feature_manifest']['outputs']
        output=next(o for o in outputs if o['schema_version']=='hcpcs-monthly-v1')
        artifact={k:output[k] for k in ('contract_version','root','uri','sha256','bytes','state')}
        from fiscal_sentry.jobs.query_worker import Capacity,limits,_execute
        if artifact['bytes']>100*1024**2: raise Capacity('History input exceeds the pilot scan budget')
        if not verify_artifact(artifact): raise IntegrityFailure('Pinned monthly artifact is unavailable')
        budget=limits(self.query_settings)
        statement="""SELECT month,sum(lines)::BIGINT AS lines FROM read_parquet(?)
            WHERE billing_npi=? AND month>=? AND month<=? GROUP BY month ORDER BY month"""
        try:
            with TemporaryDirectory(prefix='history-') as folder:
                path,_,_,truncated=_execute(statement,[str(artifact_path(artifact)),npi,start,end],budget,Path(folder))
                if truncated: raise Capacity('History response exceeds configured query bounds')
                with path.open('rb') as source: counts={row['month'][:7]:row['lines'] for row in map(json.loads,source)}
        except TimeoutError: raise Capacity('History query exceeded its execution deadline') from None
        except duckdb.Error: raise IntegrityFailure('Pinned history query failed') from None
        month=start; result=[]
        while month<=end:
            key=month.isoformat()[:7]; count=counts.get(key)
            result.append({'month':key,'released_lines':count,'status':'available' if count is not None else 'unknown',
                'reason':None if count is not None else 'missing_or_suppressed','amount':None,'amount_status':'unqualified'})
            month=date(month.year+(month.month==12),month.month%12+1,1)
        return {'items':result,'scope':scope,'coverage':payload['context']['count_input']['capability']['coverage']}

    def run(self,identity,actor):
        from fiscal_sentry.jobs.requests import get_request
        if self.connection.execute('SELECT 1 FROM analysis_request WHERE request_id=%s',(identity,)).fetchone():
            return get_request(self.connection,actor.model_dump(),identity)
        row=self.one('SELECT run_id,status,stage,resolved_inputs,error_code FROM pipeline_run WHERE run_id=%s',(identity,))
        snapshot=row['resolved_inputs'].get('snapshot_id')
        if not snapshot: raise NotFound('Run output is unavailable')
        self.snapshot(snapshot,actor)
        return public(row|{'run_id':str(row['run_id']),'snapshot_id':snapshot})
