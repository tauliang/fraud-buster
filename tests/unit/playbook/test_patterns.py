"""All counts and structurally valid identifiers here are synthetic."""
import pytest

from fraud_buster.curation.common import npi
from fraud_buster.playbook.patterns import (
    HYPOTHESES, ShiftPlan, SyncPlan, compare_holdout, freeze_holdout, substitution,
    synchronized_changes, turnover,
)

IDS = [str(x) for x in range(1000000000, 1000000900) if npi(str(x))[1] == 'structurally_valid']
BILLER, OTHER, THIRD = IDS[:3]
MONTHS = [f'2022-{i:02}' for i in range(1, 10)]


def test_each_pattern_has_counterevidence_and_a_payment_limit():
    assert set(HYPOTHESES) == {'growth', 'substitution', 'turnover', 'synchronized'}
    for item in HYPOTHESES.values():
        assert all(item[k] for k in ('observable', 'alternatives', 'owner', 'minimum_record',
                                     'gaps', 'disproof', 'payment_limit'))
        assert 'reversals' in item['payment_limit']


def series(i=0, *, growth=True, swap='both', year=2022, code='A', base=40):
    biller = IDS[i]
    partners = IDS[10 + 6*i:16 + 6*i]
    monthly, edges = [], []
    for j, month in enumerate(MONTHS):
        month = str(year) + month[4:]
        total = base * (5 if growth and j >= 6 else 1)
        k = 2 * (j // 3) if swap == 'both' else (2 if swap == 'late' and j >= 6 else 0)
        monthly.append(dict(billing_npi=biller, hcpcs=code, service_month=month,
                            known_role_fraction=1, released_lines=total))
        for n in partners[k:k+2]:
            edges.append(dict(source_npi=biller, target_npi=n, hcpcs=code,
                              service_month=month, released_lines=total//2))
    episode = dict(billing_npi=biller, hcpcs=code, first_end=monthly[-1]['service_month'])
    return episode, monthly, edges


def collect(*fixtures):
    return turnover([e for e, _, _ in fixtures], [r for _, ms, _ in fixtures for r in ms],
                    [r for _, _, es in fixtures for r in es])


def test_first_windows_count_distinct_partners_per_block_and_reconcile():
    sample = series()
    # Each month can have only one NPI, as long as their union is large enough.
    sample[2].pop(1)
    sample[2][0]['released_lines'] = 40
    report = collect(sample, series(1, swap='late'), series(2, swap='never'))
    assert report['counts'] == dict(total=3, eligible=3, excluded=0, incomplete=0,
                                    before_growth=1, at_growth=2, both=1)
    assert report['ranking'] == 'defer'
    with pytest.raises(ValueError, match='Duplicate'):
        turnover([sample[0]] * 2, sample[1], sample[2])


@pytest.mark.parametrize(('change', 'reason'), [
    (lambda m,e: m.pop(3), 'missing_month'),
    (lambda m,e: m[0].update(known_role_fraction=.98), 'incomplete_identity'),
    (lambda m,e: e.pop(5), 'line_mismatch'),
    (lambda m,e: e[4].update(target_npi=BILLER), 'self_link'),
    (lambda m,e: e[4].update(target_npi='0'), 'incomplete_identity'),
    (lambda m,e: e.append(e[0]), 'duplicate_edge'),
    (lambda m,e: m.append(m[0]), 'duplicate_month'),
])
def test_whole_window_removed_for_defects(change, reason):
    sample = series()
    change(*sample[1:])
    report = collect(sample)
    assert report['counts']['eligible'] == 0 and report['reasons'] == {reason: 1}
    assert report['counts']['excluded'] + report['counts']['incomplete'] == 1


def test_small_union_excluded():
    episode, months, edges = series()
    assert turnover([episode], months, [r | {'released_lines': 2*r['released_lines']}
                                        for r in edges[::2]])['reasons'] == {'small_block': 1}


def test_separate_matched_holdout_rejects_development_overlap_and_reuse():
    dev = collect(series(0, year=2020))
    observed = collect(series(0), series(1), series(2, growth=False, swap='never'),
                       series(3, year=2021), series(4, code='B'), series(5, base=120), series(6))
    frozen = freeze_holdout(dev, observed, development_end='2021-06', volume_tolerance_pct=10)
    result = compare_holdout(frozen, observed)
    assert result['matched_pairs'] == 1
    assert result['unmatched_flagged'] == 3
    assert result['excluded'] == {'development_identity': 1, 'development_period': 1}
    assert result['flagged']['at_growth'] == 1 and result['controls']['at_growth'] == 0
    assert result['flagged']['interval95'][0] < 1
    assert result['ranking'] == 'defer'
    assert frozen == freeze_holdout(dev, observed, development_end='2021-06', volume_tolerance_pct=10)
    observed['observations'][2]['at_growth'] = True
    with pytest.raises(ValueError, match='changed'):
        compare_holdout(frozen, observed)


def test_no_independent_comparison_is_a_gap_and_changed_selection_is_rejected():
    dev, observed = collect(series(0, year=2020)), collect(series(1))
    frozen = freeze_holdout(dev, observed, development_end='2020-12')
    result = compare_holdout(frozen, observed)
    assert result['status'] == 'unavailable' and result['controls']['interval95'] is None
    frozen['pairs'].append([0, 0])
    with pytest.raises(ValueError, match='changed'):
        compare_holdout(frozen, observed)
    with pytest.raises(ValueError, match='development'):
        freeze_holdout(dev, observed, development_end='2020-02')


def mapping():
    return dict(status='qualified', known_at='2022-01-01', families=[
        dict(family='f', code=c, start='2021-01', end=None) for c in 'AB'])


def mix(widespread=False):
    return [dict(billing_npi=b, hcpcs=c, service_month=m,
                 released_lines=100 + (40 if c == 'A' else -40) * int(i >= 3 and (widespread or b == BILLER)))
            for b in IDS[:4] for c in 'AB' for i, m in enumerate(MONTHS[-6:])]


SHIFT = ShiftPlan(end='2022-09', as_of='2022-09-30', block_months=3, tolerance_pct=5)


def shift(rows, reference=None, **kwargs):
    return substitution(rows, mapping() if reference is None else reference, plan=SHIFT,
                        billing_npi=BILLER, rising='A', falling='B', **kwargs)


def test_substitution_requires_complete_family_and_compares_ordinary_changes():
    result = shift(mix())
    assert result['status'] == 'isolated_shift' and result['family_totals'] == [600, 600]
    assert result['counts'] == dict(total=4, eligible=4, excluded=0, incomplete=0)
    assert shift(mix(True))['status'] == 'peer_wide_shift'
    assert shift(mix(), consolidation_record='verified-transfer')['status'] == 'documented_consolidation'
    assert shift(mix()[1:])['reason'] == 'missing_month'
    assert shift(mix()[:12])['reason'] == 'insufficient_peers'
    changed = mix()
    changed[3]['released_lines'] += 31
    assert shift(changed)['status'] == 'no_offset'
    changed[3]['released_lines'] -= 1
    assert shift(changed)['status'] == 'isolated_shift'


@pytest.mark.parametrize('reference', [
    {}, mapping() | {'known_at':'2023-01-01'}, mapping() | {'status':'draft'},
    mapping() | {'families': mapping()['families'][:1]},
    mapping() | {'families': mapping()['families']*2},
    mapping() | {'families': [row | {'end':'2022-09'} for row in mapping()['families']]},
])
def test_missing_ambiguous_late_or_expired_mapping_is_unavailable(reference):
    assert shift(mix(), reference)['status'] == 'unavailable'


SYNC = SyncPlan(end='2022-09', max_degree=3, min_increase_pct=5, max_increase_pct=40,
                repeats=2, shuffles=39, seed=92)


def networks(broad=False):
    rows = []
    for j, b in enumerate(IDS[:6]):
        for i, m in enumerate(MONTHS):
            lines = 100 + max(0, i - 5)*10 if j < 2 or broad else 100
            rows.append(dict(source_npi=b, target_npi=IDS[20+j//2], released_lines=lines,
                             hcpcs='A', service_month=m, target_global_degree=2,
                             source_global_degree=1, source_ref=f'example:{j}-{i}'))
    return rows


def sync(rows, **kwargs):
    monthly = [dict(billing_npi=r['source_npi'], service_month=r['service_month'],
                    released_lines=r['released_lines'], known_role_fraction=1, hcpcs=r['hcpcs'])
               for r in rows]
    return synchronized_changes(rows, monthly=kwargs.get('monthly', monthly),
                                plan=SYNC, hcpcs='A', expected_edges=kwargs.get('expected_edges', 54))


def test_synchronized_changes_preserve_refs_and_compare_peers_and_date_shuffles():
    rows = networks()
    report = sync(rows)
    assert report == sync(rows[::-1])
    assert report['counts'] == dict(total=3, eligible=3, excluded=0, incomplete=0)
    found, = [r for r in report['hubs'] if r['status'] == 'repeated_change']
    assert found['matched_hubs'] == 2 and found['matched_repeats'] == 0
    assert found['shuffled_at_least_observed'] < SYNC.shuffles
    assert {r['source_ref'] for r in found['edges']} == {r['source_ref'] for r in rows[:18]}
    assert found['months'] == MONTHS[-3:]
    assert report['ranking'] == 'defer' and report['scope'] == 'scoped_only'
    assert {r['status'] for r in sync(networks(True))['hubs']} == {'common_change'}


def test_scope_loss_never_creates_an_uncommon_hub():
    edges = networks()
    assert sync(edges[:-1])['status'] == 'incomplete'
    edges[0]['target_global_degree'] = 4
    result = sync(edges)
    assert result['counts']['incomplete'] == 1 and result['status'] == 'incomplete'
    assert not any(h['status'] == 'repeated_change' for h in result['hubs'])
    assert sync(edges[:18], expected_edges=18)['status'] == 'incomplete'
    edges[0].pop('source_ref')
    assert sync(edges)['status'] == 'incomplete'


def test_no_comparators_or_baseline_and_no_double_counted_edges():
    rows = networks()[:18]
    assert sync(rows, expected_edges=len(rows))['hubs'][0]['status'] == 'unmatched'
    assert sync(rows + [rows[0]], expected_edges=19)['status'] == 'incomplete'
    for edge in rows[-3:]:
        edge['released_lines'] = 600
    assert sync(rows, expected_edges=len(rows))['hubs'][0]['status'] == 'no_repetition'
    with pytest.raises(ValueError):
        SyncPlan(end='invalid')
    with pytest.raises(ValueError):
        ShiftPlan(end='2022-09', as_of='2022-09-10', tolerance_pct=-1)


def test_servicing_identity_leakage_is_excluded_even_across_billers():
    dev = collect(series(0, year=2020))
    fresh = series(1)
    fresh[2][0].update(target_npi=IDS[10])
    observed = collect(fresh, series(2, growth=False))
    frozen = freeze_holdout(dev, observed, development_end='2020-09')
    assert frozen['excluded'] == {'development_identity': 1}
    assert compare_holdout(frozen, observed)['status'] == 'unavailable'


def test_match_caliper_and_unique_biller_are_enforced():
    dev = collect(series(0, year=2020))
    sample = collect(series(1), series(1, code='B'), series(2, growth=False, base=46))
    assert freeze_holdout(dev, sample, development_end='2020-09')['pairs'] == []
    frozen = freeze_holdout(dev, sample, development_end='2020-09', volume_tolerance_pct=15)
    assert frozen['excluded'] == {'repeated_identity': 1}
    assert len(frozen['pairs']) == 1
    with pytest.raises(ValueError):
        freeze_holdout(dev, sample, development_end='2020-09', volume_tolerance_pct=-1)


def test_missing_or_extra_links_cannot_distort_individual_growth_totals():
    assert sync(networks(), monthly=[])['status'] == 'incomplete'
    rows = networks()
    rows[0]['released_lines'] = None
    assert sync(rows)['status'] == 'incomplete'
    with pytest.raises(ValueError):
        SyncPlan(end='2022-09', repeats=1)
    rows = networks()
    for row in rows:
        row.update(target_global_degree=6, target_npi=IDS[20])
    result = sync(rows)
    assert result['counts']['excluded'] == 1 and result['status'] == 'unavailable'


def test_malformed_ambiguous_and_time_varying_families_are_unavailable():
    assert shift(mix(), mapping() | {'known_at': 'unknown'})['status'] == 'unavailable'
    assert shift(mix(), mapping() | {'families': [dict(row, family=row['code'])
                                                   for row in mapping()['families']]})['status'] == 'unavailable'
    reference = mapping()
    reference['families'].append(dict(code='C', family='f', start='2022-05', end=None))
    assert shift(mix(), reference)['status'] == 'unavailable'
    with pytest.raises(ValueError):
        substitution(mix(), mapping(), plan=SHIFT, billing_npi=BILLER, rising='A', falling='A')


def test_rejected_growth_observation_cannot_reenter_the_holdout_as_a_control():
    dev = collect(series(0, year=2020))
    flagged = series(1, code='B')
    flagged[2][0].update(target_npi=IDS[10])  # partner previously seen in development
    candidate = series(1, growth=False, code='A')
    sample = collect(flagged, candidate, series(2, code='A'))
    frozen = freeze_holdout(dev, sample, development_end='2020-09')
    assert frozen['pairs'] == []
    assert frozen['excluded'] == {'development_identity': 1, 'flagged_biller': 1}

    # This time the flagged observation is dropped before matching due to
    # incomplete servicing information. Its biller is still ineligible as a control.
    flagged[0].update(flagged=True)
    flagged[1][0]['known_role_fraction'] = 0
    sample = collect(flagged, candidate, series(2, code='A'))
    frozen = freeze_holdout(dev, sample, development_end='2020-09')
    assert frozen['pairs'] == []
    assert frozen['excluded'] == {'flagged_biller': 1}
