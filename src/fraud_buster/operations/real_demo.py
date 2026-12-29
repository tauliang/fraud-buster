"""Opt-in HHS count demo: immutable derived cohort, never fabricated observations."""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import re
import tempfile
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from psycopg.types.json import Jsonb

from fraud_buster.catalog.revisions import register_revision
from fraud_buster.catalog.publication import prepare_snapshot, publish_snapshot
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.curation.common import npi
from fraud_buster.curation.normalize import normalize_cell
from fraud_buster.curation.writer import write_typed_facts
from fraud_buster.detection.growth import evaluate_growth, month_index, month_name
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.detection.batch import evaluate_rule_snapshot
from fraud_buster.evidence.bundles import package_evidence
from fraud_buster.features.monthly import artifact_path, build_count_features
from fraud_buster.operations.demo_seed import _context, _store, _json
from fraud_buster.quality.ledger import build_ledger
from fraud_buster.quality.eligibility import evaluate_capability
from fraud_buster.storage.artifacts import verify_artifact


def profile(settings):
    value=json.loads(Path(settings.get('real_profile','config/demo/real-hhs.json')).read_bytes())
    if set(value)!={'version','end_month','screen_pairs','seed_row_group','lead_pairs','control_pairs','max_rows'}:
        raise ValueError('Real demo profile fields differ from the closed contract')
    month_index(value['end_month'])
    for name,maximum in [('screen_pairs',4096),('seed_row_group',10000),('lead_pairs',8),('control_pairs',8),('max_rows',100000)]:
        if type(value[name]) is not int or not (0 if name=='seed_row_group' else 1)<=value[name]<=maximum:
            raise ValueError('Real demo population budget is invalid')
    return value


def source_manifest(settings):
    fallback='config/demo/hhs-sources.json' if Path('config/demo/hhs-sources.json').exists() else 'docs/evidence/hhs-source-manifest.json'
    return json.loads(Path(settings.get('real_manifest',fallback)).read_bytes())


def config_hash(settings):
    return canonical_id('real_demo_configuration',{'profile':profile(settings),'sources':source_manifest(settings)})


def file_hash(path):
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        while chunk:=stream.read(1024**2):digest.update(chunk)
    return digest.hexdigest()


def verified_sources(settings):
    result=[]
    from fraud_buster.operations.qualification import BASELINES
    from fraud_buster.ingestion.contracts import open_raw
    for item in source_manifest(settings)['datasets']:
        with open_raw(Path(settings['raw_root']),item['name']) as (stream, path):
            source=pq.ParquetFile(stream);rows=source.metadata.num_rows
            stream.seek(0);digest=hashlib.file_digest(stream,'sha256').hexdigest()
        path=Path(settings['raw_root'])/item['name']
        expected_rows=item.get('rows',BASELINES[item['key']][0])
        if path.stat().st_size!=item['size'] or digest!=item['checksum'].removeprefix('sha256:') or rows!=expected_rows:
            raise ValueError('HHS source integrity or row baseline differs')
        result.append({'key':item['key'],'name':item['name'],'title':item['title'],'release':item['release'],
                       'url':item['url'],'sha256':digest,'bytes':item['size'],'rows':rows,'mtime_ns':path.stat().st_mtime_ns})
    if not any(item['key']=='hcpcs' for item in result):raise ValueError('HCPCS source is required')
    return result


def _screen(settings,policy,source,work,rule):
    path=Path(settings['raw_root'])/source['name'];parquet=pq.ParquetFile(path)
    group=policy['seed_row_group']
    if group>=parquet.num_row_groups:raise ValueError('Screening row group is unavailable')
    seed=parquet.read_row_group(group,columns=['BILLING_PROVIDER_NPI_NUM','HCPCS_CODE']).to_pylist()
    pairs=sorted({(row['BILLING_PROVIDER_NPI_NUM'],row['HCPCS_CODE']) for row in seed
                  if npi(row['BILLING_PROVIDER_NPI_NUM'])[1]=='structurally_valid'
                  and isinstance(row['HCPCS_CODE'],str) and re.fullmatch('[A-Z0-9]{5}',row['HCPCS_CODE'])})[:policy['screen_pairs']]
    if not pairs:raise ValueError('No usable provider/procedure pairs in screening group')
    start=month_name(month_index(policy['end_month'])-8)
    with duckdb.connect(':memory:',config={'threads':settings.get('analytics_threads',2),
         'memory_limit':f"{settings.get('analytics_memory_limit_bytes',256*1024**2)}B",
         'max_temp_directory_size':f"{settings.get('spill_limit_bytes',1024**3)}B",'temp_directory':str(work/'spill'),
         'autoinstall_known_extensions':False,'autoload_known_extensions':False}) as db:
        db.register('pairs',pa.table({'npi':[p[0] for p in pairs],'code':[p[1] for p in pairs]}))
        # Read the entire selected source window, not the first N matching cells.
        table=db.execute('''SELECT r.* FROM read_parquet(?,file_row_number=true) r JOIN pairs p
            ON r.BILLING_PROVIDER_NPI_NUM=p.npi AND r.HCPCS_CODE=p.code
            WHERE r.CLAIM_FROM_MONTH BETWEEN ? AND ? ORDER BY file_row_number LIMIT ?''',
            [str(path),start,policy['end_month'],policy['max_rows']+1]).to_arrow_table()
    if table.num_rows>policy['max_rows']:raise ValueError('Screened cohort exceeds its declared row budget')
    rows=table.to_pylist();mappings=json.loads(Path('config/adapters/hcpcs.v1.json').read_bytes())['required_columns']
    typed=[];revision='0'*64
    for index,row in enumerate(rows):
        cell=normalize_cell('hcpcs',{col['logical']:row[name] for name,col in mappings.items()},{'version':'real-hhs-v1'})
        typed.append(cell|{'source_revision_id':revision,'row_group':0,'row_in_group':index,'physical_ordinal':index,
                     'source_row_id':canonical_id('source_row',{'revision_id':revision,'row_group':0,'row_in_group':index})})
    scope={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','cohort':settings['demo_cohort'],'revision_ids':[revision]}
    quality={'version':'real-hhs-v1','scope':scope,'minimum_lines':11,'minimum_beneficiaries':11,
             'suppression_basis':'Released cells require at least eleven beneficiaries and lines','max_rows':policy['max_rows']}
    ledger=build_ledger(typed,'count_history',quality)
    selected={loc['source_row_id'] for loc in ledger['row_sets']['selected']['locators']}
    history=defaultdict(dict)
    for cell in typed:
        if cell['source_row_id'] in selected:
            pair=(cell['billing_npi'],cell['hcpcs']);month=str(cell['service_month'])[:7]
            history[pair][month]=history[pair].get(month,0)+cell['released_lines']
    leads=[];controls=[]
    for pair,months in sorted(history.items()):
        outcome=evaluate_growth(months,policy['end_month'],rule)['outcome']
        if outcome=='completed_with_signals':leads.append(pair)
        elif outcome=='completed_without_signals':controls.append(pair)
    chosen_leads=leads[:policy['lead_pairs']];chosen_controls=controls[:policy['control_pairs']]
    chosen=set(chosen_leads+chosen_controls)
    if not chosen_leads:raise ValueError('No R001 leads found in the declared screening pool; no substitute data was created')
    retained=[row for row in rows if (row['BILLING_PROVIDER_NPI_NUM'],row['HCPCS_CODE']) in chosen]
    offsets=[0]
    for index in range(parquet.num_row_groups):offsets.append(offsets[-1]+parquet.metadata.row_group(index).num_rows)
    origins=[]
    for row in retained:
        ordinal=row['file_row_number'];group=bisect_right(offsets,ordinal)-1;within=ordinal-offsets[group]
        origins.append({'projection_physical_ordinal':len(origins),'physical_ordinal':ordinal,'row_group':group,'row_in_group':within,
                        'publisher_source_row_id':canonical_id('source_row',{'revision_id':canonical_id('dataset_revision',
                         {'dataset_id':'medicaid-provider-spending','artifact_hash':source['sha256']}),'row_group':group,'row_in_group':within})})
    parquet.close()
    projection=table.filter(pa.array([(row['BILLING_PROVIDER_NPI_NUM'],row['HCPCS_CODE']) in chosen for row in rows])).drop(['file_row_number'])
    # Arrow selection retains publisher column types and nonfinite amounts unchanged.
    pq.write_table(projection,work/'cohort.parquet',compression='zstd')
    return work/'cohort.parquet',origins,{'seed_row_group':policy['seed_row_group'],'pairs_screened':len(pairs),
        'screened_rows':len(rows),'lead_pairs':len(chosen_leads),'control_pairs':len(chosen_controls),
        'period_start':start,'period_end':policy['end_month'],'selection':'lexicographic pairs from declared row group; R001-enriched with unflagged controls',
        'selected_pairs':[{'billing_npi':p[0],'hcpcs':p[1]} for p in sorted(chosen)]}


def _publish(db,settings,raw,origin,source,rule):
    root=Path(settings['artifact_root']);adapter=json.loads(Path('config/adapters/hcpcs.v1.json').read_bytes())
    adapter['pinned_artifact_sha256']=raw['sha256']
    revision=register_revision(db,{'dataset_id':adapter['dataset_id'],'artifact_hash':raw['sha256'],'artifact_uri':raw['uri'],
        'observed_bytes':raw['bytes'],'expected_bytes':raw['bytes'],'format':'parquet','release_label':source['release']+' derived demo cohort',
        'schema_hash':canonical_id('demo_schema',adapter['required_columns']),'schema_version':'1','mapping_version':'1',
        'manifest_uri':origin['uri'],'integrity_state':'verified','source_dates':adapter['source_dates'],
        'observed_at':datetime.now(timezone.utc),'scope':{'program':'Medicaid','role':'billing','cohort':settings['demo_cohort']}})['revision_id']
    normal={'version':'real-hhs-v1'}
    facts=write_typed_facts(artifact_path(raw),revision,'hcpcs',adapter,normal,root)['artifact']
    scope={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','revision_ids':[revision],'cohort':settings['demo_cohort']}
    quality={'version':'real-hhs-v1','scope':scope,'minimum_lines':11,'minimum_beneficiaries':11,
             'suppression_basis':'Released cells require at least eleven beneficiaries and lines','max_rows':profile(settings)['max_rows']}
    ledger=build_ledger(pq.read_table(artifact_path(facts)).to_pylist(),'count_history',quality)
    capability=evaluate_capability('count_history',{'ledger':ledger},{'version':'decision-v1','expected_scope':scope})
    data={'contract_version':1,'facts':facts,'quality_policy':quality,'ledger':ledger,'capability':capability,'foundation_checks':{'source_projection':'passed'}}
    semantic={'revision_ids':[revision],'reference_ids':[],'transform_commit':settings['build_commit'],
        'policy_hashes':sorted([ledger['policy_hash'],capability['policy_hash']]),'config_hashes':[origin['sha256']],
        'dependency_lock_hash':file_hash(Path('uv.lock')),'runtime_version':platform.python_version(),
        'input_ids':sorted([facts['sha256'],ledger['ledger_id'],capability['decision_id']])}
    run=_context(semantic,settings);features=build_count_features(data,run)
    batch={'feature_context':run,'feature_manifest_hash':canonical_id('feature_manifest',features),'rule':rule,'capability':capability,'quality_ledger':ledger}
    evaluation=evaluate_rule_snapshot(features,batch)
    if evaluation['outcome']!='completed_with_signals':raise ValueError('Real cohort did not produce verified count leads')
    context={'feature_manifest':features,'batch_context':batch,'count_input':data,
             'sources':[{'revision_id':revision,'artifact':raw,'adapter':adapter,'normalization_policy':normal,'projection_origin':origin}],
             'artifact_root':str(root),'build_root':str(settings['build_root']),'preview_limit':1000}
    bundles=[package_evidence(candidate,context) for candidate in evaluation['candidates']]
    with tempfile.TemporaryDirectory(dir=settings['build_root']) as folder:
        path=Path(folder)/'analysis.duckdb'
        with duckdb.connect(str(path),config={'threads':settings.get('analytics_threads',2),
             'memory_limit':f"{settings.get('analytics_memory_limit_bytes',256*1024**2)}B",
             'max_temp_directory_size':f"{settings.get('spill_limit_bytes',1024**3)}B",
             'temp_directory':str(Path(folder)/'spill'),'autoinstall_known_extensions':False,'autoload_known_extensions':False}) as writer:
            writer.execute('CREATE TABLE signal_index(signal_id VARCHAR,bundle_id VARCHAR,payload_json VARCHAR)')
            writer.execute('CREATE TABLE evaluation_index(evaluation_id VARCHAR,payload_json VARCHAR)')
            by_signal={b['signal_id']:b['bundle_id'] for b in bundles}
            for candidate in evaluation['candidates']:
                writer.execute('INSERT INTO signal_index VALUES (?,?,?)',[candidate['signal_id'],by_signal[candidate['signal_id']],canonical_json(candidate).decode()])
            writer.execute('INSERT INTO evaluation_index VALUES (?,?)',[evaluation['evaluation_id'],canonical_json(evaluation).decode()])
        publication=prepare_snapshot(_store(path,root),context,bundles,str(uuid4()))
        counts=publish_snapshot(db,publication,'hhs-real-demo',0)
    return counts,len(bundles),ledger


def seed_real_demo(db,settings):
    if not settings.get('real_demo') or settings.get('seed_demo') or not settings.get('external_raw'):
        raise ValueError('Real demo requires explicit external data with fictional seeding disabled')
    if not re.fullmatch('[a-f0-9]{40}',settings.get('build_commit','')):raise ValueError('Real demo requires a pinned build commit')
    digest=config_hash(settings)
    sources=verified_sources(settings)
    with db.transaction():
        db.execute('SELECT pg_advisory_xact_lock(%s)',(1900190020,))
        if db.execute("SELECT 1 FROM local_receipt WHERE receipt_key='bootstrap'").fetchone():
            from fraud_buster.operations.demo_seed import verify_local_receipt
            return verify_local_receipt(db,settings)
        root=Path(settings['artifact_root']);policy=profile(settings)
        rule=resolve_rule('R001',{'implementation_commit':settings['build_commit']})
        source=next(item for item in sources if item['key']=='hcpcs')
        with tempfile.TemporaryDirectory(prefix='hhs-demo-',dir=settings['build_root']) as temporary:
            work=Path(temporary);path,origins,screening=_screen(settings,policy,source,work,rule)
            if file_hash(Path(settings['raw_root'])/source['name'])!=source['sha256']:raise ValueError('Source changed during cohort extraction')
            raw=_store(path,root)
            report={'version':'real-hhs-v1','cohort':settings['demo_cohort'],'sources':sources,'screening':screening,
                    'build_commit':settings['build_commit'],'cohort_rows':len(origins),'origin_rows':origins,'projection_sha256':raw['sha256'],
                    'population_claim':'selected_cohort_only','monetary_claims_allowed':False,
                    'reference_signals_allowed':False,'limitations':['Signal-enriched demonstration, not a population estimate',
                    'Count-based leads are not confirmed fraud','Derived cohort locators map to original publisher row groups',
                    'Enrollment and Medicare revocations are inventoried, not treated as Medicaid payment findings',
                    'NDC product and monetary analysis are unavailable without qualified semantics/references']}
            origin=_json(work,'source-projection.json',report,root)
            counts,total,ledger=_publish(db,settings,raw,origin,source,rule)
            report|={'signals':total,'selected_rows':ledger['selected_rows'],'excluded_rows':ledger['input_rows']-ledger['selected_rows']}
            report_artifact=_json(work,'real-demo-report.json',report,root)
        artifacts=[{'contract_version':1,'root':str(root),'uri':path.as_uri(),'sha256':path.name,'bytes':path.stat().st_size,'state':'complete'}
                   for path in sorted(root.glob('objects/sha256/*/*')) if not path.name.startswith('.')]
        receipt={'contract_version':1,'activation':'real_public_data','state':'real_data','seed_hash':digest,
                 'counts':counts,'projection':raw,'origin_manifest':origin,'report_artifact':report_artifact,'report':report,'artifacts':artifacts}
        db.execute("INSERT INTO local_receipt(receipt_key,config_hash,payload) VALUES('bootstrap',%s,%s)",(digest,Jsonb(receipt)))
        return receipt


def verify_source_state(settings,receipt):
    for source in receipt['report']['sources']:
        path=Path(settings['raw_root'])/source['name']
        stat=path.stat()
        if path.is_symlink() or stat.st_size!=source['bytes'] or stat.st_mtime_ns!=source['mtime_ns']:
            raise ValueError('External HHS source changed after qualification')
    if not verify_artifact(receipt['report_artifact']):raise ValueError('Real demo provenance is unavailable')
    if artifact_path(receipt['report_artifact']).read_bytes()!=canonical_json(receipt['report']):
        raise ValueError('Real demo report differs from its immutable artifact')
