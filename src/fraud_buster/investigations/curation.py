"""Verified full-source curation with conserved rows and publisher coordinates."""
import hashlib,json,time
from pathlib import Path
from tempfile import TemporaryDirectory
import duckdb,pyarrow as pa,pyarrow.parquet as pq
from fraud_buster.contracts.identity import canonical_id,canonical_json
from fraud_buster.ingestion.contracts import open_raw
from fraud_buster.investigations.contracts import Settings,make_manifest,validate_manifest
from fraud_buster.investigations.io import config,engine,literal,digest,store,load_json,artifacts
from fraud_buster.investigations.partitions import leaves
from fraud_buster.storage.artifacts import verify_artifact


def _verified(cfg,settings):
    result=[]
    for spec in cfg['sources']:
        with open_raw(Path(settings['raw_root']),spec['filename']) as (stream,path):
            meta=pq.ParquetFile(stream).metadata
            offsets=[];start=0
            for i in range(meta.num_row_groups):offsets.append({'row_group':i,'start':start});start+=meta.row_group(i).num_rows
            stream.seek(0);observed=hashlib.file_digest(stream,'sha256').hexdigest()
        if path.stat().st_size!=spec['bytes'] or observed!=spec['sha256'] or start!=spec['rows']:raise ValueError('Source integrity differs')
        adapter=json.loads(Path(f'config/adapters/{spec["key"]}.v1.json').read_bytes())
        schema=pq.read_schema(path)
        expected={k:v['type'] for k,v in adapter['required_columns'].items()}|adapter['allowed_additive_columns']
        if {f.name:str(f.type) for f in schema}!=expected:raise ValueError('Unreviewed source schema')
        result.append((spec,path,offsets))
    return result


def _valid_npi(column):
    terms=[]
    for pos in range(1,11):
        number=f'try_cast(substr({column},{pos},1) AS INTEGER)'
        terms.append(f'({number}*2-case when {number}>4 then 9 else 0 end)' if (10-pos)%2 else number)
    return f"(regexp_full_match({column},'[12][0-9]{{9}}') AND (24+"+'+'.join(terms)+')%10=0)'


def qualify_population(protocol,settings):
    cfg=config(protocol);Settings.model_validate(settings);started=time.monotonic()
    checkpoint=Path(settings['build_root'])/('qualified-'+protocol['manifest_id']+'.json')
    expected=next((s['rows'] for s in cfg['sources'] if s['key']=='hcpcs'),0)
    coverage={'input_rows':expected,'selected_rows':0,'expected_partitions':1,'completed_partitions':0,'failed_partitions':0}
    try:
        sources=_verified(cfg,settings)
        if checkpoint.is_symlink():raise ValueError('Unsafe checkpoint')
        if checkpoint.exists():
            prior=validate_manifest(json.loads(checkpoint.read_bytes()))
            if prior['config_hash']!=protocol['config_hash'] or any(not verify_artifact(a) for a in artifacts(prior)):raise ValueError('Corrupt checkpoint')
            return prior
        spec,path,offsets=next(s for s in sources if s[0]['key']=='hcpcs')
        revision=canonical_id('dataset_revision',{'dataset_id':'medicaid-provider-spending','artifact_hash':spec['sha256']})
        with TemporaryDirectory(prefix='investigation-curation-',dir=settings['build_root']) as work:
            work=Path(work);parts=work/'parts';parts.mkdir()
            resource_metrics={}
            with engine(settings,work,resource_metrics) as db:
                db.register('publisher_groups',pa.Table.from_pylist(offsets))
                db.execute('SET partitioned_write_max_open_files=16')
                db.execute(f'''CREATE VIEW normalized AS SELECT r.* EXCLUDE(file_row_number),file_row_number AS physical_ordinal,
                    g.row_group,file_row_number-g.start AS row_in_group,{literal(revision)} AS source_revision_id,
                    nullif(trim(BILLING_PROVIDER_NPI_NUM),'') AS billing_npi,
                    nullif(trim(SERVICING_PROVIDER_NPI_NUM),'') AS servicing_npi,
                    trim(HCPCS_CODE) AS hcpcs,CLAIM_FROM_MONTH AS service_month,
                    TOTAL_CLAIM_LINES AS released_lines,TOTAL_PATIENTS AS beneficiaries
                    FROM read_parquet({literal(path)},file_row_number=true) r
                    ASOF LEFT JOIN publisher_groups g ON r.file_row_number>=g.start''')
                db.execute('''CREATE VIEW identified AS SELECT *,sha256(to_json(struct_pack(revision:=source_revision_id,
                    billing:=billing_npi,servicing:=servicing_npi,code:=hcpcs,month:=service_month))) AS grain_id,
                    sha256('{"contract_version":1,"kind":"source_row","payload":{"revision_id":"'||source_revision_id||
                    '","row_group":'||row_group::VARCHAR||',"row_in_group":'||row_in_group::VARCHAR||'}}') AS source_row_id
                    FROM normalized''')
                db.execute(f'''COPY (SELECT *,cast('0x'||substr(grain_id,1,2) AS INTEGER)%{cfg['buckets']} AS bucket FROM identified)
                    TO {literal(parts)} (FORMAT PARQUET,PARTITION_BY(bucket),COMPRESSION ZSTD,ROW_GROUP_SIZE 65536)''')
                typed=[];duplicates=[];exclusions={};selected=0
                for bucket in sorted(parts.glob('bucket=*')):
                    for source,count in leaves(db,bucket,work,cfg['max_partition_rows']):
                        period="regexp_full_match(service_month,'[0-9]{4}-(0[1-9]|1[0-2])') AND try_strptime(service_month,'%Y-%m') IS NOT NULL"
                        reason=f'''case when not coalesce(({period}),false) then 'invalid_period'
                            when released_lines IS NULL OR beneficiaries IS NULL OR beneficiaries<12 OR released_lines<beneficiaries then 'invalid_count'
                            when not coalesce({_valid_npi('billing_npi')},false) then 'unusable_identity'
                            when grain_rows>1 then 'unresolved_duplicate_grain'
                            when not coalesce(regexp_full_match(hcpcs,'[A-Z0-9]{{5}}'),false) then 'unsupported_code'
                            else 'selected' end'''
                        output=work/f'typed-{len(typed)}.parquet'
                        db.execute(f'CREATE OR REPLACE TEMP VIEW leaf AS SELECT *,count(*) OVER(PARTITION BY grain_id) grain_rows FROM {source}')
                        db.execute(f'CREATE OR REPLACE TEMP VIEW qualified_leaf AS SELECT * EXCLUDE(bucket),{reason} AS qualification_reason FROM leaf')
                        db.execute(f'COPY (SELECT * FROM qualified_leaf ORDER BY physical_ordinal) TO {literal(output)} (FORMAT PARQUET,COMPRESSION ZSTD)')
                        for reason_name,n in db.execute('SELECT qualification_reason,count(*) FROM qualified_leaf GROUP BY 1').fetchall():
                            if reason_name=='selected':selected+=n
                            else:exclusions[reason_name]=exclusions.get(reason_name,0)+n
                        duplicate_path=work/f'duplicates-{len(typed)}.parquet'
                        db.execute(f'''COPY (SELECT grain_id,count(*) AS rows FROM leaf WHERE grain_rows>1 GROUP BY grain_id)
                            TO {literal(duplicate_path)} (FORMAT PARQUET)''')
                        typed.append(store(output,settings['artifact_root']));duplicates.append(store(duplicate_path,settings['artifact_root']))
                if digest(path)!=spec['sha256']:raise ValueError('Source changed during extraction')
            coverage.update(selected_rows=selected,primary_exclusions=exclusions,expected_partitions=len(typed),completed_partitions=len(typed),
                            metrics={'elapsed_seconds':time.monotonic()-started,**resource_metrics})
            result=make_manifest('qualified',protocol,dict(typed_partitions=typed,row_sets=typed,duplicate_groups=duplicates),coverage,
                                 inputs=[protocol['manifest_id']],artifacts=typed+duplicates)
            checkpoint.write_bytes(canonical_json(result))
            return result
    except (ValueError,OSError,duckdb.Error,StopIteration):
        coverage['failed_partitions']=1
        return make_manifest('qualified',protocol,None,coverage,inputs=[protocol['manifest_id']],state='failed',reasons=['source_or_partition_integrity_failure'])
