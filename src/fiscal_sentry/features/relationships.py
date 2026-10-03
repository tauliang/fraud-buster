"""Qualified monthly NDC role co-occurrence, never ownership or allegations.

Trusted pipeline configuration supplies dated review evidence. Exact raw NDC
matches preserve leading zeros; this module does not infer product mappings.
"""
from collections import defaultdict,Counter
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib,json
from typing import Literal
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import Field,StrictInt,model_validator
from fiscal_sentry.references.adapters import Strict
from fiscal_sentry.features.contracts import RunContext
from fiscal_sentry.features.monthly import artifact_path,_publish
from fiscal_sentry.contracts.identity import canonical_id,canonical_json
from fiscal_sentry.contracts.manifests import validate_manifest
from fiscal_sentry.contracts.errors import CapabilityBlocked,IntegrityFailure
from fiscal_sentry.quality.contracts import Scope,Hash,Text
from fiscal_sentry.curation.common import NormalizationPolicy
from fiscal_sentry.curation.normalize import normalize_cell
from fiscal_sentry.curation.reader import LOCATORS,read_located_batches
from fiscal_sentry.ingestion.contracts import Adapter
from fiscal_sentry.storage.artifacts import ArtifactManifest,verify_artifact


def iso(value):
    parsed=date.fromisoformat(value)
    if parsed.isoformat()!=value:raise ValueError('Explicit ISO date required')
    return parsed


class Product(Strict):
    raw_ndc: Text
    product_id: Text
    start: Text
    end_exclusive: Text|None

    @model_validator(mode='after')
    def dates(self):
        start=iso(self.start)
        if self.end_exclusive is not None and iso(self.end_exclusive)<=start:raise ValueError('Product interval must be increasing')
        return self


class ProductReference(Strict):
    contract_version: Literal[1]
    version: Text
    source_semantics: Literal['raw_exact','unknown']
    fixture_only: bool
    observed: Text
    reviewer: Text|None
    review_evidence: Text|None
    mappings: list[Product]=Field(max_length=10000)

    @model_validator(mode='after')
    def reviewed_dates(self):
        iso(self.observed)
        if (self.reviewer is None)!=(self.review_evidence is None):raise ValueError('Reviewer and evidence must be paired')
        groups=defaultdict(list)
        for item in self.mappings:groups[item.raw_ndc].append(item)
        for entries in groups.values():
            last=None
            for entry in sorted(entries,key=lambda item:item.start):
                if last is not None and (last.end_exclusive is None or entry.start<last.end_exclusive):raise ValueError('Product mappings overlap')
                last=entry
        return self


class Policy(Strict):
    version: Text
    scope: Scope
    minimum_lines: StrictInt=Field(ge=0)
    minimum_beneficiaries: StrictInt=Field(ge=0)
    suppression_basis: Text
    duplicate_grain_mode: Literal['reject']
    max_rows: StrictInt=Field(ge=1,le=100000)


class Source(Strict):
    revision_id: Hash
    artifact: ArtifactManifest
    adapter: Adapter
    source_dates: dict[str,str]


class Input(Strict):
    contract_version: Literal[1]
    source: Source
    product_reference: ArtifactManifest
    normalization_policy: dict[str,object]
    quality_policy: Policy
    foundation_checks: dict[str,Literal['passed','failed','not_evaluated']]


EDGE_SCHEMA=pa.schema([
    ('edge_id',pa.string()),('prescribing_npi',pa.string()),('billing_npi',pa.string()),
    ('program',pa.string()),('raw_ndc',pa.string()),('product_id',pa.string()),('month',pa.string()),
    ('released_lines',pa.int64()),('source_cells',pa.int64()),('known_denominator_lines',pa.int64()),
    ('concentration',pa.struct([('numerator',pa.int64()),('denominator',pa.int64())]))])


def validate_inputs(input_manifest,context):
    model=Input.model_validate(input_manifest);run=RunContext.model_validate(context)
    source=model.source;policy=model.quality_policy;adapter=source.adapter
    if policy.scope.dataset!='ndc' or adapter.key!='ndc' or adapter.dataset_id!='medicaid-provider-spending-ndc' or adapter.program!='Medicaid':raise ValueError('Relationships require the NDC Medicaid source')
    if policy.scope.revision_ids!=[source.revision_id] or run.revision_ids!=policy.scope.revision_ids:raise ValueError('Source revisions escape the qualified scope')
    if source.revision_id!=canonical_id('dataset_revision',{'dataset_id':adapter.dataset_id,'artifact_hash':source.artifact.sha256}) or adapter.pinned_artifact_sha256!=source.artifact.sha256:raise ValueError('Source revision differs from pinned bytes')
    if 'observed' not in source.source_dates:raise ValueError('Source observation date is required')
    for value in source.source_dates.values():iso(value)
    NormalizationPolicy.model_validate(model.normalization_policy)
    expected={'input_ids':sorted([source.artifact.sha256,model.product_reference.sha256]),
      'reference_ids':[canonical_id('product_reference',{'sha256':model.product_reference.sha256})],
      'policy_hashes':sorted([canonical_id('relationship_policy',policy.model_dump()),canonical_id('normalization_policy',model.normalization_policy)]),
      'config_hashes':sorted([canonical_id('relationship_adapter',adapter.model_dump()),canonical_id('relationship_source_dates',source.source_dates)])}
    for name,values in expected.items():
        if getattr(run,name)!=values:raise ValueError('Relationship inputs differ from resolved run identities')
    if not model.foundation_checks or any(value!='passed' for value in model.foundation_checks.values()):raise CapabilityBlocked('Relationship foundation checks are unavailable')
    if source.artifact.bytes>100*1024**2 or model.product_reference.bytes>10*1024**2:raise IntegrityFailure('Relationship input exceeds the complete pilot byte budget')
    if not verify_artifact(source.artifact.model_dump()) or not verify_artifact(model.product_reference.model_dump()):raise IntegrityFailure('Pinned relationship inputs are unavailable')
    try:reference=ProductReference.model_validate(json.loads(artifact_path(model.product_reference.model_dump()).read_bytes()))
    except (OSError,ValueError):raise ValueError('Invalid dated product reference') from None
    if reference.source_semantics!='raw_exact' or reference.reviewer is None or not reference.mappings:raise CapabilityBlocked('Dated reviewed product interpretation is unavailable')
    if reference.fixture_only and policy.scope.cohort!='fictional':raise CapabilityBlocked('Synthetic product mapping cannot qualify a live cohort')
    return model,run,reference


def build_edges(input_manifest:dict[str,object],context:dict[str,object])->dict[str,object]:
    model,run,reference=validate_inputs(input_manifest,context)
    source=model.source;policy=model.quality_policy;adapter=source.adapter
    path=artifact_path(source.artifact.model_dump())
    with pq.ParquetFile(path) as parquet:
        schema=parquet.schema_arrow;row_count=parquet.metadata.num_rows
    if row_count>policy.max_rows:raise IntegrityFailure('Relationship source exceeds complete row budget')
    names=adapter.required_columns
    from fiscal_sentry.curation.ndc import REQUIRED
    if not REQUIRED<={column.logical for column in names.values()} or len({column.logical for column in names.values()})!=len(names):raise ValueError('Required relationship mappings are missing or duplicated')
    if len(set(schema.names))!=len(schema.names) or set(schema.names)&set(LOCATORS.names) or set(schema.names)-names.keys()-adapter.allowed_additive_columns.keys():raise ValueError('Unreviewed or colliding publisher columns')
    for name,column in names.items():
        if name not in schema.names or str(schema.field(name).type)!=column.type:raise ValueError('Publisher schema differs from reviewed adapter')
    for name,kind in adapter.allowed_additive_columns.items():
        if name in schema.names and str(schema.field(name).type)!=kind:raise ValueError('Reviewed additive column type differs')
    products=defaultdict(list)
    for mapping in reference.mappings:products[mapping.raw_ndc].append(mapping)
    groups=defaultdict(list);coverage=defaultdict(lambda:{'known_denominator_lines':0,'unknown_counterparty_lines':0,'qualified_product_lines':0,'source_cells':0})
    billing_coverage=defaultdict(coverage.default_factory)
    lineage=[];exclusions=Counter();grains=set();unassigned_role_lines=0
    for batch in read_located_batches(path,source.revision_id):
        for raw in batch.to_pylist():
            original={column.logical:raw[name] for name,column in names.items()}
            cell=normalize_cell('ndc',original,model.normalization_policy)
            locator={key:raw[key] for key in LOCATORS.names}
            # Binary monetary values remain in the pinned Parquet; JSON keeps a
            # diagnostic text representation, never a qualified monetary metric.
            diagnostic=original|{'source_amount':None if original['source_amount'] is None else str(original['source_amount'])}
            reason=None;product=None
            if cell['service_month_status']!='valid':reason='invalid_month'
            elif cell['released_lines_status']!='valid':reason='unavailable_lines'
            elif cell['beneficiaries_status']!='valid':reason='unavailable_beneficiaries'
            elif cell['released_lines']<policy.minimum_lines or cell['beneficiaries']<policy.minimum_beneficiaries:reason='below_reviewed_source_threshold'
            elif cell['ndc_status']!='present':reason='missing_product'
            else:
                matches=[item for item in products[original['ndc']] if iso(item.start)<=cell['service_month'] and (item.end_exclusive is None or cell['service_month']<iso(item.end_exclusive))]
                month=cell['service_month'];end=date(month.year+(month.month==12),month.month%12+1,1)
                if len(matches)!=1 or matches[0].end_exclusive is not None and iso(matches[0].end_exclusive)<end:raise CapabilityBlocked('Product cohort has no unique reviewed mapping covering the whole month')
                product=matches[0].product_id

            record={'locator':locator,'original':diagnostic,'raw_ndc':original['ndc'],'product_id':product,'reason':reason,
                'billing_npi_status':cell['billing_npi_status'],'prescribing_npi_status':cell['prescribing_npi_status']}
            lineage.append(record)
            if reason is not None:exclusions[reason]+=1;continue
            billing_usable=cell['billing_npi_status']=='structurally_valid'
            prescribing_usable=cell['prescribing_npi_status']=='structurally_valid'
            grain=(cell['billing_npi'] if billing_usable else original['billing_npi'],cell['prescribing_npi'] if prescribing_usable else original['prescribing_npi'],original['ndc'],original['service_month'])
            if grain in grains:raise CapabilityBlocked('Original NDC grain is duplicated and unresolved')
            grains.add(grain)
            month=cell['service_month'].isoformat()[:7]
            if not billing_usable and not prescribing_usable:
                record['reason']='unusable_provider_roles';exclusions['unusable_provider_roles']+=1
                unassigned_role_lines+=cell['released_lines'];continue
            for usable,other_usable,identity,store in ((prescribing_usable,billing_usable,cell['prescribing_npi'],coverage),(billing_usable,prescribing_usable,cell['billing_npi'],billing_coverage)):
                if usable:
                    item=store[(identity,original['ndc'],product,month)]
                    item['qualified_product_lines']+=cell['released_lines'];item['source_cells']+=1
                    item['known_denominator_lines' if other_usable else 'unknown_counterparty_lines']+=cell['released_lines']
            if not prescribing_usable:record['reason']='unknown_prescriber'
            elif not billing_usable:record['reason']='unknown_counterparty'
            else:groups[(cell['prescribing_npi'],original['ndc'],product,month,cell['billing_npi'])].append((cell['released_lines'],locator))
    if len(lineage)!=row_count:raise IntegrityFailure('Relationship source row conservation failed')
    edges=[]
    for key,contributors in sorted(groups.items()):
        prescriber,raw_ndc,product,month,billing=key;denominator=coverage[key[:4]]['known_denominator_lines'];lines=sum(value for value,_ in contributors)
        identity=canonical_id('relationship_edge',{'snapshot_id':run.snapshot_id,'prescribing_npi':prescriber,'billing_npi':billing,'raw_ndc':raw_ndc,'product_id':product,'month':month})
        edges.append({'edge_id':identity,'prescribing_npi':prescriber,'billing_npi':billing,'program':'Medicaid','raw_ndc':raw_ndc,'product_id':product,'month':month,
          'released_lines':lines,'source_cells':len(contributors),'known_denominator_lines':denominator,'concentration':None if denominator==0 else {'numerator':lines,'denominator':denominator}})
    def summarize(store,role):
        summaries=[]
        for key,value in sorted(store.items()):
            identity,raw_ndc,product,month=key;total=value['qualified_product_lines']
            summaries.append({role+'_npi':identity,'raw_ndc':raw_ndc,'product_id':product,'month':month,**value,
              'unknown_fraction':None if total==0 else {'numerator':value['unknown_counterparty_lines'],'denominator':total},
              'concentration_status':'not_applicable_to_billing_role' if role=='billing' else 'available' if value['known_denominator_lines']>0 else 'not_evaluable'})
        return summaries
    summaries=summarize(coverage,'prescribing');billing_summaries=summarize(billing_coverage,'billing')
    with TemporaryDirectory(prefix='.relationships-',dir=run.build_root) as folder:
        staged=Path(folder);pq.write_table(pa.Table.from_pylist(edges,schema=EDGE_SCHEMA),staged/'edges.parquet')
        rows={'contract_version':1,'snapshot_id':run.snapshot_id,'scope':policy.scope.model_dump(),'rows':lineage,'coverage':summaries,'billing_coverage':billing_summaries,'primary_exclusions':dict(exclusions)}
        (staged/'lineage.json').write_bytes(canonical_json(rows))
        from fiscal_sentry.runtime.build_context import assert_attempt_owner
        assert_attempt_owner(run.model_dump())
        months=[item['month'] for item in summaries+billing_summaries];bounds={'start':min(months) if months else None,'end':max(months) if months else None}
        outputs=[_publish(staged/'edges.parquet',Path(run.artifact_root),len(edges),'ndc-edges-v1',bounds),
          _publish(staged/'lineage.json',Path(run.artifact_root),row_count,'relationship-lineage-v1',bounds)]
    payload=validate_manifest({'contract_version':1,'asset_name':'ndc_relationships','asset_version':canonical_id('relationship_asset',{'fingerprint':run.fingerprint}),
      'run_id':run.run_id,'snapshot_id':run.snapshot_id,'scope':policy.scope.model_dump(),'state':'complete','status':'exploratory',
      'inputs':[{'revision_id':source.revision_id,'sha256':source.artifact.sha256}], 'outputs':outputs,
      'checks':[{'name':'source_conservation','outcome':'passed'},{'name':'dated_product_review','outcome':'passed'}],
      'edge_lines':sum(edge['released_lines'] for edge in edges),'unknown_counterparty_lines':sum(item['unknown_counterparty_lines'] for item in summaries+billing_summaries),'unassigned_role_lines':unassigned_role_lines,
      'concentration_scope':'known_subset','coverage':summaries,'billing_coverage':billing_summaries,'source_rows':row_count,'primary_exclusions':dict(exclusions),
      'edge_meaning':'observed role co-occurrence','source_observed':source.source_dates['observed'],'reference_observed':reference.observed,
      'input_manifest':model.model_dump(),'semantic_context':run.semantic_inputs(),
      'limitations':['Known-subset concentration does not describe unknown counterparties.','Edges do not establish ownership, referrals, kickbacks or shared patients.','Beneficiary counts are source-cell values and are never summed.','Absence outside the public release remains unknown.','Product reference observation dates do not establish historical knowledge.']})
    return payload|{'manifest_id':canonical_id('relationship_manifest',payload)}
