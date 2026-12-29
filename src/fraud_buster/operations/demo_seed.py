"""Bounded fictional publications using the same contracts as qualified analysis."""
from datetime import date,datetime,timezone
import hashlib
import json
from pathlib import Path
import tempfile
from uuid import uuid4
import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from psycopg.types.json import Jsonb
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id,canonical_json,input_fingerprint
from fraud_buster.storage.artifacts import commit_artifact,verify_artifact
from fraud_buster.features.monthly import artifact_path,build_count_features
from fraud_buster.catalog.revisions import register_revision
from fraud_buster.catalog.publication import prepare_snapshot,publish_snapshot
from fraud_buster.curation.writer import write_typed_facts
from fraud_buster.quality.ledger import build_ledger
from fraud_buster.quality.eligibility import evaluate_capability
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.detection.batch import evaluate_rule_snapshot
from fraud_buster.evidence.bundles import package_evidence


def _store(path,root):return commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest())


def _json(work,name,payload,root):
    path=work/name;path.write_bytes(canonical_json(payload));return _store(path,root)


def _register(db,raw,adapter,dates,program='Medicaid',role='billing'):
    record=register_revision(db,{'dataset_id':adapter['dataset_id'],'artifact_hash':raw['sha256'],'artifact_uri':raw['uri'],
        'observed_bytes':raw['bytes'],'expected_bytes':raw['bytes'],'format':'parquet','release_label':'fictional-local-v1',
        'schema_hash':canonical_id('demo_schema',adapter['required_columns']),'schema_version':'1','mapping_version':'1',
        'manifest_uri':raw['uri'],'integrity_state':'verified','source_dates':dates,
        'observed_at':datetime(2026,3,2,tzinfo=timezone.utc),'scope':{'program':program,'role':role,'cohort':'fictional'}})
    return record['revision_id']


def _context(semantic,settings):
    return semantic|{'run_id':str(uuid4()),'attempt':1,'fingerprint':input_fingerprint(semantic),
        'snapshot_id':input_fingerprint(semantic),'build_root':str(settings['build_root']),
        'artifact_root':str(settings['artifact_root']),'owner_token':str(uuid4()),
        # Feature contracts use decimal MB; round down so a configured byte ceiling is never exceeded.
        'resource_limits':{'threads':settings.get('analytics_threads',2),
            'memory_mb':settings.get('analytics_memory_limit_bytes',256*1024**2)//1_000_000,
            'spill_mb':settings.get('spill_limit_bytes',256*1024**2)//1_000_000,'timeout_seconds':120}}


def _counts(db,settings,scenario,work,minimum_lines=100,channel="local-demo"):
    root=Path(settings['artifact_root']);adapter=json.loads(Path('config/adapters/hcpcs.v1.json').read_text())
    rows=[{'BILLING_PROVIDER_NPI_NUM':scenario['billing_npi'],'SERVICING_PROVIDER_NPI_NUM':scenario['servicing_npi'],
        'HCPCS_CODE':'A0001','CLAIM_FROM_MONTH':f'2018-{month:02}',
        'TOTAL_PATIENTS':11,'TOTAL_CLAIM_LINES':lines,'TOTAL_PAID':float('nan')}
        for month,lines in enumerate(scenario['released_lines'],1)]
    staged=work/'counts.parquet';pq.write_table(pa.Table.from_pylist(rows),staged,row_group_size=64)
    raw=_store(staged,root);adapter['pinned_artifact_sha256']=raw['sha256']
    revision=_register(db,raw,adapter,{'release':'2018-10-01'})
    normalization={'version':'fictional-local-v1'}
    typed=write_typed_facts(artifact_path(raw),revision,'hcpcs',adapter,normalization,root)
    facts=typed['artifact'];qualified=pq.read_table(artifact_path(facts)).to_pylist()
    scope={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','revision_ids':[revision],'cohort':'fictional'}
    quality={'version':'quality-v1','scope':scope,'minimum_lines':11,'minimum_beneficiaries':11,'suppression_basis':'fictional released-cell limits'}
    ledger=build_ledger(qualified,'count_history',quality)
    capability=evaluate_capability('count_history',{'ledger':ledger},{'version':'decision-v1','expected_scope':scope})
    data={'contract_version':1,'facts':facts,'quality_policy':quality,'ledger':ledger,'capability':capability,'foundation_checks':{'contract':'passed'}}
    semantic={'revision_ids':[revision],'reference_ids':[],'transform_commit':'c'*40,
        'policy_hashes':sorted([ledger['policy_hash'],capability['policy_hash']]),'config_hashes':[canonical_id('local_scenario',scenario)],
        'dependency_lock_hash':hashlib.sha256(Path('uv.lock').read_bytes()).hexdigest(),'runtime_version':'3.12.14',
        'input_ids':sorted([facts['sha256'],ledger['ledger_id'],capability['decision_id']])}
    feature_context=_context(semantic,settings);features=build_count_features(data,feature_context)
    rule=resolve_rule('R001',{'implementation_commit':'c'*40,'minimum_lines':minimum_lines})
    batch={'feature_context':feature_context,'feature_manifest_hash':canonical_id('feature_manifest',features),
        'rule':rule,'capability':capability,'quality_ledger':ledger}
    evaluation=evaluate_rule_snapshot(features,batch)
    context={'feature_manifest':features,'batch_context':batch,'count_input':data,
        'sources':[{'revision_id':revision,'artifact':raw,'adapter':adapter,'normalization_policy':normalization}],
        'artifact_root':str(root),'build_root':str(settings['build_root']),'preview_limit':1000}
    bundles=[package_evidence(candidate,context) for candidate in evaluation['candidates']]
    by_signal={b['signal_id']:b['bundle_id'] for b in bundles}
    staged=work/f'analysis-{minimum_lines}.duckdb'
    with duckdb.connect(str(staged),config={'threads':settings.get('analytics_threads',2),
            'memory_limit':f"{settings.get('analytics_memory_limit_bytes',256*1024**2)}B",
            'max_temp_directory_size':f"{settings.get('spill_limit_bytes',256*1024**2)}B",
            'temp_directory':str(Path(settings['build_root'])/'seed-spill')}) as writer:
        writer.execute('CREATE TABLE signal_index(signal_id VARCHAR,bundle_id VARCHAR,payload_json VARCHAR)')
        writer.execute('CREATE TABLE evaluation_index(evaluation_id VARCHAR,payload_json VARCHAR)')
        for candidate in evaluation['candidates']:
            writer.execute('INSERT INTO signal_index VALUES (?,?,?)',[candidate['signal_id'],by_signal[candidate['signal_id']],canonical_json(candidate).decode()])
        writer.execute('INSERT INTO evaluation_index VALUES (?,?)',[evaluation['evaluation_id'],canonical_json(evaluation).decode()])
    publication=prepare_snapshot(_store(staged,root),context,bundles,str(uuid4()))
    record=publish_snapshot(db,publication,channel,0 if channel else None)
    return record,scope


def _status(db,settings,scenario,work,snapshot,scope):
    from fraud_buster.references.publication import publish_status_context
    from fraud_buster.references.adapters import resolve_policy
    root=Path(settings['artifact_root']);adapter=json.loads(Path('config/adapters/revoked.v1.json').read_text())
    values={'npi':scenario['billing_npi'],'reason':'Fictional revocation','enrollment_id':'fictional',
        'raw_effective_date':date(2018,9,15),'raw_bar_expiration':date(2026,12,31)}
    schema=pa.schema([(name,pa.date32() if item['type']=='date32[day]' else pa.string()) for name,item in adapter['required_columns'].items()])
    row={name:values.get(item['logical'],'Fictional') for name,item in adapter['required_columns'].items()}
    staged=work/'status.parquet';pq.write_table(pa.Table.from_pylist([row],schema=schema),staged)
    raw=_store(staged,root);adapter['pinned_artifact_sha256']=raw['sha256'];dates={'observed':scenario['reference_observed']}
    revision=_register(db,raw,adapter,dates,'Medicare','provider')
    source={'revision_id':revision,'artifact':raw,'adapter':adapter,'metadata':dates|{'cohort':'fictional'}}
    subject={k:v for k,v in scope.items() if k!='provider_role'}|{'role':scope['provider_role'],'npi':scenario['billing_npi'],'state':None}
    policy=json.loads(Path('config/status-mappings/synthetic.v1.json').read_text())
    rule=resolve_rule('R002',{'implementation_commit':'d'*40,'reference_policy_hash':resolve_policy(policy)[1],
        'categories':['contemporaneous_action','boundary_ambiguity'],'selection_reviewer':'fictional-local-reviewer','selection_evidence':'local bounded scenario'})
    return publish_status_context(db,snapshot,subject,'2018-09',[source],policy,rule,root)


def _relationships(db,settings,scenario,work):
    from fraud_buster.features.relationships import build_edges
    from fraud_buster.features.relationship_publication import publish_relationships
    root=Path(settings['artifact_root']);adapter=json.loads(Path('config/adapters/ndc.v1.json').read_text())
    base={'prescribing_npi':'1999999984','ndc':'00123456789','service_month':'2020-02','beneficiaries':11,'source_amount':float('nan')}
    rows=[base|{'billing_npi':npi,'released_lines':lines} for npi,lines in [('1234567893',12),('1000000004',18),(None,24)]]
    schema=pa.schema([(name,{'string':pa.string(),'int64':pa.int64(),'double':pa.float64()}[col['type']]) for name,col in adapter['required_columns'].items()])
    staged=work/'relationships.parquet';pq.write_table(pa.Table.from_pylist([{name:row[col['logical']] for name,col in adapter['required_columns'].items()} for row in rows],schema=schema),staged)
    raw=_store(staged,root);adapter['pinned_artifact_sha256']=raw['sha256'];dates={'observed':scenario['relationship_observed']}
    revision=_register(db,raw,adapter,dates)
    product={'contract_version':1,'version':'fictional-local-v1','source_semantics':'raw_exact','fixture_only':True,
        'observed':scenario['reference_observed'],'reviewer':'fictional-reviewer','review_evidence':'bounded local product fixture',
        'mappings':[{'raw_ndc':'00123456789','product_id':'fictional-product-1','start':'2018-01-01','end_exclusive':'2025-01-01'}]}
    ref=_json(work,'products.json',product,root)
    scope={'dataset':'ndc','program':'Medicaid','provider_role':'billing','cohort':'fictional','revision_ids':[revision]}
    quality={'version':'fictional-local-v1','scope':scope,'minimum_lines':1,'minimum_beneficiaries':1,
        'suppression_basis':'fictional reviewed released-cell limits','duplicate_grain_mode':'reject','max_rows':10000}
    normal={'version':'fictional-local-v1'}
    data={'contract_version':1,'source':{'revision_id':revision,'artifact':raw,'adapter':adapter,'source_dates':dates},
        'product_reference':ref,'normalization_policy':normal,'quality_policy':quality,'foundation_checks':{'integrity':'passed','schema':'passed'}}
    semantic={'revision_ids':[revision],'reference_ids':[canonical_id('product_reference',{'sha256':ref['sha256']})],
        'transform_commit':'c'*40,'policy_hashes':sorted([canonical_id('relationship_policy',quality),canonical_id('normalization_policy',normal)]),
        'config_hashes':sorted([canonical_id('relationship_adapter',adapter),canonical_id('relationship_source_dates',dates)]),
        'dependency_lock_hash':hashlib.sha256(Path('uv.lock').read_bytes()).hexdigest(),'runtime_version':'3.12.14',
        'input_ids':sorted([raw['sha256'],ref['sha256']])}
    context=_context(semantic,settings)
    return publish_relationships(db,build_edges(data,context),context)


def _link(db,settings,work,scope):
    from fraud_buster.linkage.review import register_link_proposal
    root=Path(settings['artifact_root']);observations=[]
    for label,npi in [('known','1234567893'),('missing',None)]:
        row={'record_id':canonical_id('demo_record',{'label':label}),'source_revision_id':scope['revision_ids'][0],
            'scope':scope,'observed_at':'2018-09-01','npi_raw':npi,'name':'Fictional review subject','address':None,
            'independent_attributes':{},'activation':'fixture'}
        row['evidence']=_json(work,label+'.json',row,root);observations.append(row)
    graph={'contract_version':1,'cached_outputs':{},'assets':[
        {'asset_id':'counts','kind':'monthly','months':['2018-09'],'uses_references':False,'depends_on':[]},
        {'asset_id':'identity-counts','kind':'temporal','months':['2018-09'],'uses_references':True,'depends_on':['counts']},
        {'asset_id':'new-evidence','kind':'evidence','months':['2018-09'],'uses_references':False,'depends_on':['identity-counts']}]}
    graph['base_fingerprints']={asset['asset_id']:canonical_id('demo_asset_inputs',{'asset_id':asset['asset_id'],'source_revisions':scope['revision_ids']}) for asset in graph['assets']}
    payload={'contract_version':1,'activation':'fixture','proposal_version':1,'scope':scope,
        'view_key':canonical_id('identity_view_scope',{k:scope[k] for k in ('dataset','program','provider_role','cohort')}),
        'observations':observations,'policy_hash':'b'*64,'config_hash':'c'*64,'basis':'manual_fixture','dependencies':graph}
    payload['evidence']=_json(work,'proposal.json',payload,root);payload['proposal_id']=canonical_id('link_proposal',payload)
    operator={'sub':'local-bootstrap','roles':['administrator'],'data_scopes':[{k:scope[k] for k in ('dataset','program','provider_role','cohort')}]}
    return register_link_proposal(db,operator,payload)


def _hash(settings):
    if settings.get('real_demo'):
        from fraud_buster.operations.real_demo import config_hash
        return config_hash(settings)
    seed=settings.get('seed_demo',True)
    if settings.get('external_raw') and seed:raise ValueError('External raw data cannot be fictionally seeded')
    path=Path(settings.get('scenario_file','config/demo/scenarios.json'))
    return hashlib.sha256(path.read_bytes() if seed else b'unseeded-v1').hexdigest()


def verify_local_receipt(connection,settings):
    row=connection.execute("SELECT config_hash,payload FROM local_receipt WHERE receipt_key='bootstrap'").fetchone()
    if row is None:raise ValueError('Local bootstrap has not completed')
    if row[0]!=_hash(settings):raise ValueError('Local seed version changed; upgrade requires explicit operator review')
    for artifact in row[1]['artifacts']:
        if not verify_artifact(artifact):raise IntegrityFailure('Local seed evidence is missing or corrupt')
    if settings.get('real_demo'):
        from fraud_buster.operations.real_demo import verify_source_state
        if row[1]['state']!='real_data':raise ValueError('Real demo receipt is missing')
        verify_source_state(settings,row[1])
    return row[1]


def seed_local_demo(connection,settings:dict[str,object])->dict[str,object]:
    if settings.get('real_demo'):
        from fraud_buster.operations.real_demo import seed_real_demo
        return seed_real_demo(connection,settings)
    digest=_hash(settings)
    with connection.transaction():
        connection.execute('SELECT pg_advisory_xact_lock(%s)',(1900190020,))
        if connection.execute("SELECT 1 FROM local_receipt WHERE receipt_key='bootstrap'").fetchone():return verify_local_receipt(connection,settings)
        if settings.get('seed_demo',True):
            with tempfile.TemporaryDirectory(dir=settings['raw_root'],prefix='local-demo-') as temporary:
                work=Path(temporary);scenario=json.loads(Path(settings.get('scenario_file','config/demo/scenarios.json')).read_bytes())
                counts,scope=_counts(connection,settings,scenario,work)
                historical,_=_counts(connection,settings,scenario,work,minimum_lines=1000,channel=None)
                status=_status(connection,settings,scenario,work,counts['snapshot_id'],scope)
                relationships=_relationships(connection,settings,scenario,work)
                link=_link(connection,settings,work,scope)
            # Freeze the bounded bootstrap object inventory; later user exports are not seed inputs.
            artifacts=[{'contract_version':1,'root':str(settings['artifact_root']),'uri':path.as_uri(),'sha256':path.name,'bytes':path.stat().st_size,'state':'complete'}
                for path in sorted(Path(settings['artifact_root']).glob('objects/sha256/*/*')) if not path.name.startswith('.')]
            receipt={'contract_version':1,'activation':'fixture','state':'seeded','seed_hash':digest,
                'counts':counts,'historical':historical,'status_context':status,'relationships':relationships,'link':link,'artifacts':artifacts}
        else:receipt={'contract_version':1,'activation':'fixture','state':'unseeded','seed_hash':digest,'artifacts':[]}
        connection.execute("INSERT INTO local_receipt(receipt_key,config_hash,payload) VALUES('bootstrap',%s,%s)",(digest,Jsonb(receipt)))
        return receipt
