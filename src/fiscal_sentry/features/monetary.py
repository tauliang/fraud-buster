"""Comparable signed monetary exposure, isolated from count signals and cases."""
from collections import defaultdict
from decimal import Decimal,InvalidOperation,localcontext
import hashlib
import json
from pathlib import Path
import tempfile
from time import monotonic
from typing import Annotated
import pyarrow.parquet as pq
from pydantic import BaseModel,ConfigDict,StrictInt,Field
from fiscal_sentry.contracts.errors import IntegrityFailure,CapabilityBlocked
from fiscal_sentry.contracts.identity import canonical_id,canonical_json
from fiscal_sentry.contracts.manifests import validate_manifest
from fiscal_sentry.curation.common import amount,npi
from fiscal_sentry.features.contracts import RunContext
from fiscal_sentry.quality.contracts import QualityPolicy
from fiscal_sentry.quality.ledger import build_ledger
from fiscal_sentry.quality.validation import validate_ledger
from fiscal_sentry.quality.eligibility import evaluate_capability
from fiscal_sentry.quality.monetary_policy import MonetaryPolicy,PolicyEvidence,ApprovalNote,qualify_monetary_policy,read_record
from fiscal_sentry.storage.artifacts import ArtifactManifest,commit_artifact,verify_artifact
from fiscal_sentry.storage.mounts import artifact_path


class MonetaryInput(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    contract_version: Annotated[StrictInt,Field(ge=1,le=1)]
    facts: ArtifactManifest
    quality_policy: dict[str,object]
    ledger: dict[str,object]
    policy: MonetaryPolicy
    policy_evidence: dict[str,object]
    qualification: dict[str,object]


def build_monetary_features(input_manifest:dict[str,object],context:dict[str,object])->dict[str,object]:
    begin=monotonic();data=MonetaryInput.model_validate(input_manifest).model_dump()
    run=RunContext.model_validate(context);quality=QualityPolicy.model_validate(data['quality_policy'])
    def check_deadline():
        if monotonic()-begin>run.resource_limits.timeout_seconds:raise CapabilityBlocked('Monetary build exceeded its deadline')
    check_deadline()
    ledger=validate_ledger(data['ledger']);given=data['qualification']
    if given.get('qualification_id')!=canonical_id('monetary_qualification',{k:v for k,v in given.items() if k!='qualification_id'}):raise ValueError('Monetary qualification seal changed')
    if (ledger['capability']!='monetary_comparison' or ledger['scope']!=quality.scope.model_dump()
            or ledger['scope']!=data['policy']['scope'] or run.revision_ids!=ledger['scope']['revision_ids']):raise ValueError('Monetary cohort escapes its pinned scope')
    if (run.input_ids!=sorted([data['facts']['sha256'],ledger['ledger_id'],given['qualification_id']])
            or run.policy_hashes!=sorted([ledger['policy_hash'],given['policy_hash']])):raise ValueError('Monetary inputs differ from the resolved run')
    if not verify_artifact(data['facts']):raise IntegrityFailure('Monetary source facts are inaccessible or corrupt')
    qualification=qualify_monetary_policy(data['policy'],data['policy_evidence'])
    basis={'contract_version':1,'asset_name':'monetary_observed_exposure','snapshot_id':run.snapshot_id,
        'scope':ledger['scope'],'activation':qualification['activation'],'metric_class':'qualified_observed_exposure',
        'currency':data['policy']['currency'],'policy':data['policy'],'qualification':qualification,
        'source_amount':None,'qualified_observed_exposure':None,'benchmark_amount':None,'benchmark_difference':None,
        'confirmed_improper_payment':None,'coverage':{'input_rows':ledger['input_rows'],'selected_rows':ledger['selected_rows'],
            'primary_exclusions':ledger['primary_exclusions'],'row_sets':ledger['row_sets'],'denominator':data['policy']['denominator']},
        'inputs':[{'revision_id':revision,'sha256':data['facts']['sha256']} for revision in run.revision_ids],
        'outputs':[],'policy_hashes':run.policy_hashes,'config_hashes':run.config_hashes,
        'transform_commit':run.transform_commit,'dependency_lock_hash':run.dependency_lock_hash,'runtime_version':run.runtime_version}
    def blocked(reasons):
        payload=basis|{'status':'blocked','state':'blocked','reasons':sorted(set(reasons))}
        return payload|{'asset_version':canonical_id('blocked_monetary_asset',payload)}
    if qualification['status']!='available':return blocked(qualification['reasons'])
    if qualification!=given:raise ValueError('Monetary approval differs from the pinned qualification')
    note=ApprovalNote.model_validate_json(canonical_json(read_record(data['policy_evidence']['approval'])))
    decision_policy={'version':data['policy']['version'],'expected_scope':ledger['scope'],
        'as_of':PolicyEvidence.model_validate_json(canonical_json(data['policy_evidence'])).as_of,
        'approval':{'reviewer':note.reviewer,'justification':'Approved monetary interpretation','scope_hash':ledger['root_scope_hash'],
            'policy_version':data['policy']['version'],'expires_at':note.expires_at,
            'source_interpretation':data['policy']['source_interpretation'],'adjustment_treatment':data['policy']['adjustment_treatment'],
            'code_cohort_scope':data['policy']['code'],'denominator':data['policy']['denominator'],
            'unresolved_value_handling':data['policy']['unresolved_value_handling'],'evidence':data['policy_evidence']['approval']}}
    decision=evaluate_capability('monetary_comparison',{'ledger':ledger},decision_policy)
    if decision['status']!='available':return blocked(decision['reasons'])
    try:source=pq.ParquetFile(artifact_path(data['facts']))
    except (OSError,ValueError):raise IntegrityFailure('Monetary facts are not readable Parquet') from None
    if source.metadata.num_rows!=ledger['input_rows'] or source.metadata.num_rows>quality.max_rows:raise ValueError('Monetary facts do not cover the complete bounded cohort')
    rows=[];loaded_bytes=0
    for batch in source.iter_batches(batch_size=1024):
        loaded_bytes+=batch.nbytes
        if loaded_bytes>run.resource_limits.memory_mb*1024**2//4:raise CapabilityBlocked('Monetary input exceeds the memory budget')
        check_deadline()
        rows.extend(batch.to_pylist())
    if build_ledger(rows,'monetary_comparison',data['quality_policy'])!=ledger:raise ValueError('Monetary source population differs from its pinned ledger')
    check_deadline()
    selected={r['source_row_id'] for r in ledger['row_sets']['selected']['locators']}
    categories={r['source_row_id']:category for category,rs in ledger['row_sets'].items() for r in rs['locators']}
    policy=data['policy'];comparison=policy['comparison'];groups=defaultdict(list);originals=[]
    with localcontext() as decimal_context:
        decimal_context.prec=80
        diagnostic=Decimal(0);qualified=Decimal(0);benchmark=Decimal(0)
        for row in rows:
            check_deadline()
            normalized,status,difference=amount(row.get('source_amount_raw'))
            if status!=row.get('amount_status') or normalized!=row.get('amount_decimal'):raise IntegrityFailure('Monetary normalization does not match preserved originals')
            originals.append({k:row[k] for k in ('source_row_id','source_revision_id','row_group','row_in_group','physical_ordinal')}|
                {'original_amount':str(row.get('source_amount_raw')),'original_type':type(row.get('source_amount_raw')).__name__,
                 'normalized_amount':None if normalized is None else format(normalized,'.2f'),'normalization_difference':difference,
                 'amount_status':status,'primary_population':categories[row['source_row_id']]})
            if normalized is not None:diagnostic+=normalized
            if row['source_row_id'] not in selected:continue
            if row.get('billing_npi')!=npi(row.get('billing_npi_raw'))[0]:raise IntegrityFailure('Monetary normalized identity differs from its source')
            code=row.get('hcpcs' if ledger['scope']['dataset']=='hcpcs' else 'ndc')
            if code!=policy['code'] or any(row.get(field)!=policy[field] for field in ('units','payer','state','service_context')):return blocked(['comparable_context_unavailable_or_mismatched'])
            try:
                raw_units=row.get('comparable_units')
                if isinstance(raw_units,bool) or not isinstance(raw_units,(str,Decimal,int)):raise ValueError()
                if isinstance(raw_units,str) and len(raw_units)>4096:return blocked(['comparable_units_precision_unsupported'])
                units=Decimal(raw_units)
                if not units.is_finite() or not 0<units<Decimal('1e36'):raise ValueError()
            except (ValueError,InvalidOperation):return blocked(['comparable_units_unavailable'])
            if units.as_tuple().exponent < -1024:return blocked(['comparable_units_precision_unsupported'])
            rate=Decimal(comparison['unit_rate']) if comparison['method']=='approved_unit_rate' else Decimal(1)
            decimal_context.prec=max(decimal_context.prec,len(units.as_tuple().digits)+len(rate.as_tuple().digits)+4,
                36-min(units.as_tuple().exponent,0)+len(str(len(rows)))+4)
            expected=None
            if comparison['method']=='approved_unit_rate':
                expected,expected_status,_=amount(units*Decimal(comparison['unit_rate']))
                if expected_status!='valid':return blocked(['decimal_overflow'])
                benchmark+=expected
            qualified+=normalized
            key=(row['billing_npi'],code,row['service_month'].isoformat())
            groups[key].append({'source_row_id':row['source_row_id'],'amount':normalized,'units':units,'benchmark':expected})
        features=[]
        for (provider,code,month),cells in sorted(groups.items()):
            check_deadline()
            observed=sum((cell['amount'] for cell in cells),Decimal(0));expected=None
            if comparison['method']=='approved_unit_rate':expected=sum((cell['benchmark'] for cell in cells),Decimal(0))
            if any(amount(value)[1]!='valid' for value in ([observed] if expected is None else [observed,expected,observed-expected])):return blocked(['decimal_overflow'])
            features.append({'provider':provider,'provider_role':ledger['scope']['provider_role'],'program':ledger['scope']['program'],
                'code':code,'month':month,'metric_class':'qualified_observed_exposure','qualified_observed_exposure':format(observed,'.2f'),
                'comparable_units':str(sum((cell['units'] for cell in cells),Decimal(0))),
                'benchmark_amount':None if expected is None else format(expected,'.2f'),
                'benchmark_difference':None if expected is None else format(observed-expected,'.2f'),
                'confirmed_improper_payment':None,'contributing_source_row_ids':[cell['source_row_id'] for cell in cells]})
        totals=[diagnostic,qualified]+([benchmark,qualified-benchmark] if comparison['method']=='approved_unit_rate' else [])
        if any(amount(v)[1]!='valid' for v in totals):return blocked(['decimal_overflow'])
        basis.update(source_amount=format(diagnostic,'.2f'),qualified_observed_exposure=format(qualified,'.2f'),
            benchmark_amount=format(benchmark,'.2f') if comparison['method']=='approved_unit_rate' else None,
            benchmark_difference=format(qualified-benchmark,'.2f') if comparison['method']=='approved_unit_rate' else None)
    evidence=basis|{'status':'available','features':features,'original_cells':originals,'facts':data['facts'],
        'quality_policy':data['quality_policy'],'ledger':ledger,'capability':decision}
    version=canonical_id('monetary_asset',{'fingerprint':run.fingerprint,'qualification_id':qualification['qualification_id'],'contract':'approved-unit-rate-v1'})
    outputs=[]
    with tempfile.TemporaryDirectory(prefix='.monetary-',dir=run.build_root) as temporary:
        from fiscal_sentry.runtime.build_context import assert_attempt_owner
        assert_attempt_owner(run.model_dump())
        staged=[];staging_bytes=0
        for name,payload,count in [('features',{'contract_version':1,'snapshot_id':run.snapshot_id,'policy':policy,'features':features},len(features)),('evidence',evidence,len(rows))]:
            check_deadline()
            encoded=canonical_json(payload)
            check_deadline()
            staging_bytes+=len(encoded)
            if staging_bytes>run.resource_limits.spill_mb*1024**2:raise CapabilityBlocked('Monetary JSON staging exceeds the spill budget')
            path=Path(temporary)/(name+'.json');path.write_bytes(encoded)
            check_deadline()
            staged.append((name,path,count,hashlib.sha256(encoded).hexdigest()))
        for name,path,count,digest in staged:
            check_deadline();assert_attempt_owner(run.model_dump())
            manifest=commit_artifact(path,Path(run.artifact_root),digest)
            check_deadline()
            outputs.append(manifest|{'rows':count,'schema_version':'monetary-'+name+'-v1','partition_bounds':{'code':policy['code']}})
    check_deadline()
    result=validate_manifest(basis|{'asset_version':version,'run_id':run.run_id,'state':'complete','status':'available','reasons':[],
        'outputs':outputs,'resource_limits':run.resource_limits.model_dump(),'checks':[{'name':'monetary_qualification','outcome':'passed'},{'name':'complete_population_replay','outcome':'passed'}]})
    check_deadline()
    return result
