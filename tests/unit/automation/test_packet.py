"""Pinned observations, time boundaries, scoped exhibits and retry behavior."""
from copy import deepcopy
from collections import Counter
from pathlib import Path
from threading import Barrier
import json

import pytest

from fraud_buster.automation import packet
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.deep_dive.registry import Reference
from fraud_buster.deep_dive.source import SCOPE, CONTRACT, RELEASE, WINDOW, COUNTS
from tests.integration.deep_fixtures.paired import paired_reference, PAIR

CASE_ID = 'df29ebc2-7958-4a5b-87cf-429d2bddd441'
SUBJECT = dict(npi='1234567890', program='Medicaid', role='billing', code='97530')


def case():
    trigger = dict(baseline_counts=COUNTS[:6], scoring_counts=COUNTS[6:],
                   baseline_median=dict(display='78.5'), ratio_multiplier='4', minimum_lines=100)
    signal = dict(subject=SUBJECT.copy(), **WINDOW, trigger=trigger, rule_hash='c' * 64,
                  evidence_rows={'rows': 14, 'row_set_hash': 'd' * 64})
    return dict(case_id=CASE_ID, version=1, assignee='sam', signals=[
        dict(scope=SCOPE, signal_id='2' * 64, snapshot_id='3' * 64, bundle_id='a' * 64,
             signal=signal, bundle={})])


def context():
    actor = dict(sub='sam', roles=['analyst'], data_scopes=[SCOPE])
    return dict(case_id=CASE_ID, actor=actor, as_of='2026-04-01', release=RELEASE)


def source(data, **kw):
    return dict(scope=SCOPE, edition='v1', available_at='2025-01-01', data=data) | kw


def fact(report, kind):
    return next(row for row in report['facts'] if row['kind'] == kind)


def paired(scenario='mapping'):
    return context() | dict(codes=PAIR, classification='synthetic', paired_records=[
        Reference.model_validate(paired_reference(CASE_ID, scenario))])


def test_packet_is_reproducible_and_opens_every_fact_with_fresh_scope_check():
    record = case()
    ctx = context()
    report = packet.build(record, ctx)
    assert packet.verify(report) and report == packet.build(record, ctx)
    assert report['metrics']['target_pct'] == 90 and report['metrics']['unavailable'] > 0
    assert '1234567890' not in json.dumps(report)
    assert fact(report, 'observations')['data']['codes']['97530']['counts'] == COUNTS
    assert fact(report, 'trigger')['data']['baseline_median'] == '78.5'
    for row in report['facts']:
        assert packet.exhibit(report, row['id'], record, ctx['actor']) == row
    with pytest.raises(Forbidden):
        packet.exhibit(report, row['id'], record, ctx['actor'] | dict(data_scopes=[]))
    with pytest.raises(IntegrityFailure):
        packet.exhibit(report, 'unavailable', record, ctx['actor'])
    report['facts'][0]['data'] = {}
    assert not packet.verify(report) and not packet.verify(None)
    with pytest.raises(IntegrityFailure):
        packet.exhibit(report, row['id'], record, ctx['actor'])


def test_sparse_observations_unverified_subject_and_prior_signals_are_explicit():
    record = case()
    record['signals'][0]['signal']['trigger']['baseline_counts'][1] = None
    extra = deepcopy(record['signals'][0])
    extra['signal']['subject']['npi'] = None
    record['signals'].append(extra)
    rows = [dict(npi=SUBJECT['npi'], code='97110', month='2022-12', count=48, units=14),
            dict(npi=SUBJECT['npi'], code='97110', month='2023-01', count=None),
            dict(npi=SUBJECT['npi'], code='97110', month='2023-02', count=99,
                 available_at='2028-06-30')]
    result = packet.build(record, context() | dict(observations=rows))
    codes = fact(result, 'observations')['data']['codes']
    assert codes['97530']['missing_months'] == ['2022-07']
    assert codes['97110']['counts'][-3:] == [48, None, None]
    assert codes['97110']['units'][-3] == 14
    assert fact(result, 'history')['data']['prior_signals'] == 0
    assert any(gap['kind'] == 'identity' for gap in result['gaps'])


def test_parallel_budget_retry_only_failed_work_and_filter_private_rows():
    calls, both = Counter(), Barrier(2, timeout=3)

    def fetch(kind):
        calls.update([kind])
        if calls[kind] == 1:
            both.wait()
            if kind == 'network':
                raise RuntimeError('private-graph-id')
        return dict(observed_links=4, enrolled=True, graph_id='private-graph-id')

    ctx = context() | dict(sources={
        kind: source(None, fetch=lambda k=kind: fetch(k)) for kind in ['network', 'enrollment']})
    initial = packet.build(case(), ctx)
    assert initial['metrics']['failed'] == 1
    resumed = packet.build(case(), ctx | dict(previous=initial))
    assert calls == {'enrollment': 1, 'network': 2}
    assert fact(resumed, 'network')['data'] == dict(observed_links=4)
    assert 'private-graph-id' not in json.dumps([initial, resumed])
    ctx['sources']['network']['edition'] = 'v2'
    packet.build(case(), ctx | dict(previous=resumed))
    assert calls == {'enrollment': 1, 'network': 3}


def test_future_registry_and_blocked_graph_do_not_prevent_eligible_exhibits():
    sources = dict(network=source({}, scope=SCOPE | dict(cohort='blocked')),
                   enrollment=source({}, available_at='2028-01-01'))
    result = packet.build(case(), context() | dict(sources=sources))
    gaps = {g['kind']: g['reason'] for g in result['gaps']}
    assert gaps['network'] == 'access_denied' and gaps['enrollment'] == 'after_cutoff'
    assert fact(result, 'trigger')
    with pytest.raises(Forbidden):
        packet.build(case(), context() | dict(as_of='2025-01-01'))
    with pytest.raises(Forbidden):
        packet.build(case(), context() | dict(case_id='another'))


def test_native_provider_episode_replay_pins_masked_historical_controls():
    record = case()
    trigger = record['signals'].pop()['signal']['trigger']
    coverage = dict(contract=CONTRACT, release=RELEASE, classification='historical')
    bundle = dict(coverage=coverage, calculation=trigger, rows=4, rule={})
    record.update(provider_refs=[dict(scope=SCOPE, required_scopes=[SCOPE], bundle=bundle,
                                     window=WINDOW, subject=SUBJECT, bundle_id='f'*64)])
    comparison = json.loads(Path('docs/intelligence/REPLAY.json').read_text())
    report = packet.build(record, context() | dict(comparison=comparison))
    assert set(report['codes']) == set(PAIR)
    data = fact(report, 'comparison')['data']
    assert data['billers_including_index']['both_complete'] == 2291
    assert 'august' not in str(data) and 'march_through_july' not in str(data)
    assert 'comparison' not in {f['kind'] for f in packet.build(case(), context() | dict(
        comparison=comparison))['facts']}


def test_paired_result_is_masked_and_requires_current_authority():
    report = packet.build(case(), paired('discrepancy'))
    assert 'net_paid_cents' not in str(report) and 'synthetic-plan' not in str(report)
    assert fact(report, 'paired')['data']['codes'][1]['ledger']
    ctx = paired()
    with pytest.raises(Forbidden):
        packet.received(ctx | dict(case_id='other'))
    assert packet.received(ctx | dict(as_of='2020-01-01')) == []
