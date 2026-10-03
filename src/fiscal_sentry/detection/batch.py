"""Reverify a pinned count snapshot; return unpublished candidates or visible failure."""
from collections import defaultdict
from fractions import Fraction
import json
from typing import Annotated

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import Field, StrictInt

from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.contracts.manifests import validate_manifest
from fiscal_sentry.detection.contracts import BatchEvaluation, BatchProvenance, Candidate, Hash, StrictContract, Subject
from fiscal_sentry.detection.growth import evaluate_growth, month_index, month_name
from fiscal_sentry.detection.registry import validate_rule
from fiscal_sentry.features.contracts import RunContext, CapabilityRecord
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.quality.eligibility import DecisionPolicy, evaluate_capability
from fiscal_sentry.quality.validation import validate_ledger
from fiscal_sentry.storage.artifacts import ArtifactManifest, verify_artifact


class BatchContext(StrictContract):
    feature_context: RunContext
    feature_manifest_hash: Hash
    rule: dict[str,object]
    capability: CapabilityRecord
    quality_ledger: dict[str,object]
    max_units: Annotated[StrictInt,Field(ge=1,le=1000000)]=100000


def _artifact(output):
    return {k:output[k] for k in ArtifactManifest.model_fields}


def _load(manifest,context,ledger,capability):
    run=context.feature_context
    asset=validate_manifest(manifest)
    if canonical_id('feature_manifest',asset)!=context.feature_manifest_hash:
        raise ValueError('Feature manifest differs from pinned identity')
    if asset['state']!='complete' or asset['asset_name']!='hcpcs_monthly' or asset['scope']!=ledger['scope']:
        raise ValueError('A complete scoped monthly count snapshot is required')
    for field in ('snapshot_id','transform_commit','policy_hashes','config_hashes','dependency_lock_hash','runtime_version'):
        if asset[field]!=getattr(run,field):
            raise ValueError('Feature execution provenance differs from pinned context')
    if run.revision_ids!=sorted(ledger['scope']['revision_ids']) or run.policy_hashes!=sorted([ledger['policy_hash'],capability['policy_hash']]):
        raise ValueError('Pinned revision or policy differs from qualification')
    fact_ids={v['sha256'] for v in asset['inputs']}
    if len(fact_ids)!=1 or sorted(list(fact_ids)+[ledger['ledger_id'],capability['decision_id']])!=run.input_ids or sorted(v['revision_id'] for v in asset['inputs'])!=run.revision_ids:
        raise ValueError('Feature inputs differ from qualified context')
    if asset['aggregation_basis']!='sum_qualified_released_lines' or len(asset['outputs'])!=2:
        raise ValueError('Unsupported aggregation or outputs')
    outputs={o['schema_version']:o for o in asset['outputs']}
    if set(outputs)!={'hcpcs-monthly-v1','feature-lineage-v1'}:
        raise ValueError('Unsupported feature schema')
    for output in outputs.values():
        if output['root']!=run.artifact_root or not verify_artifact(_artifact(output)):
            raise ValueError('Feature artifact is inaccessible or corrupt')
    monthly=outputs['hcpcs-monthly-v1']; lineage_output=outputs['feature-lineage-v1']
    metadata=pq.read_metadata(artifact_path(monthly))
    if metadata.num_rows!=monthly['rows'] or metadata.num_rows>ledger['selected_rows']:
        raise ValueError('Feature row count differs from bounded qualified cohort')
    table=pq.read_table(artifact_path(monthly))
    expected=pa.schema([('billing_npi',pa.string()),('program',pa.string()),('hcpcs',pa.string()),
        ('month',pa.date32()),('lines',pa.int64()),('cell_count',pa.int64())])
    if not table.schema.equals(expected,check_metadata=False):
        raise ValueError('Unexpected monthly feature schema')
    lineage=json.loads(artifact_path(lineage_output).read_bytes())
    if lineage['contract_version']!=1 or lineage['snapshot_id']!=run.snapshot_id or lineage['scope']!=ledger['scope'] or lineage['source_row_sets']!=ledger['row_sets'] or lineage['primary_exclusions']!=ledger['primary_exclusions']:
        raise ValueError('Feature lineage differs from qualified population')
    basis=canonical_id('aggregation',{'expression':'sum(released_lines)','group_by':
        ['billing_npi','program','hcpcs','service_month'],'feature_contract':'hcpcs-monthly-v1'})
    if lineage['aggregation_hash']!=basis or len(lineage['features'])!=metadata.num_rows:
        raise ValueError('Feature lineage aggregation or population differs')
    by_key={}; seen=set()
    selected={v['source_row_id']:v for v in ledger['row_sets']['selected']['locators']}
    for feature in lineage['features']:
        key=feature['key']
        if key['snapshot']!=run.snapshot_id or key['cohort']!=ledger['scope']['cohort'] or key['feature_contract']!='hcpcs-monthly-v1' or key['provider_role']!='billing' or key['code_system']!='HCPCS' or feature['aggregation_hash']!=basis or feature['feature_id']!=canonical_id('feature',key):
            raise ValueError('Feature lineage identity differs from contract')
        grain=(key['npi'],key['program'],key['code'],key['month'])
        if grain in by_key:
            raise ValueError('Duplicate feature lineage grain')
        for locator in feature['locators']:
            row_id=locator['source_row_id']
            if row_id in seen or selected.get(row_id)!=locator or row_id!=canonical_id('source_row',
                {'revision_id':locator['source_revision_id'],'row_group':locator['row_group'],'row_in_group':locator['row_in_group']}):
                raise ValueError('Feature lineage duplicates or escapes selected physical rows')
            seen.add(row_id)
        by_key[grain]=feature
    groups=defaultdict(dict); feature_map={}; months=[]
    for row in table.to_pylist():
        Subject.model_validate({'role':'billing','npi':row['billing_npi'],'code_system':'HCPCS','code':row['hcpcs'],'program':row['program']})
        if row['month'] is None or row['month'].day!=1 or type(row['lines']) is not int or row['lines']<0 or type(row['cell_count']) is not int or row['cell_count']<1:
            raise ValueError('Invalid observed monthly feature')
        grain=(row['billing_npi'],row['program'],row['hcpcs'],str(row['month']))
        feature=by_key.pop(grain,None)
        subject=grain[:3]; month=str(row['month'])[:7]
        if feature is None or row['cell_count']!=len(feature['locators']) or month in groups[subject]:
            raise ValueError('Feature grain or cell count differs from lineage')
        groups[subject][month]=row['lines']; feature_map[(subject,month)]=feature; months.append(month)
    if by_key or seen!=set(selected) or lineage_output['rows']!=len(seen) or not months:
        raise ValueError('Incomplete monthly/lineage conservation')
    bounds={'start':min(months)+'-01','end':max(months)+'-01'}
    if any(o['partition_bounds']!=bounds for o in outputs.values()):
        raise ValueError('Coverage bounds differ from observed source coverage')
    return groups,feature_map,_artifact(lineage_output),min(months),max(months)


def _candidate(subject,end,evaluation,features,artifact,scope,capability,rule,snapshot):
    months=evaluation['baseline_months']+evaluation['scoring_months']
    window=[features[(subject,m)] for m in months]
    rows=sorted([v for f in window for v in f['locators']],key=lambda v:(v['source_revision_id'],v['row_group'],v['row_in_group']))
    person={'role':'billing','npi':subject[0],'program':subject[1],'code_system':'HCPCS','code':subject[2]}
    family=canonical_id('lead_family',{'family':rule['family'],'subject':person,'cohort':scope['cohort']})
    identity={'rule_hash':rule['rule_hash'],'config_hash':rule['config_hash'],'snapshot':snapshot,
        'scope':scope,'subject':person,'start_month':months[0],'end_month':end}
    trigger=evaluation['trigger'] | {'baseline_counts':evaluation['baseline_counts'],
        'scoring_counts':evaluation['scoring_counts'],'baseline_median':evaluation['baseline_median'],
        'scoring_ratios':evaluation['scoring_ratios']}
    return Candidate.model_validate({'signal_id':canonical_id('signal',identity),'lead_family_id':family,
        'rule_hash':rule['rule_hash'],'config_hash':rule['config_hash'],'implementation_commit':rule['implementation_commit'],
        'feature_snapshot_id':snapshot,'source_revision_ids':scope['revision_ids'],'subject':person,'scope':scope,
        'start_month':months[0],'end_month':end,'reason_codes':evaluation['reasons'],'trigger':trigger,
        'priority_factors':evaluation['priority_factors'],'coverage':capability['coverage'],
        'evidence_rows':{'lineage_artifact':artifact,'feature_ids':[f['feature_id'] for f in window],
            'rows':len(rows),'row_set_hash':canonical_id('evidence_row_set',{'scope':scope,'locators':rows,'extraction_policy_version':'r001-window-v1'})},
        'preliminary_months':[m for m in months if m.startswith('2024-')],
        'benign_explanations':rule['benign_explanations'],'additional_evidence_needed':rule['additional_evidence_needed']}).model_dump()


def evaluate_rule_snapshot(feature_manifest: dict[str,object],context: dict[str,object]) -> dict[str,object]:
    """No partial clean scans: any contract/IO failure discards every candidate."""
    result={'contract_version':1,'outcome':'failed','reasons':[],'counts':None,'units':[],
        'candidates':[],'lead_families':[],'evaluation_id':None,'provenance':None}
    try:
        pinned=BatchContext.model_validate(context); rule=validate_rule(pinned.rule)
        capability=pinned.capability.model_dump(); ledger=validate_ledger(pinned.quality_ledger)
        result['provenance']=BatchProvenance.model_validate({
            **{k:rule[k] for k in ('rule_id','rule_version','rule_hash','config_hash','implementation_commit','evaluation_unit')},
            'scope':ledger['scope'],'feature_snapshot_id':pinned.feature_context.snapshot_id,
            'feature_manifest_hash':pinned.feature_manifest_hash,'capability_id':capability['decision_id'],
            'ledger_id':ledger['ledger_id'],'quality_policy_hash':ledger['policy_hash'],
            'capability_policy_hash':capability['policy_hash'],
            'feature_semantic_inputs':pinned.feature_context.semantic_inputs()}).model_dump()
        policy=DecisionPolicy.model_validate_json(canonical_json(capability['policy_basis'])).model_dump()
        if capability!=evaluate_capability('count_history',{'ledger':ledger},policy):
            raise ValueError('Pinned capability differs from recomputed qualification')
        if ledger['scope']['dataset']!='hcpcs' or ledger['scope']['provider_role']!='billing':
            raise ValueError('R001 requires billing HCPCS scope')
        if capability['status']!='available':
            result.update(outcome='blocked',reasons=capability['reasons'])
            return _seal(result)
        groups,features,artifact,start,end=_load(feature_manifest,pinned,ledger,capability)
        ends=[month_name(v) for v in range(month_index(start),month_index(end)+1)]
        if len(groups)*len(ends)>pinned.max_units:
            raise ValueError('Enumeration exceeds max_units; no partial evaluation allowed')
        units=[]; candidates=[]; counts={'enumerated':0,'triggered':0,'nontriggered':0,'not_evaluable':0}
        for subject,values in sorted(groups.items()):
            for last in ends:
                evaluation=evaluate_growth(values,last,rule)
                units.append({'subject':list(subject),'evaluation':evaluation})
                counts['enumerated']+=1
                outcome=evaluation['outcome']
                if outcome=='completed_with_signals':
                    counts['triggered']+=1
                    candidates.append(_candidate(subject,last,evaluation,features,artifact,ledger['scope'],capability,rule,pinned.feature_context.snapshot_id))
                elif outcome=='completed_without_signals': counts['nontriggered']+=1
                else: counts['not_evaluable']+=1
        def priority(candidate):
            factors=candidate['priority_factors']; ratio=factors['minimum_exact_ratio']
            return (-factors['persistence'],-Fraction(ratio['numerator'],ratio['denominator']),
                -factors['total_scoring_lines'],candidate['signal_id'])
        candidates.sort(key=priority)
        families=defaultdict(list)
        for candidate in candidates: families[candidate['lead_family_id']].append(candidate['signal_id'])
        outcome='completed_with_signals' if candidates else ('completed_without_signals' if counts['nontriggered'] else 'not_evaluable')
        result.update(outcome=outcome,counts=counts,units=units,candidates=candidates,
            lead_families=[{'lead_family_id':key,'signal_ids':values} for key,values in sorted(families.items())])
        return _seal(result)
    except (ValueError,TypeError,KeyError,OSError,OverflowError) as exc:
        result.update(outcome='failed',reasons=[f'{type(exc).__name__}: {exc}'],counts=None,units=[],candidates=[],lead_families=[],evaluation_id=None)
        return _seal(result)


def _seal(result):
    if result['provenance'] is not None:
        result['evaluation_id']=canonical_id('rule_evaluation',result)
    return json.loads(canonical_json(BatchEvaluation.model_validate(result).model_dump()))
