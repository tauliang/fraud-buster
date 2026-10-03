"""Frozen inputs must independently reproduce the trigger and all physical rows."""
from copy import deepcopy
import json
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.evidence.bundles import package_evidence
from fiscal_sentry.evidence.verify import recompute, verify_bundle


def test_bundle_recomputes_trigger_and_rejects_tamper(evidence_case):
    candidate=evidence_case['candidate']
    bundle=package_evidence(candidate,evidence_case['context'])
    assert recompute(bundle)['trigger']==candidate['trigger']
    assert verify_bundle(bundle)
    assert bundle==package_evidence(candidate,evidence_case['context'])
    changed=deepcopy(bundle); changed['signal_id']='f'*64
    assert verify_bundle(changed) is False


@pytest.mark.parametrize('change',['missing','trigger','locator','source','facts','feature','rule','preview'])
def test_invalid_or_missing_input(evidence_case,change):
    candidate=deepcopy(evidence_case['candidate']); context=deepcopy(evidence_case['context'])
    if change=='missing': del context['count_input']
    elif change=='trigger': candidate['trigger']['scoring_counts'][0]=999
    elif change=='locator': candidate['evidence_rows']['row_set_hash']='f'*64
    elif change=='source': context['sources'][0]['revision_id']='f'*64
    elif change=='facts': context['count_input']['facts']['sha256']='f'*64
    elif change=='feature': context['feature_manifest']['outputs'][0]['sha256']='f'*64
    elif change=='rule': context['batch_context']['rule']['config']['minimum_lines']=999
    else: context['preview_limit']=1001
    with pytest.raises((ValueError,IntegrityFailure)):
        package_evidence(candidate,context)


def test_scope_and_provenance(evidence_case):
    bundle=package_evidence(evidence_case['candidate'],evidence_case['context'])
    assert bundle['scope']==evidence_case['candidate']['scope']
    assert bundle['feature_snapshot_id']==evidence_case['candidate']['feature_snapshot_id']
    assert bundle['signal_id']==evidence_case['candidate']['signal_id']
    paths={f['path'] for f in bundle['files']}
    assert {'inputs/source-manifests.json','inputs/contracts-and-policies.json','lineage/contributing-rows.parquet',
        'exhibits/time-series.json','exhibits/source-preview.parquet','calculations/trigger.json',
        'quality/population-ledger.json','reproduction/run-context.json'}<=paths
    assert len(bundle['retention_dependencies'])>=4
    changed=deepcopy(evidence_case['candidate']); changed['scope']['provider_role']='servicing'
    with pytest.raises((ValueError,IntegrityFailure)): package_evidence(changed,evidence_case['context'])


def test_preview_is_bounded_without_truncating_lineage(large_evidence_case):
    bundle=package_evidence(large_evidence_case['candidate'],large_evidence_case['context'])
    files={f['path']:f for f in bundle['files']}
    preview=files['exhibits/source-preview.parquet']; lineage=files['lineage/contributing-rows.parquet']
    assert preview['rows']==1000 and preview['truncated'] is True
    assert lineage['rows']==1080 and lineage['truncated'] is False
    assert pq.read_metadata(artifact_path(preview['artifact'])).num_rows==1000
    assert pq.read_metadata(artifact_path(lineage['artifact'])).num_rows==1080
    assert recompute(bundle)['trigger']==large_evidence_case['candidate']['trigger']


def test_missing_frozen_file_is_unavailable(evidence_case,tmp_path):
    context=deepcopy(evidence_case['context']); root=tmp_path/'artifacts'; root.mkdir()
    context['artifact_root']=str(root)
    bundle=package_evidence(evidence_case['candidate'],context)
    preview=next(f for f in bundle['files'] if f['path']=='exhibits/source-preview.parquet')
    artifact_path(preview['artifact']).unlink()
    assert verify_bundle(bundle) is False
    with pytest.raises(IntegrityFailure): recompute(bundle)


def test_manifest_file_is_separately_verified(evidence_case):
    bundle=package_evidence(evidence_case['candidate'],evidence_case['context'])
    payload=json.loads(artifact_path(bundle['manifest_artifact']).read_bytes())
    assert 'bundle_id' not in payload and 'manifest_artifact' not in payload
    changed=deepcopy(bundle); changed['manifest_artifact']['bytes']+=1
    assert verify_bundle(changed) is False


def reseal(bundle,tmp_path):
    import hashlib
    from fiscal_sentry.contracts.identity import canonical_id,canonical_json
    from fiscal_sentry.storage.artifacts import commit_artifact
    payload={k:v for k,v in bundle.items() if k not in ('bundle_id','manifest_artifact')}
    path=tmp_path/'resealed.json'; path.write_bytes(canonical_json(payload))
    bundle['bundle_id']=canonical_id('evidence_bundle',payload)
    bundle['manifest_artifact']=commit_artifact(path,Path(bundle['manifest_artifact']['root']),hashlib.sha256(path.read_bytes()).hexdigest())
    return bundle


@pytest.mark.parametrize('change',['duplicate_path','scope','lineage_truncated','preview_count','dependency'])
def test_resealed_invalid_completion_metadata_is_rejected(evidence_case,tmp_path,change):
    bundle=deepcopy(package_evidence(evidence_case['candidate'],evidence_case['context']))
    files={f['path']:f for f in bundle['files']}
    if change=='duplicate_path': bundle['files'].append(bundle['files'][0])
    elif change=='scope': bundle['scope']['cohort']='wrong'
    elif change=='lineage_truncated': files['lineage/contributing-rows.parquet']['truncated']=True
    elif change=='preview_count': files['exhibits/source-preview.parquet']['rows']+=1
    else: bundle['retention_dependencies'][0]['sha256']='f'*64
    assert verify_bundle(reseal(bundle,tmp_path)) is False


def test_resealed_calculation_fails_independent_reproduction(evidence_case,tmp_path):
    import hashlib
    from fiscal_sentry.contracts.identity import canonical_json
    from fiscal_sentry.storage.artifacts import commit_artifact
    bundle=deepcopy(package_evidence(evidence_case['candidate'],evidence_case['context']))
    trigger=next(f for f in bundle['files'] if f['path']=='calculations/trigger.json')
    changed=deepcopy(evidence_case['candidate']['trigger']); changed['scoring_counts'][0]=999
    path=tmp_path/'trigger.json'; path.write_bytes(canonical_json(changed))
    trigger['artifact']=commit_artifact(path,Path(trigger['artifact']['root']),hashlib.sha256(path.read_bytes()).hexdigest())
    bundle=reseal(bundle,tmp_path)
    with pytest.raises(IntegrityFailure): recompute(bundle)


def test_original_mapping_must_reproduce_normalized_counts(evidence_case):
    context=deepcopy(evidence_case['context'])
    columns=context['sources'][0]['adapter']['required_columns']
    columns['TOTAL_PATIENTS']['logical']='released_lines'
    columns['TOTAL_CLAIM_LINES']['logical']='beneficiaries'
    with pytest.raises(IntegrityFailure): package_evidence(evidence_case['candidate'],context)


def test_reproduction_survives_private_build_cleanup(evidence_case,tmp_path):
    context=deepcopy(evidence_case['context'])
    root=tmp_path/'private'; root.mkdir(); context['build_root']=str(root)
    context['batch_context']['feature_context']['build_root']=str(root)
    bundle=package_evidence(evidence_case['candidate'],context)
    root.rmdir()
    assert recompute(bundle)['rows']==9


def test_feature_contributors_must_match_original_months(evidence_case,tmp_path):
    import hashlib
    from fiscal_sentry.contracts.identity import canonical_id,canonical_json
    from fiscal_sentry.detection.batch import evaluate_rule_snapshot
    from fiscal_sentry.storage.artifacts import commit_artifact
    context=deepcopy(evidence_case['context'])
    output=context['feature_manifest']['outputs'][1]
    lineage=json.loads(artifact_path(output).read_bytes())
    january=next(f for f in lineage['features'] if f['key']['month']=='2018-01-01')
    july=next(f for f in lineage['features'] if f['key']['month']=='2018-07-01')
    january['locators'],july['locators']=july['locators'],january['locators']
    path=tmp_path/'swapped.json'; path.write_bytes(canonical_json(lineage))
    output.update(commit_artifact(path,Path(output['root']),hashlib.sha256(path.read_bytes()).hexdigest()))
    context['batch_context']['feature_manifest_hash']=canonical_id('feature_manifest',context['feature_manifest'])
    evaluation=evaluate_rule_snapshot(context['feature_manifest'],context['batch_context'])
    candidate=next(c for c in evaluation['candidates'] if c['end_month']=='2018-09')
    assert candidate['trigger']==evidence_case['candidate']['trigger']
    with pytest.raises(IntegrityFailure): package_evidence(candidate,context)
