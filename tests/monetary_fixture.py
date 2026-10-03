"""Fictional operator approvals; no HHS payment interpretation or live rate."""
from datetime import datetime,timezone
from pathlib import Path
import hashlib
from fiscal_sentry.contracts.identity import canonical_id,canonical_json
from fiscal_sentry.storage.artifacts import commit_artifact

SCOPE={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','revision_ids':['a'*64],'cohort':'fictional-monetary'}

def artifact(tmp_path,name,payload):
    root=tmp_path/'objects';root.mkdir(exist_ok=True)
    path=tmp_path/name;path.write_bytes(canonical_json(payload))
    return commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest())

def approved(tmp_path,**changes):
    policy={'contract_version':1,'version':'fictional-money-v1','scope':SCOPE,'activation':'fixture','code':'A0001',
        'source_interpretation':'fictional adjudicated signed USD amounts','currency':'USD','units':'fictional approved service units',
        'payer':'fictional-payer','state':'XX','service_context':'fictional service setting',
        'adjustment_treatment':'retain_signed','unresolved_value_handling':'exclude_and_disclose',
        'denominator':'documented comparable_units per original cell',
        'comparison':{'method':'approved_unit_rate','unit_rate':'2.00','rate_basis':'fictional externally approved rate'}}|changes
    binding={'policy_hash':canonical_id('monetary_policy',policy),'scope_hash':canonical_id('quality_scope',policy['scope']),'activation':'fixture'}
    methodology=artifact(tmp_path,'methodology.json',binding|{'fictional':True,'interpretation':'test-only methodology'})
    rate=artifact(tmp_path,'rate.json',binding|{'fictional':True,'unit_rate':'2.00','units':policy['units']})
    approval=artifact(tmp_path,'approval.json',{'contract_version':1,'kind':'monetary_policy_approval',
        'policy_hash':canonical_id('monetary_policy',policy),'scope_hash':canonical_id('quality_scope',policy['scope']),
        'methodology_sha256':methodology['sha256'],'rate_evidence_sha256':rate['sha256'],
        'reviewer':'fictional-reviewer','authority':'monetary_policy_reviewer','activation':policy['activation'],
        'approved_at':'2024-01-01T00:00:00Z','expires_at':'2025-01-01T00:00:00Z'})
    evidence={'as_of':'2024-02-01T00:00:00Z','approval':approval,'methodology':methodology,'rate_evidence':rate}
    return policy,evidence


def repin(manifest,context):
    from fiscal_sentry.contracts.identity import input_fingerprint
    from fiscal_sentry.quality.monetary_policy import qualify_monetary_policy
    from fiscal_sentry.quality.contracts import QualityPolicy
    manifest['qualification']=qualify_monetary_policy(manifest['policy'],manifest['policy_evidence'])
    context.update(revision_ids=manifest['policy']['scope']['revision_ids'],
        input_ids=sorted([manifest['facts']['sha256'],manifest['ledger']['ledger_id'],manifest['qualification']['qualification_id']]),
        policy_hashes=sorted([manifest['ledger']['policy_hash'],manifest['qualification']['policy_hash']]))
    semantic={k:context[k] for k in ('revision_ids','reference_ids','transform_commit','policy_hashes','config_hashes','dependency_lock_hash','runtime_version','input_ids')}
    context['fingerprint']=input_fingerprint(semantic);context['snapshot_id']=context['fingerprint']
    return manifest,context


def feature_input(tmp_path):
    from datetime import date
    from decimal import Decimal
    from uuid import uuid4
    import pyarrow as pa
    import pyarrow.parquet as pq
    from fiscal_sentry.quality.ledger import build_ledger
    policy,evidence=approved(tmp_path)
    quality={'version':'fictional-quality-v1','scope':SCOPE,'minimum_lines':1,'minimum_beneficiaries':1,'suppression_basis':'fictional-methodology'}
    rows=[]
    for i,(original,normalized,units,lines) in enumerate([(20.005,'20.01','10',21),(-5.,'-5.00','2',21),(100.,'100.00','3',-1)]):
        rows.append({'source_revision_id':'a'*64,'source_row_id':canonical_id('source_row',{'revision_id':'a'*64,'row_group':0,'row_in_group':i}),
            'row_group':0,'row_in_group':i,'physical_ordinal':i,'policy_hash':'b'*64,'dataset':'hcpcs','program':'Medicaid',
            'billing_npi':'1234567893','billing_npi_raw':'1234567893','servicing_npi':'1234567893','servicing_npi_raw':'1234567893',
            'hcpcs':'A0001','service_month':date(2024,i+1,1),'released_lines':lines,'beneficiaries':1,'flags':[],
            'source_amount_raw':original,'amount_decimal':Decimal(normalized),'amount_rounding_difference':'-0.005' if i==0 else '0.00',
            'amount_status':'valid','amount_semantics_status':'qualified','comparable_units':units,'units':policy['units'],
            'payer':policy['payer'],'state':policy['state'],'service_context':policy['service_context']})
    stage=tmp_path/'facts.parquet';pq.write_table(pa.Table.from_pylist(rows),stage)
    root=tmp_path/'objects'
    facts=commit_artifact(stage,root,hashlib.sha256(stage.read_bytes()).hexdigest())
    manifest={'contract_version':1,'facts':facts,'quality_policy':quality,'ledger':build_ledger(rows,'monetary_comparison',quality),
        'policy':policy,'policy_evidence':evidence,'qualification':{}}
    build=tmp_path/'build';build.mkdir();published=tmp_path/'published';published.mkdir()
    context={'run_id':str(uuid4()),'attempt':1,'revision_ids':SCOPE['revision_ids'],'reference_ids':[],
        'transform_commit':'c'*40,'policy_hashes':[],'config_hashes':[canonical_id('monetary_configuration',{'contract':'approved-unit-rate-v1'})],
        'dependency_lock_hash':'d'*64,'runtime_version':'fictional-runtime','input_ids':[],
        'build_root':str(build),'artifact_root':str(published),'resource_limits':{'threads':1,'memory_mb':64,'spill_mb':64,'timeout_seconds':30},'owner_token':str(uuid4())}
    return repin(manifest,context)
