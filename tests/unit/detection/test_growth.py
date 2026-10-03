"""Exact arithmetic and complete synthetic snapshot acceptance."""
from copy import deepcopy
from datetime import date
import hashlib
import runpy
from urllib.parse import urlparse
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fiscal_sentry.detection.registry import resolve_rule
from fiscal_sentry.detection.growth import evaluate_growth
from fiscal_sentry.detection.batch import evaluate_rule_snapshot
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.features.monthly import build_count_features
from fiscal_sentry.quality.ledger import build_ledger
from fiscal_sentry.quality.eligibility import evaluate_capability
from fiscal_sentry.storage.artifacts import commit_artifact

RULE=resolve_rule('R001',{'implementation_commit':'c'*40})


def window(values):
    return {f'2018-{i:02}':v for i,v in enumerate(values,1)}


def test_strict_boundary_missing_month_and_half_median():
    values=[20,22,24,26,28,30,100,120,150]
    assert evaluate_growth(window(values),'2018-09',RULE)['outcome']=='completed_without_signals'
    values[6]=101
    result=evaluate_growth(window(values),'2018-09',RULE)
    assert result['outcome']=='completed_with_signals'
    assert result['baseline_median']['numerator']==25
    assert result['scoring_ratios'][0]['numerator']==101
    missing=window(values); del missing['2018-02']
    assert evaluate_growth(missing,'2018-09',RULE)['outcome']=='not_evaluable'
    half=resolve_rule('R001',{'implementation_commit':'c'*40,'minimum_lines':0})
    assert evaluate_growth(window([0,0,0,1,2,3,2,3,4]),'2018-09',half)['outcome']=='completed_without_signals'
    assert evaluate_growth(window([0,0,0,1,2,3,3,3,4]),'2018-09',half)['baseline_median']['denominator']==2


def test_zero_and_missing_scoring_are_not_evaluable():
    assert evaluate_growth(window([0]*6+[101]*3),'2018-09',RULE)['outcome']=='not_evaluable'
    assert evaluate_growth(window([25]*6+[None,101,101]),'2018-09',RULE)['outcome']=='not_evaluable'


def test_exact_large_integer_and_display_never_controls_trigger():
    n=2**53+1
    rule=resolve_rule('R001',{'implementation_commit':'c'*40,'display_decimal_places':0})
    result=evaluate_growth(window([n]*6+[4*n+1]*3),'2018-09',rule)
    assert result['outcome']=='completed_with_signals'
    assert result['scoring_ratios'][0]['display']=='4'
    assert result['scoring_ratios'][0]['numerator']==4*n+1


@pytest.mark.parametrize('months,end',[(window([True]*9),'2018-09'),(window([-1]*9),'2018-09'),
    (window([1.0]*9),'2018-09'),({'2018-13':1},'2018-09'),({},'0000-01'),({},'0001-01')])
def test_invalid_counts_and_calendar(months,end):
    with pytest.raises(ValueError): evaluate_growth(months,end,RULE)


@pytest.fixture(scope='module')
def snapshot(tmp_path_factory):
    root=tmp_path_factory.mktemp('r001')
    helpers=runpy.run_path('tests/integration/conftest.py')
    data=helpers['sparse_month_input'].__wrapped__(root)
    template=pq.read_table(Path(urlparse(data['facts']['uri']).path)).to_pylist()[0]
    rows=[]
    for i,count in enumerate([20,22,24,26,28,30,101,120,150,180]):
        rows.append(template | {'service_month':date(2018,i+1,1),'released_lines':count,
            'row_in_group':i,'physical_ordinal':i,
            'source_row_id':canonical_id('source_row',{'revision_id':'a'*64,'row_group':0,'row_in_group':i})})
    path=root/'nine.parquet'; pq.write_table(pa.Table.from_pylist(rows),path)
    data['facts']=commit_artifact(path,root/'artifacts',hashlib.sha256(path.read_bytes()).hexdigest())
    data['ledger']=build_ledger(rows,'count_history',data['quality_policy'])
    data['capability']=evaluate_capability('count_history',{'ledger':data['ledger']},
        {'version':'decision-v1','expected_scope':data['ledger']['scope']})
    context=helpers['context_for'](data,root)
    manifest=build_count_features(data,context)
    return manifest,{'feature_context':context,'feature_manifest_hash':canonical_id('feature_manifest',manifest),
        'rule':RULE,'capability':data['capability'],'quality_ledger':data['ledger']}


def test_repeated_execution(snapshot):
    manifest,context=snapshot
    first=evaluate_rule_snapshot(manifest,context)
    assert first==evaluate_rule_snapshot(manifest,context)
    assert first['outcome']=='completed_with_signals'
    assert first['counts']=={'enumerated':10,'triggered':2,'nontriggered':0,'not_evaluable':8}
    assert first['candidates'][0]['end_month']=='2018-10'
    assert len(first['lead_families'])==1
    assert len(first['lead_families'][0]['signal_ids'])==2
    assert all(c['evidence_rows']['rows']==9 and c['publication_state']=='unpublished' for c in first['candidates'])
    assert all(c['subject']['role']=='billing' for c in first['candidates'])


def test_changed_input_version(snapshot):
    manifest,context=snapshot
    changed=deepcopy(context)
    changed['rule']=resolve_rule('R001',{'implementation_commit':'d'*40})
    first=evaluate_rule_snapshot(manifest,context); second=evaluate_rule_snapshot(manifest,changed)
    assert first['evaluation_id']!=second['evaluation_id']
    assert first['candidates'][0]['signal_id']!=second['candidates'][0]['signal_id']
    assert first['candidates'][0]['lead_family_id']==second['candidates'][0]['lead_family_id']


def test_partial_failure_is_visible(snapshot):
    manifest,context=snapshot
    changed=deepcopy(manifest); changed['outputs'][0]['sha256']='f'*64
    pinned=deepcopy(context); pinned['feature_manifest_hash']=canonical_id('feature_manifest',changed)
    result=evaluate_rule_snapshot(changed,pinned)
    assert result['outcome']=='failed'
    assert result['counts'] is None and result['candidates']==[]
    assert result['reasons']


def test_manifest_context_and_resource_limits_fail_closed(snapshot):
    manifest,context=snapshot
    for key,value in [('feature_manifest_hash','f'*64),('max_units',9),('unexpected',True)]:
        changed=deepcopy(context); changed[key]=value
        result=evaluate_rule_snapshot(manifest,changed)
        assert result['outcome']=='failed' and result['counts'] is None


def test_no_signals_and_missing_threshold_history(snapshot):
    manifest,context=snapshot
    changed=deepcopy(context); changed['rule']=resolve_rule('R001',{'implementation_commit':'c'*40,'minimum_lines':1000})
    result=evaluate_rule_snapshot(manifest,changed)
    assert result['outcome']=='completed_without_signals' and result['counts']['nontriggered']==2


def repin(manifest,context):
    changed=deepcopy(context); changed['feature_manifest_hash']=canonical_id('feature_manifest',manifest)
    return changed


@pytest.mark.parametrize('mutation',[
    lambda m:m.update(state='failed'),lambda m:m.update(snapshot_id='f'*64),
    lambda m:m.update(aggregation_basis='sum_money'),lambda m:m['inputs'][0].update(sha256='f'*64),
    lambda m:m['outputs'][0].update(schema_version='wrong'),lambda m:m['outputs'][0].update(rows=999),
    lambda m:m['outputs'][0].update(partition_bounds={'start':'2018-02-01','end':'2018-10-01'}),
])
def test_manifest_semantic_integrity(snapshot,mutation):
    manifest,context=snapshot; changed=deepcopy(manifest); mutation(changed)
    result=evaluate_rule_snapshot(changed,repin(changed,context))
    assert result['outcome']=='failed' and result['counts'] is None and not result['candidates']


@pytest.mark.parametrize('mutation',[
    lambda p:p.update(snapshot_id='f'*64),lambda p:p.update(aggregation_hash='f'*64),
    lambda p:p['features'][0].update(feature_id='f'*64),
    lambda p:p['features'].append(p['features'][0]),
    lambda p:p['features'][1].update(locators=p['features'][0]['locators']),
    lambda p:p['features'][0]['key'].update(npi='1999999984'),
])
def test_lineage_corruption_never_returns_partial_scan(snapshot,tmp_path,mutation):
    import json
    from fiscal_sentry.contracts.identity import canonical_json
    manifest,context=snapshot; changed=deepcopy(manifest); output=changed['outputs'][1]
    payload=json.loads(Path(urlparse(output['uri']).path).read_bytes()); mutation(payload)
    path=tmp_path/'changed.json'; path.write_bytes(canonical_json(payload))
    output.update(commit_artifact(path,Path(output['root']),hashlib.sha256(path.read_bytes()).hexdigest()))
    result=evaluate_rule_snapshot(changed,repin(changed,context))
    assert result['outcome']=='failed' and result['counts'] is None and not result['units']


def test_blocked_count_capability_has_no_invented_denominator(snapshot):
    from fiscal_sentry.contracts.identity import canonical_json
    from fiscal_sentry.quality.eligibility import DecisionPolicy
    manifest,context=snapshot; changed=deepcopy(context)
    policy=DecisionPolicy.model_validate_json(canonical_json(context['capability']['policy_basis'])).model_dump()
    policy['expected_scope']['cohort']='different-cohort'
    changed['capability']=evaluate_capability('count_history',{'ledger':changed['quality_ledger']},policy)
    assert changed['capability']['status']=='blocked'
    result=evaluate_rule_snapshot(manifest,changed)
    assert result['outcome']=='blocked' and result['counts'] is None and not result['units']


def test_seasonality_is_information_without_hidden_veto():
    months={f'2019-{i:02}':25 for i in range(4,10)}
    months.update({f'2019-{i:02}':101 for i in range(10,13)})
    months.update({f'2018-{i:02}':1000 for i in range(10,13)})
    result=evaluate_growth(months,'2019-12',RULE)
    assert result['outcome']=='completed_with_signals'
    assert result['trigger']['seasonality']['prior_year_counts']==[1000]*3
    assert result['trigger']['seasonality']['affects_trigger'] is False


def test_clean_and_blocked_records_retain_scoped_versioned_provenance(snapshot):
    from fiscal_sentry.contracts.identity import canonical_json
    from fiscal_sentry.quality.eligibility import DecisionPolicy
    manifest,context=snapshot; clean=deepcopy(context)
    clean['rule']=resolve_rule('R001',{'implementation_commit':'c'*40,'minimum_lines':1000})
    result=evaluate_rule_snapshot(manifest,clean)
    assert result['outcome']=='completed_without_signals'
    provenance=result['provenance']
    assert provenance['scope']==context['quality_ledger']['scope']
    assert provenance['feature_snapshot_id']==manifest['snapshot_id']
    assert provenance['feature_manifest_hash']==context['feature_manifest_hash']
    assert provenance['capability_id']==context['capability']['decision_id']
    assert provenance['ledger_id']==context['quality_ledger']['ledger_id']
    assert provenance['evaluation_unit']=='subject/code/end-month'
    assert provenance['rule_hash']==clean['rule']['rule_hash']
    blocked=deepcopy(context)
    policy=DecisionPolicy.model_validate_json(canonical_json(context['capability']['policy_basis'])).model_dump()
    policy['expected_scope']['cohort']='different-cohort'
    blocked['capability']=evaluate_capability('count_history',{'ledger':blocked['quality_ledger']},policy)
    first=evaluate_rule_snapshot(manifest,blocked)
    assert first['outcome']=='blocked' and first['counts'] is None
    assert first['evaluation_id'] and first==evaluate_rule_snapshot(manifest,blocked)
    assert first['provenance']['scope']==context['quality_ledger']['scope']
    blocked['rule']=resolve_rule('R001',{'implementation_commit':'d'*40,'minimum_lines':101})
    second=evaluate_rule_snapshot(manifest,blocked)
    assert second['evaluation_id']!=first['evaluation_id']
    assert second['provenance']['config_hash']!=first['provenance']['config_hash']
