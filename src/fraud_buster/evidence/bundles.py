"""Freeze verified original cells, exact calculations and complete row references."""
from collections import defaultdict
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import tempfile

import pyarrow as pa
import pyarrow.parquet as pq

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.curation.normalize import normalize_cell
from fraud_buster.curation.reader import read_located_batches
from fraud_buster.curation.writer import normalized_schema
from fraud_buster.detection.batch import evaluate_rule_snapshot
from fraud_buster.detection.contracts import Candidate
from fraud_buster.detection.growth import evaluate_growth
from fraud_buster.evidence.contracts import BundlePayload, EvidenceContext
from fraud_buster.features.monthly import artifact_path, validate_count_inputs
from fraud_buster.storage.artifacts import commit_artifact, verify_artifact


def same_value(left,right):
    """Raw nonfinite values are retained evidence, never calculation inputs."""
    if isinstance(left,float) and isinstance(right,float) and math.isnan(left) and math.isnan(right):
        return True
    return left==right


def reproduce(candidate,context):
    """Verify every typed source cell against its authoritative physical row."""
    person=Candidate.model_validate(candidate).model_dump()
    context=deepcopy(context)
    if isinstance(context,dict) and isinstance(context.get('batch_context'),dict):
        runtime=context['batch_context'].get('feature_context')
        if isinstance(runtime,dict) and 'artifact_root' in runtime:
            runtime['build_root']=runtime['artifact_root']
    model=EvidenceContext.model_validate(context)
    data=model.model_dump()
    # Read-only reproduction does not depend on an obsolete private build folder.
    feature_context=data['batch_context']['feature_context'].copy()
    feature_context['build_root']=feature_context['artifact_root']
    inputs,run,typed=validate_count_inputs(data['count_input'],feature_context)
    if inputs['ledger']!=data['batch_context']['quality_ledger'] or inputs['capability']!=data['batch_context']['capability']:
        raise IntegrityFailure('Evidence qualification differs from the evaluated population')
    batch=data['batch_context'].copy(); batch['feature_context']=feature_context
    result=evaluate_rule_snapshot(data['feature_manifest'],batch)
    if result['outcome']!='completed_with_signals' or person not in result['candidates']:
        raise IntegrityFailure('Candidate cannot be reproduced from the pinned count snapshot')
    originals=verify_original_inputs(data,run,typed)
    verify_feature_reconciliation(data,typed)
    indexed={r['source_row_id']:r for r in typed}
    lineage=json.loads(artifact_path(person['evidence_rows']['lineage_artifact']).read_bytes())
    selected=set(person['evidence_rows']['feature_ids'])
    locators=sorted([loc for feature in lineage['features'] if feature['feature_id'] in selected
        for loc in feature['locators']],key=lambda v:(v['source_revision_id'],v['row_group'],v['row_in_group']))
    if len(locators)!=person['evidence_rows']['rows'] or canonical_id('evidence_row_set',{'scope':person['scope'],
        'locators':locators,'extraction_policy_version':'r001-window-v1'})!=person['evidence_rows']['row_set_hash']:
        raise IntegrityFailure('Candidate physical row set differs from full source lineage')
    window=[indexed[loc['source_row_id']] for loc in locators]
    original_window=[originals[loc['source_row_id']] for loc in locators]
    subject=person['subject']
    observed_months={}
    qualified={loc['source_row_id'] for loc in inputs['ledger']['row_sets']['selected']['locators']}
    for row in typed:
        if row['source_row_id'] in qualified and row['billing_npi']==subject['npi'] and row['program']==subject['program'] and row['hcpcs']==subject['code']:
            month=str(row['service_month'])[:7]
            observed_months[month]=observed_months.get(month,0)+row['released_lines']
    calculation=evaluate_growth(observed_months,person['end_month'],data['batch_context']['rule'])
    trigger=calculation['trigger'] | {k:calculation[k] for k in ('baseline_counts','scoring_counts','baseline_median','scoring_ratios')}
    if calculation['outcome']!='completed_with_signals' or trigger!=person['trigger'] or calculation['priority_factors']!=person['priority_factors']:
        raise IntegrityFailure('Original cells do not reproduce the candidate trigger')
    return person,data,window,original_window,calculation


def policies(data):
    return {'rule':data['batch_context']['rule'],'quality_policy':data['count_input']['quality_policy'],
        'capability':data['count_input']['capability']}


def package_evidence(candidate: dict[str,object],context: dict[str,object]) -> dict[str,object]:
    person,data,window,originals,calculation=reproduce(candidate,context)
    root=Path(data['artifact_root']); build=Path(data['build_root'])
    if not root.is_absolute() or not root.is_dir() or root.is_symlink() or not build.is_absolute() or not build.is_dir() or build.is_symlink():
        raise ValueError('Evidence roots must be existing absolute nonsymlink directories')
    dependencies=[s['artifact'] for s in data['sources']]+[data['count_input']['facts']]
    dependencies.extend(s['projection_origin'] for s in data['sources'] if s.get('projection_origin'))
    dependencies.extend({k:o[k] for k in ('contract_version','root','uri','sha256','bytes','state')} for o in data['feature_manifest']['outputs'])
    dependencies=sorted({(a['sha256'],a['uri']):a for a in dependencies}.values(),key=lambda a:(a['sha256'],a['uri']))
    with tempfile.TemporaryDirectory(prefix='.evidence-',dir=build) as folder:
        files=[]
        def publish(path,payload=None,table=None,rows=None,truncated=False):
            staged=Path(folder)/path; staged.parent.mkdir(parents=True,exist_ok=True)
            if table is None: staged.write_bytes(canonical_json(payload))
            else: pq.write_table(table,staged,compression='zstd')
            artifact=commit_artifact(staged,root,hashlib.sha256(staged.read_bytes()).hexdigest())
            files.append({'path':path,'artifact':artifact,'schema_version':'evidence-v1',
                'rows':rows,'truncated':truncated})
        publish('inputs/source-manifests.json',data['sources'])
        publish('inputs/contracts-and-policies.json',policies(data))
        facts=pq.read_table(artifact_path(data['count_input']['facts']))
        indices={r['source_row_id']:i for i,r in enumerate(facts.to_pylist())}
        publish('lineage/contributing-rows.parquet',table=facts.take(pa.array([indices[r['source_row_id']] for r in window],type=pa.int64())),rows=len(window))
        publish('exhibits/time-series.json',calculation)
        limit=data['preview_limit']
        publish('exhibits/source-preview.parquet',table=pa.Table.from_pylist(originals[:limit],schema=pa.Table.from_pylist(originals).schema),
            rows=min(limit,len(originals)),truncated=len(originals)>limit)
        publish('calculations/trigger.json',person['trigger'])
        publish('quality/population-ledger.json',data['count_input']['ledger'])
        publish('reproduction/run-context.json',data)
        payload=BundlePayload.model_validate({'signal_id':person['signal_id'],'feature_snapshot_id':person['feature_snapshot_id'],
            'scope':person['scope'],'candidate':person,'preview_limit':limit,'files':sorted(files,key=lambda f:f['path']),
            'retention_dependencies':dependencies}).model_dump()
        encoded=canonical_json(payload); staged=Path(folder)/'manifest.json'; staged.write_bytes(encoded)
        artifact=commit_artifact(staged,root,hashlib.sha256(encoded).hexdigest())
    return json.loads(canonical_json(payload | {'bundle_id':canonical_id('evidence_bundle',payload),'manifest_artifact':artifact}))


def verify_original_inputs(data,run,typed):
    """Shared source-cell verification also covers assessments without signals."""
    sources=data['sources']
    if sorted(s['revision_id'] for s in sources)!=run.revision_ids:
        raise IntegrityFailure('Original sources do not cover the exact revision scope')
    indexed={r['source_row_id']:r for r in typed}
    if len(indexed)!=len(typed):
        raise IntegrityFailure('Typed source locators are not unique')
    originals={}; observed=set()
    for source in sources:
        adapter=source['adapter']; artifact=source['artifact']; revision=source['revision_id']
        if adapter['key']!='hcpcs' or adapter['program']!='Medicaid' or revision!=canonical_id('dataset_revision',
            {'dataset_id':adapter['dataset_id'],'artifact_hash':artifact['sha256']}) or not verify_artifact(artifact):
            raise IntegrityFailure('Original source identity or bytes cannot be verified')
        if source.get('projection_origin'):
            verify_projection_origin(source,run)
        mappings=adapter['required_columns']
        if len({c['logical'] for c in mappings.values()})!=len(mappings):
            raise IntegrityFailure('Original source mappings are ambiguous')
        parquet=pq.ParquetFile(artifact_path(artifact))
        try:
            schema=parquet.schema_arrow
            expected={k:v['type'] for k,v in mappings.items()} | adapter['allowed_additive_columns']
            if {f.name:str(f.type) for f in schema}!=expected:
                raise IntegrityFailure('Original source schema differs from its pinned mapping')
            if parquet.metadata.num_rows>len(typed):
                raise IntegrityFailure('Original source exceeds the bounded typed population')
        finally:
            parquet.close()
        for located in read_located_batches(artifact_path(artifact),revision):
            for original in located.to_pylist():
                row_id=original['source_row_id']
                cell=indexed.get(row_id)
                if cell is None or row_id in observed:
                    raise IntegrityFailure('Original physical rows differ from the typed population')
                logical={column['logical']:original[name] for name,column in mappings.items()}
                normalized=normalize_cell('hcpcs',logical,source['normalization_policy'])
                normalized['program']=adapter['program']
                for key,value in original.items():
                    if key not in cell or not same_value(cell[key],value):
                        raise IntegrityFailure('Typed original fields or physical coordinates differ from source')
                for key in normalized_schema('hcpcs').names:
                    if key not in cell or not same_value(cell[key],normalized[key]):
                        raise IntegrityFailure('Typed normalization differs from original source calculation')
                observed.add(row_id); originals[row_id]=original
    if observed!=set(indexed):
        raise IntegrityFailure('Original source population is incomplete')
    return originals


def verify_feature_reconciliation(data,typed):
    """All monthly grains and contributor assignments must match qualified source cells."""
    selected={loc['source_row_id'] for loc in data['count_input']['ledger']['row_sets']['selected']['locators']}
    expected=defaultdict(lambda: {'lines':0,'locators':[]})
    for row in typed:
        if row['source_row_id'] not in selected:
            continue
        grain=(row['billing_npi'],row['program'],row['hcpcs'],str(row['service_month']))
        group=expected[grain]
        group['lines']+=row['released_lines']
        group['locators'].append({k:row[k] for k in ('source_row_id','source_revision_id','row_group','row_in_group','physical_ordinal')})
    for group in expected.values():
        group['locators'].sort(key=lambda loc:(loc['source_revision_id'],loc['row_group'],loc['row_in_group']))
    outputs={o['schema_version']:o for o in data['feature_manifest']['outputs']}
    monthly=pq.read_table(artifact_path(outputs['hcpcs-monthly-v1'])).to_pylist()
    observed=set()
    for feature in monthly:
        grain=(feature['billing_npi'],feature['program'],feature['hcpcs'],str(feature['month']))
        group=expected.get(grain)
        if grain in observed or group is None or feature['lines']!=group['lines'] or feature['cell_count']!=len(group['locators']):
            raise IntegrityFailure('Monthly counts differ from the complete qualified original population')
        observed.add(grain)
    if observed!=set(expected):
        raise IntegrityFailure('Monthly feature grain coverage differs from qualified source cells')
    lineage=json.loads(artifact_path(outputs['feature-lineage-v1']).read_bytes())
    assigned=set()
    for feature in lineage['features']:
        key=feature['key']; grain=(key['npi'],key['program'],key['code'],key['month'])
        if grain in assigned or grain not in expected or feature['locators']!=expected[grain]['locators']:
            raise IntegrityFailure('Monthly contributor assignments differ from original subject/code/month cells')
        assigned.add(grain)
    if assigned!=set(expected):
        raise IntegrityFailure('Monthly lineage omits qualified feature grains')


def verify_projection_origin(source,run):
    """Verify the frozen extraction attestation and every publisher locator.

    Parent bytes were verified by extraction; reproduction needs the retained
    projection and attestation, rather than requiring a multi-GB parent copy.
    """
    origin=source['projection_origin']
    if not verify_artifact(origin) or origin['sha256'] not in run.config_hashes:
        raise IntegrityFailure('Projection origin is unavailable or unpinned')
    report=json.loads(artifact_path(origin).read_bytes())
    rows=report['origin_rows']
    if report['projection_sha256']!=source['artifact']['sha256'] or len(rows)!=pq.read_metadata(artifact_path(source['artifact'])).num_rows:
        raise IntegrityFailure('Projection origin population differs from source')
    parent=next(item for item in report['sources'] if item['key']==source['adapter']['key'])
    revision=canonical_id('dataset_revision',{'dataset_id':source['adapter']['dataset_id'],'artifact_hash':parent['sha256']})
    observed=set()
    for ordinal,locator in enumerate(rows):
        if locator['projection_physical_ordinal']!=ordinal or any(type(locator[key]) is not int or locator[key]<0 for key in ('row_group','row_in_group','physical_ordinal')):
            raise IntegrityFailure('Projection origin coordinates are invalid')
        if locator['physical_ordinal']>=parent['rows'] or locator['physical_ordinal'] in observed or locator['publisher_source_row_id']!=canonical_id('source_row',{'revision_id':revision,'row_group':locator['row_group'],'row_in_group':locator['row_in_group']}):
            raise IntegrityFailure('Publisher source identity differs from projection origin')
        observed.add(locator['physical_ordinal'])
