from copy import deepcopy
import json

import pytest

from fraud_buster.deep_dive.clinical import assess, sample, summarize
from tests.integration.deep_fixtures.clinical import notes, plan, rule
from tests.integration.deep_fixtures.payments import claims, event
from tests.integration.deep_fixtures.volume import growth


def review(number):
    return notes()['records'][f'ln_{number:012x}']


@pytest.fixture
def frozen():
    return sample(claims(), growth(), plan())


def test_reproducible_draw_strata_and_no_replacement_or_substitution():
    batch = claims()
    settings = plan() | dict(per_month=3, high_units=10)
    batch['lines'][0]['events'].append(event(3, 'voided'))
    frozen = sample(batch, growth(), settings)
    batch['lines'].reverse()
    assert sample(batch, growth(), settings) == frozen
    strata = frozen['strata']
    assert len(strata) == 9 and sum(s['period'] == 'baseline' for s in strata) == 6
    assert strata[0]['shortfall'] == 2 and strata[0]['drawn'] == 1
    assert strata[6]['drawn'] == 3 and strata[6]['targeted'] == 2
    assert frozen['eligible'] == 26
    assert sample(batch, growth(), settings | dict(seed='another-seed'))['selected'] != frozen['selected']
    assert all(r['targeted'] in ([], ['duplicate']) for r in frozen['selected'])
    assert 'protected-' not in json.dumps(frozen)
    with pytest.raises(ValueError, match='cutoff'):
        sample(batch, growth(), settings | dict(sampled_on='2024-01-01'))
    with pytest.raises(ValueError, match='per_month'):
        sample(batch, growth(), settings | dict(per_month=True))


def test_clinical_records_support_contradict_or_leave_open(frozen):
    first, conflict, missing, corrected, absent = [
        assess(claims(), frozen, review(i)) for i in range(1, 6)
    ]
    assert first['care'] == 'supported' and first['units'] == 'contradicted'
    assert first['allowable_cents'] == 6000 and first['determination_ref'] in first['citations']
    assert conflict['outcome'] == 'disputed' and 'ref-conflict' in conflict['citations']
    assert missing['outcome'] == 'missing' and missing['care'] == missing['units'] == 'unavailable'
    assert corrected['outcome'] == 'supported' and 'ref-original-date' in corrected['citations']
    assert absent['care'] == 'contradicted' and absent['outcome'] == 'unsupported'
    assert {'ref-no-visit', 'treatment-00005'} <= set(absent['citations'])
    assert 'protected-' not in json.dumps(first) and '2022-12-01' not in json.dumps(first)
    assert first == assess(claims(), frozen, review(1))


def test_summary_keeps_overlap_and_open_records_separate(frozen):
    outcomes = [assess(claims(), frozen, review(i)) for i in range(1, 6)]
    result = summarize(frozen, outcomes * 2)
    assert result['unique'] == dict(selected=27, examined=5, pending=22, supported=1, unsupported=2,
                                    missing=1, disputed=1)
    assert result['targeted']['examined'] == 5 and result['random']['examined'] == 2
    assert result['overlap'] == 18
    overlap, = [s for s in frozen['selected'] if s['line_id'] == 'ln_000000000001']
    assert overlap['random'] and overlap['targeted'] == ['duplicate', 'high_units']
    with pytest.raises(ValueError, match='one current'):
        summarize(frozen, outcomes + [assess(claims(), frozen, review(1) | dict(source_version='v2'))])
    with pytest.raises(ValueError, match='changed'):
        summarize(frozen, [outcomes[0] | dict(outcome='supported')])


def test_effective_rule_change_and_payer_determinations(frozen):
    item = review(1)
    item['determination'] = None
    item['rules'][0]['effective_end'] = '2022-11-30'
    missing = assess(claims(), frozen, item)
    assert missing['rule_version'] is missing['allowable_cents'] is None
    assert missing['units'] == 'unavailable'
    item['rules'].append(rule(effective_start='2022-12-01', minimum_minutes=[5, 15, 25, 40],
                              version='exercise-rule-b', citation='rule-b'))
    revised = assess(claims(), frozen, item)
    assert revised['units'] == 'supported' and revised['rule_version'] == 'exercise-rule-b'
    assert revised['allowable_cents'] is None
    assert 'rule-b' in revised['citations'] and 'ref-rule-a' not in revised['citations']
    with pytest.raises(ValueError, match='determination'):
        assess(claims(), frozen, item | dict(determination=review(1)['determination']))
    with pytest.raises(ValueError, match='overlapping'):
        assess(claims(), frozen, item | dict(rules=[rule(), rule()]))
    with pytest.raises(ValueError, match='thresholds'):
        assess(claims(), frozen, item | dict(rules=[rule(minimum_minutes=[3, 1])]))


def test_covering_clinician_and_opposing_independent_evidence(frozen):
    item = review(2)
    item['treatment']['clinician_key'] = item['encounters'][0]['clinician_key'] = 'substitute'
    assert assess(claims(), frozen, item)['care'] == 'inconclusive'
    item['checks']['covering_clinician'] = 'verified'
    assert assess(claims(), frozen, item)['care'] == 'supported'
    item['encounters'][1]['status'] = 'no_service'
    assert assess(claims(), frozen, item)['care'] == 'inconclusive'
    assert assess(claims(), frozen, item | dict(encounters=[]))['care'] == 'inconclusive'
    item['encounters'][1]['clinician_key'] = 'out-of-scope'
    with pytest.raises(ValueError, match='clinician'):
        assess(claims(), frozen, item)
    with pytest.raises(ValueError, match='Encounter'):
        assess(claims(), frozen, review(4) | dict(checks=None))


def test_authorization_modifiers_and_individual_service(frozen):
    item = review(4)
    assert assess(claims(), frozen, item | dict(authorization=None))['units'] == 'unavailable'
    item['authorization']['approved'] = False
    assert assess(claims(), frozen, item)['units'] == 'contradicted'
    item = review(4)
    item['treatment']['one_on_one'] = None
    assert assess(claims(), frozen, item)['units'] == 'unavailable'
    item['treatment']['one_on_one'] = False
    assert assess(claims(), frozen, item)['units'] == 'contradicted'
    item = review(4)
    item['rules'][0]['required_modifiers'] = ['59']
    assert assess(claims(), frozen, item)['units'] == 'contradicted'
    assert assess(claims(), frozen, review(1) | dict(checks=None))['units'] == 'inconclusive'


def test_reject_tampered_selection_changed_claims_and_off_sample_reviews(frozen):
    altered = deepcopy(frozen)
    altered['selected'].pop()
    with pytest.raises(ValueError, match='frozen'):
        assess(claims(), altered, review(1))
    with pytest.raises(ValueError, match='changed'):
        assess(claims() | dict(source_version='v2'), frozen, review(1))
    with pytest.raises(ValueError, match='selected'):
        assess(claims(), frozen, review(1) | dict(line_id='ln_aaaaaaaaaaaa'))
    item = review(1)
    item['treatment']['recorded_on'] = '2020-01-01'
    with pytest.raises(ValueError, match='dates'):
        assess(claims(), frozen, item)
    item['authorization']['effective_end'] = '2020-01-01'
    with pytest.raises(ValueError, match='authorization'):
        assess(claims(), frozen, item)
    with pytest.raises(ValueError, match='schema'):
        assess(claims(), frozen, review(1) | dict(raw_note='private'))
