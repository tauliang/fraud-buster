"""Exercise the LEIE CSV path with fictional identifiers and open-ended dates."""

import hashlib
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from fraud_buster.investigations.curation import qualify_population
from fraud_buster.investigations.features import build_investigation_features
from fraud_buster.investigations.io import load_json
from fraud_buster.investigations.references import _csv_facts, interval_context, qualify_references
from fraud_buster.storage.mounts import artifact_path


@pytest.mark.parametrize(
    'date_field, state, held',
    [
        ('', '', False),
        ('0', '', False),
        (' 00000000 ', '  ', False),
        (' 0 ', '', False),
        ('20180501', '', True),
        ('2018-05-01', 'NY', True),
        ('0', 'NY', True),
        ('', 'NY', True),
        ('20180231', '', True),
        ('unknown', '', True),
    ],
)
def test_csv_waiver_indicators(tmp_path, date_field, state, held):
    path = tmp_path / 'leie.csv'
    path.write_text(
        'NPI,EXCLDATE,REINDATE,WAIVERDATE,WVRSTATE\n'
        f'1234567893,20180101,0,{date_field},{state}\n',
        encoding='utf-8-sig',
    )
    fact, = _csv_facts(path)
    assert fact['waiver'] is held
    assert fact['end'] is None


def test_zero_date_restores_only_unwaived_role_matches(investigation_env):
    env = investigation_env
    settings = env['settings']
    path = Path(settings['reference_root']) / 'leie.csv'
    path.write_text(
        'NPI,EXCLDATE,REINDATE,WAIVERDATE,WVRSTATE\n'
        '1234567893,20180715,0,0,\n'       # Partial July, full August and September.
        '1000000004,20180101,0,0,NY\n'     # State alone still requires waiver review.
        '1999999984,20180101,0,20180102,\n'
        '1999999984,20180901,0,00000000,\n'
    )
    protocol = env['prepare'](references=[dict(
        kind='exclusion', filename=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        known_at='2026-10-20', source_url='https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv',
    )])
    refs = qualify_references(protocol, settings)
    facts = load_json(refs['payload']['interval_facts'][0])
    assert all(f['history_coverage'] == 'current_active_snapshot' for f in facts)
    assert [f['waiver'] for f in facts] == [False, True, True, False]
    assert interval_context(facts, '1234567893', 'billing', '2018-07', '2026-10-20')['status'] == 'boundary_ambiguous'
    assert interval_context(facts, '1234567893', 'billing', '2018-08', '2026-10-19')['status'] == 'unknown'
    assert interval_context(facts, '1000000004', 'billing', '2018-09', '2026-10-20')['status'] == 'unknown'
    assert interval_context(facts, '1999999984', 'prescribing', '2018-09', '2026-10-20')['fact_ids'] == [facts[3]['fact_id']]

    result = build_investigation_features(qualify_population(protocol, settings), refs, protocol, settings)
    assert result['state'] == 'complete', result['reasons']
    candidates = [row for part in result['payload']['rule_candidates']
                  for row in pq.read_table(artifact_path(part)).to_pylist()]
    assert sum(c['hypothesis'] == 'persistent_growth' for c in candidates) == 1
    hits = [c for c in candidates if c['hypothesis'] == 'dated_exclusion_activity_context']
    assert len(hits) == 4
    assert {(c['billing_npi'], c['service_month'], c['context_role'], c['context_npi'],
             tuple(c['reference_fact_ids'])) for c in hits} == {
        ('1234567893', '2018-08', 'billing', '1234567893', (facts[0]['fact_id'],)),
        ('1234567893', '2018-09', 'billing', '1234567893', (facts[0]['fact_id'],)),
        ('1234567893', '2018-09', 'servicing', '1999999984', (facts[3]['fact_id'],)),
        ('1000000004', '2018-09', 'servicing', '1999999984', (facts[3]['fact_id'],)),
    }


def test_truncated_waiver_fields_stay_on_hold(tmp_path):
    path = tmp_path / 'truncated.csv'
    path.write_text('NPI,EXCLDATE,WAIVERDATE,WVRSTATE\n1234567893,20180101,0\n')
    fact, = _csv_facts(path)
    assert fact['waiver'] is True


def test_open_ended_interval_columns_have_stable_types(monkeypatch):
    import pyarrow as pa
    from fraud_buster.investigations import features

    fact = dict(npi='1234567893', program='Medicaid', roles=['servicing'],
                start='2018-01-01', known_at='2018-02-01', fact_id='sample')
    monkeypatch.setattr(features, 'load_json', lambda _: [fact])
    refs = {'payload': {'interval_facts': ['sample']}}
    empty = features._exclusion_table(refs, '2018-01-31')
    active = features._exclusion_table(refs, '2018-02-01')
    assert len(empty) == 0 and len(active) == 1
    assert empty.schema == active.schema
    assert active.schema.field('end').type == pa.string()
    assert active['end'].to_pylist() == [None]


def test_missing_waiver_column_cannot_clear_a_hold(tmp_path):
    path = tmp_path / 'missing.csv'
    path.write_text('NPI,EXCLDATE\n1234567893,20180101\n')
    fact, = _csv_facts(path)
    assert fact['waiver'] is True


def test_repeated_intervals_and_reinstatements_preserve_one_context_per_role(investigation_env):
    env = investigation_env
    settings = env['settings']
    path = Path(settings['reference_root']) / 'overlap.csv'
    path.write_text(
        'NPI,EXCLDATE,REINDATE,WAIVERDATE,WVRSTATE\n'
        '1234567893,20180701,20180901,0,\n'
        '1234567893,20180615,20180831,0,\n'
        '1234567893,20180701,20180901,0,\n'
    )
    protocol = env['prepare'](references=[dict(
        kind='exclusion', filename=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        known_at='2026-10-20', source_url='https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv',
    )])
    refs = qualify_references(protocol, settings)
    facts = load_json(refs['payload']['interval_facts'][0])
    result = build_investigation_features(qualify_population(protocol, settings), refs, protocol, settings)
    assert result['state'] == 'complete', result['reasons']
    hits = [row for part in result['payload']['rule_candidates']
            for row in pq.read_table(artifact_path(part)).to_pylist()
            if row['hypothesis'] == 'dated_exclusion_activity_context']
    assert len(hits) == 2
    assert {row['context_role'] for row in hits} == {'billing'}
    assert {row['service_month']: row['reference_fact_ids'] for row in hits} == {
        '2018-07': sorted({f['fact_id'] for f in facts}),
        '2018-08': [facts[0]['fact_id']],
    }
