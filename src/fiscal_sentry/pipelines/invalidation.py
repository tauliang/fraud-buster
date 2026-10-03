"""Private backfill previews from complete, verified logical replacement scans."""
from collections import defaultdict
from datetime import date
from typing import Annotated,Literal
import pyarrow.parquet as pq
from pydantic import Field,StrictInt,model_validator
from fiscal_sentry.references.adapters import Strict,Text,Hash
from fiscal_sentry.storage.artifacts import ArtifactManifest,verify_artifact
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.contracts.identity import canonical_id


def month(value):
    if not isinstance(value,str) or len(value)!=7 or date.fromisoformat(value+'-01').strftime('%Y-%m')!=value:
        raise ValueError('Expected an exact activity month')
    return value


class Manifest(Strict):
    contract_version:Literal[1]
    snapshot_id:Hash
    dataset_id:Text
    revision_id:Hash
    artifact:ArtifactManifest
    scope:dict[Text,Text]
    month_column:Text
    logical_columns:list[Text]
    adapter_hash:Hash
    policy_hashes:list[Hash]
    reference_ids:list[Hash]
    config_hashes:list[Hash]
    transform_commit:Annotated[str,Field(pattern=r'^[0-9a-f]{40}$')]
    dependency_lock_hash:Hash
    runtime_version:Text
    candidate_ids:list[Hash]
    max_rows:Annotated[StrictInt,Field(ge=1,le=1000000)]

    @model_validator(mode='after')
    def identity(self):
        if set(self.scope)!={'dataset','provider_role','program','cohort'}:raise ValueError('Explicit four-dimensional scope required')
        for key in ('logical_columns','policy_hashes','reference_ids','config_hashes','candidate_ids'):
            values=getattr(self,key)
            if len(values)!=len(set(values)) or (key in ('logical_columns','policy_hashes','config_hashes') and not values):raise ValueError('Distinct resolved sets required')
            setattr(self,key,sorted(values))
        if self.month_column not in self.logical_columns:raise ValueError('Month must be in logical content')
        if self.revision_id!=canonical_id('dataset_revision',{'dataset_id':self.dataset_id,'artifact_hash':self.artifact.sha256}):raise ValueError('Revision differs from complete artifact identity')
        return self


class Asset(Strict):
    asset_id:Text
    kind:Literal['monthly','temporal','rolling','evidence','model']
    months:list[Text]
    uses_references:bool
    depends_on:list[Text]

    @model_validator(mode='after')
    def partitions(self):
        for value in self.months:month(value)
        if len(self.months)!=len(set(self.months)) or len(self.depends_on)!=len(set(self.depends_on)):raise ValueError('Duplicate asset dependencies')
        self.months.sort();self.depends_on.sort()
        return self


class Cache(Strict):
    fingerprint:Hash
    artifact:ArtifactManifest


class Graph(Strict):
    contract_version:Literal[1]
    assets:Annotated[list[Asset],Field(max_length=10000)]
    cached_outputs:dict[Text,Cache]


def _scan(manifest):
    artifact=manifest.artifact.model_dump()
    if artifact['bytes']>100*1024**2 or not verify_artifact(artifact):raise ValueError('Full replacement artifact is unavailable or exceeds budget')
    try:
        reader=pq.ParquetFile(artifact_path(artifact))
        if reader.metadata.num_rows>manifest.max_rows or set(reader.schema_arrow.names)!=set(manifest.logical_columns):raise ValueError('Complete replacement schema/row budget differs')
        if len(reader.schema_arrow.names)!=len(set(reader.schema_arrow.names)):raise ValueError('Ambiguous replacement schema')
        rows=defaultdict(list)
        for batch in reader.iter_batches(batch_size=4096):
            for row in batch.to_pylist():
                key=month(row[manifest.month_column])
                rows[key].append(canonical_id('logical_source_cell',row))
        # Hash again after the complete scan so changed input is not a clean preview.
        if not verify_artifact(artifact):raise ValueError('Replacement changed during scan')
        return {key:canonical_id('logical_month',{'row_hashes':sorted(values)}) for key,values in sorted(rows.items())},sum(map(len,rows.values()))
    except (OSError,TypeError,KeyError) as exc:raise ValueError('Replacement cannot be fully interpreted') from exc


def plan_backfill(old_manifest:dict[str,object],new_manifest:dict[str,object],dependencies:dict[str,object])->dict[str,object]:
    old=Manifest.model_validate(old_manifest);new=Manifest.model_validate(new_manifest);graph=Graph.model_validate(dependencies)
    if old.dataset_id!=new.dataset_id or old.scope!=new.scope:raise ValueError('A backfill cannot change dataset or authorization scope')
    assets={a.asset_id:a for a in graph.assets}
    if len(assets)!=len(graph.assets) or set(graph.cached_outputs)-set(assets):raise ValueError('Duplicate or unknown asset identity')
    order=[];pending=set(assets)
    while pending:
        ready=sorted(key for key in pending if set(assets[key].depends_on)<=set(order))
        if not ready:raise ValueError('Dependency graph is cyclic or contains unknown assets')
        order.extend(ready);pending.difference_update(ready)
    before,old_rows=_scan(old);after,new_rows=_scan(new)
    changed=sorted(key for key in before.keys()|after.keys() if before.get(key)!=after.get(key))
    global_fields=('adapter_hash','policy_hashes','config_hashes','transform_commit','dependency_lock_hash','runtime_version','logical_columns','month_column')
    global_change=any(getattr(old,key)!=getattr(new,key) for key in global_fields)
    references_changed=old.reference_ids!=new.reference_ids
    invalidated=set();fingerprints={};reuse=[]
    for key in order:
        asset=assets[key]
        if global_change or set(asset.months)&set(changed) or (asset.uses_references and references_changed) or set(asset.depends_on)&invalidated:invalidated.add(key)
        inputs={name:getattr(new,name) for name in global_fields}
        inputs.update(scope=new.scope,asset=asset.model_dump(),partitions={m:after.get(m) for m in asset.months},
                      references=new.reference_ids if asset.uses_references else [],parents={p:fingerprints[p] for p in asset.depends_on})
        fingerprints[key]=canonical_id('backfill_asset_inputs',inputs)
        cached=graph.cached_outputs.get(key)
        if cached and key not in invalidated and cached.fingerprint==fingerprints[key] and verify_artifact(cached.artifact.model_dump()):reuse.append(key)
    old_candidates=set(old.candidate_ids);new_candidates=set(new.candidate_ids)
    payload={'contract_version':1,'publication':'private','retained_snapshot_id':old.snapshot_id,'target_snapshot_id':new.snapshot_id,
      'scope':new.scope,'old_revision_id':old.revision_id,'new_revision_id':new.revision_id,'reference_ids':new.reference_ids,
      'affected_partitions':changed,'invalidated_assets':sorted(invalidated),'growth_windows':sorted(k for k in invalidated if assets[k].kind=='rolling'),
      'models_to_reevaluate':sorted(k for k in invalidated if assets[k].kind=='model'),
      'rebuild_assets':sorted(set(assets)-set(reuse)),'reuse_assets':sorted(reuse),'asset_fingerprints':fingerprints,
      'logical_summaries':{'old':before,'new':after},'scanned_rows':{'old':old_rows,'new':new_rows},
      'candidate_difference':{'added':sorted(new_candidates-old_candidates),'removed':sorted(old_candidates-new_candidates),'unchanged':sorted(old_candidates&new_candidates)}}
    return payload|{'plan_id':canonical_id('backfill_plan',payload)}


class LinkGraph(Graph):
    base_fingerprints: dict[Text,Hash]

    @model_validator(mode='after')
    def complete_semantic_inputs(self):
        if set(self.base_fingerprints)!={a.asset_id for a in self.assets}:
            raise ValueError('Each asset requires its qualified source/configuration input fingerprint')
        return self


def plan_link_invalidation(old_view_hash: str,new_view_hash: str,dependencies: dict[str,object])->dict[str,object]:
    """Versioned reference invalidation using the iteration-14 bounded asset DAG."""
    from pydantic import TypeAdapter
    TypeAdapter(Hash).validate_python(old_view_hash);TypeAdapter(Hash).validate_python(new_view_hash)
    graph=LinkGraph.model_validate(dependencies)
    assets={a.asset_id:a for a in graph.assets}
    if len(assets)!=len(graph.assets) or set(graph.cached_outputs)-set(assets):
        raise ValueError('Duplicate or unknown dependency asset')
    pending=set(assets);order=[]
    while pending:
        ready=sorted(k for k in pending if set(assets[k].depends_on)<=set(order))
        if not ready:raise ValueError('Dependency graph is cyclic or incomplete')
        order.extend(ready);pending.difference_update(ready)
    invalidated=set();fingerprints={};reusable=[]
    for key in order:
        asset=assets[key]
        if (old_view_hash!=new_view_hash and asset.uses_references) or set(asset.depends_on)&invalidated:
            invalidated.add(key)
        inputs={'base_fingerprint':graph.base_fingerprints[key],'asset':asset.model_dump(),'identity_view_hash':new_view_hash if asset.uses_references else None,
                'parents':{p:fingerprints[p] for p in asset.depends_on}}
        fingerprints[key]=canonical_id('linkage_asset_inputs',inputs)
        cached=graph.cached_outputs.get(key)
        if cached and key not in invalidated and cached.fingerprint==fingerprints[key] and verify_artifact(cached.artifact.model_dump()):
            reusable.append(key)
    payload={'contract_version':1,'publication':'private','old_view_hash':old_view_hash,'new_view_hash':new_view_hash,
             'invalidated_assets':sorted(invalidated),'retained_assets':sorted(set(assets)-invalidated),
             'asset_fingerprints':fingerprints,'reuse_assets':sorted(reusable),
             'rebuild_assets':sorted(set(assets)-set(reusable)),'source_facts_modified':False,
             'existing_cases_modified':False}
    return payload|{'plan_id':canonical_id('linkage_invalidation_plan',payload)}
