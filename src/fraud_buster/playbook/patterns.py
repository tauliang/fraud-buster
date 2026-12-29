"""Scoped, offline comparison of released claim-line patterns.

Inputs belong to a single pinned source revision and rule version. Results contain
provider identifiers. Keep them outside Git and out of live review rankings.
"""
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from math import sqrt
from random import Random

from fraud_buster.contracts.identity import canonical_id
from fraud_buster.curation.common import npi
from fraud_buster.detection.growth import month_index, month_name


def _hypothesis(observable, alternatives, owner, minimum_record, gaps, disproof):
    return dict(observable=observable, alternatives=alternatives, owner=owner,
                minimum_record=minimum_record, gaps=gaps, disproof=disproof,
                payment_limit='Require payer-specific adjudication, adjustments and reversals '
                              'before any payment conclusion.')


HYPOTHESES = {
    'growth': _hypothesis(
        'Three high months versus six prior months', ['Backlog release', 'New operations'],
        'Payer operations', 'Dated encounter and submission ledger', 'Service dates and case mix',
        'Late submissions reconcile the entire change.'),
    'substitution': _hypothesis(
        'Offsetting code shifts within a stable family', ['Coding bulletin', 'Consolidation'],
        'Program coding lead', 'Effective coding policy and sampled service records',
        'Code equivalence and payer applicability', 'The applicable code conversion explains the shift.'),
    'turnover': _hypothesis(
        'No shared servicing NPI between consecutive blocks', ['Roster transfer', 'Reporting change'],
        'Enrollment administrator', 'Independently dated enrollment and staffing roster',
        'Assignment of work to individuals', 'The roster and transfer dates explain the full change.'),
    'synchronized': _hypothesis(
        'Repeated modest increases around a shared servicing NPI', ['Batch release', 'Seasonality'],
        'Payer reporting team', 'Independent submission log with batch and service dates',
        'Actual service and control relationships', 'Batch dates reconcile the apparent synchronization.'),
}


def _months(end, size):
    last = month_index(end)
    return [month_name(i) for i in range(last - size + 1, last + 1)]


def _usable(value):
    return npi(value) == (value, 'structurally_valid')


def _positive(value):
    return type(value) is int and value > 0


def _counts(total, *, incomplete=0, excluded=0):
    return dict(total=total, eligible=total-incomplete-excluded, incomplete=incomplete, excluded=excluded)


def _window(months, links, key):
    biller, code, end = key
    blocks = [set(), set(), set()]
    totals = []
    for i, month in enumerate(_months(end, 9)):
        grain = (biller, code, month)
        rows = months.get(grain)
        if not rows:
            return None, 'missing_month'
        if len(rows) != 1:
            return None, 'duplicate_month'
        row = rows[0]
        edges = links.get(grain, [])
        partners = {r['target_npi'] for r in edges}
        if row.get('known_role_fraction') != 1 or not all(map(_usable, partners)):
            return None, 'incomplete_identity'
        if len(partners) != len(edges):
            return None, 'duplicate_edge'
        total = row['released_lines']
        if (not _positive(total) or any(not _positive(r['released_lines']) for r in edges)
                or sum(r['released_lines'] for r in edges) != total):
            return None, 'line_mismatch'
        totals.append(total)
        blocks[i // 3].update(partners)
    if any(biller in block for block in blocks):
        return None, 'self_link'
    if min(map(len, blocks)) < 2:
        return None, 'small_block'
    twice_median = sum(sorted(totals[:6])[2:4])
    return dict(billing_npi=biller, hcpcs=code, first_end=end,
                volume=sum(totals[:6]), coverage=1, servicing_npis=sorted(set.union(*blocks)),
                flagged=min(totals[6:]) >= 100 and min(totals[6:]) > 2 * twice_median,
                before_growth=blocks[0].isdisjoint(blocks[1]),
                at_growth=blocks[1].isdisjoint(blocks[2])), None


def turnover(episodes, monthly, edges):
    """Pass first windows of episodes, or equivalent candidate control windows."""
    episodes = list(episodes)
    keys = [(r['billing_npi'], r['hcpcs'], r['first_end']) for r in episodes]
    # Retain the screening decision even if a turnover-specific check later
    # excludes this window. A different code is not a clean control for it.
    flagged_billers = {r['billing_npi'] for r in episodes if r.get('flagged') is True}
    if len(set(keys)) != len(keys):
        raise ValueError('Duplicate episode')
    months, links = defaultdict(list), defaultdict(list)
    for row in monthly:
        months[row['billing_npi'], row['hcpcs'], row['service_month']].append(row)
    for edge in edges:
        links[edge['source_npi'], edge['hcpcs'], edge['service_month']].append(edge)
    observations, reasons = [], Counter()
    identities = {k[0] for k in keys if _usable(k[0])}
    for key in sorted(keys):
        if not _usable(key[0]):
            reasons['invalid_biller'] += 1
            continue
        biller, code, end = key
        for month in _months(end, 9):
            identities.update(r['target_npi'] for r in links.get((biller, code, month), [])
                              if _usable(r['target_npi']))
        observation, reason = _window(months, links, key)
        if reason:
            reasons[reason] += 1
        else:
            observations.append(observation)
            if observation['flagged']:
                flagged_billers.add(biller)
    excluded = reasons['self_link'] + reasons['small_block']
    counts = _counts(len(keys), incomplete=reasons.total()-excluded, excluded=excluded)
    counts.update(before_growth=sum(r['before_growth'] for r in observations),
                  at_growth=sum(r['at_growth'] for r in observations),
                  both=sum(r['before_growth'] and r['at_growth'] for r in observations))
    return dict(counts=counts, reasons=dict(reasons), observations=observations,
                flagged_billers=sorted(flagged_billers),
                keys=[list(k) for k in sorted(keys)], identities=sorted(identities), ranking='defer')


def freeze_holdout(development, sample, *, development_end, volume_tolerance_pct=10):
    """Select without reading turnover outcomes. Match once per biller without replacement."""
    cutoff = month_index(development_end)
    if any(month_index(k[2]) > cutoff for k in development['keys']):
        raise ValueError('Cutoff precedes the end of development')
    if type(volume_tolerance_pct) is not int or not 0 <= volume_tolerance_pct <= 100:
        raise ValueError('Expected a relative volume tolerance in [0, 100]')
    seen = set(development['identities'])
    reasons = Counter()
    cases, controls = [], defaultdict(list)
    rows = sample['observations']
    # A biller with any held-out flagged episode can never supply a control.
    flagged_billers = set(sample['flagged_billers'])
    ordered = sorted(range(len(rows)), key=lambda i: (
        not rows[i]['flagged'], rows[i]['first_end'], rows[i]['billing_npi'], rows[i]['hcpcs']))
    selected = set()
    for i in ordered:
        row = rows[i]
        biller = row['billing_npi']
        if biller in seen or not seen.isdisjoint(row['servicing_npis']):
            reasons['development_identity'] += 1
        elif month_index(row['first_end']) - 8 <= cutoff:
            reasons['development_period'] += 1
        elif biller in selected:
            reasons['repeated_identity'] += 1
        elif not row['flagged'] and biller in flagged_billers:
            reasons['flagged_biller'] += 1
        else:
            selected.add(biller)
            if row['flagged']:
                cases.append(i)
            else:
                controls[row['hcpcs'], row['first_end'], row['coverage']].append(i)

    pairs = []
    for i in cases:
        row = rows[i]
        pool = controls[row['hcpcs'], row['first_end'], row['coverage']]
        def distance(j):
            return abs(row['volume'] - rows[j]['volume'])

        if pool:
            j = min(pool, key=distance)
            if 100 * distance(j) <= volume_tolerance_pct * row['volume']:
                pairs.append([i, j])
                pool.remove(j)
    policy = dict(development_end=development_end, volume_tolerance_pct=volume_tolerance_pct,
                  volume='six_month_baseline_lines', exact=['hcpcs', 'first_end', 'coverage'],
                  order='first_eligible_flag_then_first_control_per_biller_nearest_volume',
                  development_id=canonical_id('turnover_development', development),
                  sample_id=canonical_id('turnover_holdout', sample), pairs=pairs,
                  unmatched_flagged=len(cases)-len(pairs),
                  unmatched_controls=sum(map(len, controls.values())), excluded=dict(reasons))
    return policy | {'selection_id': canonical_id('turnover_pairs', policy)}


def _rate(rows):
    # Marginal Wilson limits describe sampling uncertainty, not a paired effect test.
    n = len(rows)
    k = sum(r['at_growth'] for r in rows)
    interval = None
    if n:
        z = 1.96
        center = (k + z*z/2) / (n + z*z)
        radius = z * sqrt(k*(n-k)/n + z*z/4) / (n + z*z)
        interval = [max(0, center-radius), min(1, center+radius)]
    return dict(n=n, at_growth=k, share=k/n if n else None, interval95=interval)


def compare_holdout(frozen, sample):
    """Verify the original selection and sample before comparing adjacent-block turnover."""
    policy = {k: v for k, v in frozen.items() if k != 'selection_id'}
    if (canonical_id('turnover_pairs', policy) != frozen['selection_id']
            or canonical_id('turnover_holdout', sample) != policy['sample_id']):
        raise ValueError('Selection or sample changed')
    pairs = frozen['pairs']
    rows = sample['observations']
    return dict(status='descriptive' if pairs else 'unavailable',
                gap=None if pairs else 'no_independent_pairs', matched_pairs=len(pairs),
                flagged=_rate([rows[i] for i, _ in pairs]), controls=_rate([rows[j] for _, j in pairs]),
                unmatched_flagged=frozen['unmatched_flagged'], unmatched_controls=frozen['unmatched_controls'],
                excluded=frozen['excluded'], input_counts=sample['counts'],
                selection_id=frozen['selection_id'], ranking='defer')


@dataclass(frozen=True)
class ShiftPlan:
    end: str
    as_of: str
    block_months: int = 3
    tolerance_pct: int = 5
    min_peers: int = 2

    def __post_init__(self):
        date.fromisoformat(self.as_of)
        month_index(self.end)
        if (not _positive(self.block_months) or not _positive(self.min_peers)
                or not 0 <= self.tolerance_pct <= 100):
            raise ValueError('Invalid substitution plan')


def _family_codes(reference, months, pair, as_of):
    """Qualified mappings use inclusive start and exclusive end months."""
    if not reference or reference.get('status') != 'qualified':
        return None
    cutoff = date.fromisoformat(as_of)
    by_month = []
    try:
        for month in months:
            mapping = defaultdict(list)
            for row in reference['families']:
                if date.fromisoformat(row.get('known_at') or reference['known_at']) > cutoff:
                    continue
                if (month_index(row['start']) <= month_index(month)
                        and (row['end'] is None or month_index(month) < month_index(row['end']))):
                    mapping[row['code']].append(row['family'])
            families = {family for c in pair for family in mapping[c]}
            if len(families) != 1 or any(len(mapping[c]) != 1 for c in pair):
                return None
            family, = families
            codes = {c for c, values in mapping.items() if family in values}
            if not family or any(len(mapping[c]) != 1 for c in codes):
                return None
            by_month.append((family, codes))
    except (KeyError, TypeError, ValueError):
        return None
    return by_month[0][1] if all(entry == by_month[0] for entry in by_month) else None


def substitution(monthly, reference, *, plan, billing_npi, rising, falling, consolidation_record=None):
    """Compare a fixed pair with a complete, stable mapped family at the same biller."""
    months = _months(plan.end, plan.block_months * 2)
    if rising == falling:
        raise ValueError('Two distinct codes are required')
    codes = _family_codes(reference, months, (rising, falling), plan.as_of)
    result = dict(status='unavailable', plan=asdict(plan), ranking='defer')
    if not codes:
        return result | dict(reason='mapping_unavailable')
    observations = defaultdict(lambda: defaultdict(list))
    for row in monthly:
        code, month = row['hcpcs'], row['service_month']
        if code in codes and month in months:
            observations[row['billing_npi']][code, month].append(row['released_lines'])
    observations.setdefault(billing_npi, {})
    comparisons = {}
    for biller, cells in observations.items():
        if (not _usable(biller) or len(cells) != len(codes)*len(months)
                or any(len(x) != 1 or not _positive(x[0]) for x in cells.values())):
            continue
        before, after = months[:plan.block_months], months[plan.block_months:]
        totals = {c: [sum(cells[c, m][0] for m in block) for block in (before, after)] for c in codes}
        left, right = (sum(t[i] for t in totals.values()) for i in (0, 1))
        rise = totals[rising][1] - totals[rising][0]
        fall = totals[falling][0] - totals[falling][1]
        stable = 100 * abs(right-left) <= plan.tolerance_pct * left
        offset = rise > 0 and fall > 0 and 100 * abs(rise-fall) <= plan.tolerance_pct * left
        comparisons[biller] = dict(family_totals=[left, right], rise=rise, fall=fall,
                                    shifted=stable and offset)
    result['counts'] = _counts(len(observations), incomplete=len(observations)-len(comparisons))
    if billing_npi not in comparisons:
        return result | dict(reason='missing_month')
    result.update(comparisons.pop(billing_npi))
    shifts = sum(p['shifted'] for p in comparisons.values())
    result.update(peers=len(comparisons), peers_shifting=shifts)
    if not result['shifted']:
        result.update(status='no_offset')
    elif consolidation_record:
        result.update(status='documented_consolidation', record=consolidation_record)
    elif len(comparisons) < plan.min_peers:
        result.update(reason='insufficient_peers')
    elif 2 * shifts >= len(comparisons):
        result.update(status='peer_wide_shift')
    else:
        result.update(status='isolated_shift' if shifts == 0 else 'mixed_shift')
    return result


@dataclass(frozen=True)
class SyncPlan:
    end: str
    max_degree: int = 5
    min_increase_pct: int = 5
    max_increase_pct: int = 40
    repeats: int = 2
    shuffles: int = 99
    seed: int = 0

    def __post_init__(self):
        month_index(self.end)
        if (not 2 <= self.repeats <= 3 or self.max_degree < 2 or not _positive(self.shuffles)
                or not 0 < self.min_increase_pct <= self.max_increase_pct < 300):
            raise ValueError('Invalid synchrony plan')


def _repeat_months(changes, plan):
    """Require the same two or more billers to move together repeatedly."""
    dates = set()
    for i, first in enumerate(changes):
        for second in changes[i+1:]:
            common = first & second & {6, 7, 8}
            if len(common) >= plan.repeats:
                dates.update(common)
    return sorted(dates)


def _change_dates(link, totals, plan):
    # Exclude billers meeting R001 in this code across all their servicing links.
    twice_median = sum(sorted(totals[:6])[2:4])
    if min(totals[6:]) >= 100 and min(totals[6:]) > 2 * twice_median:
        return set()
    return {i for i in range(1, 9)
            if plan.min_increase_pct * link[i-1] <= 100 * (link[i] - link[i-1])
            <= plan.max_increase_pct * link[i-1]}


def _compare_hub(hub, peers, plan):
    peer_repeats = sum(bool(p['months']) for p in peers)
    hub.update(matched_hubs=len(peers), matched_repeats=peer_repeats)
    if not hub['months']:
        hub.update(status='no_repetition')
    elif not peers:
        hub.update(status='unmatched')
    else:
        # Preserve each biller's count of increasing months under date permutation.
        rng = Random(plan.seed)
        repeated = 0
        for _ in range(plan.shuffles):
            shifted = [set(rng.sample(range(1, 9), len(dates))) for dates in hub['changes']]
            repeated += len(_repeat_months(shifted, plan)) >= len(hub['months'])
        common = sum(bool(set(hub['months']) & set(p['months'])) for p in peers)
        hub.update(shuffled_at_least_observed=repeated,
                   status='common_change' if common * 2 >= len(peers) else 'repeated_change')


def synchronized_changes(edges, *, monthly, plan, hcpcs, expected_edges):
    """Evaluate a complete, declared nine-month, single-code scope of observed edges.

    Compare only stable neighborhoods. Require the full source and target degrees,
    so links lost through scope filtering cannot create a new rare hub.
    """
    months = _months(plan.end, 9)
    rows = list(edges)
    result = dict(scope='scoped_only', ranking='defer', plan=asdict(plan), expected_edges=expected_edges,
                  observed_edges=len(rows), status='incomplete', hubs=[])
    links, sources = defaultdict(dict), defaultdict(dict)
    invalid = set()
    for edge in rows:
        b, t, m = edge['source_npi'], edge['target_npi'], edge['service_month']
        if ((b, m) in links[t] or not edge.get('source_ref') or not _usable(b) or not _usable(t)
                or edge['hcpcs'] != hcpcs or m not in months or not _positive(edge['released_lines'])):
            invalid.add(t)
        links[t][b, m] = edge
        sources[b, m][t] = edge
    if not rows or len(rows) != expected_edges:
        return result | dict(reason='scope_size_mismatch', counts=_counts(len(links), incomplete=len(links)))
    totals = defaultdict(list)
    for row in monthly:
        if row['hcpcs'] == hcpcs and row['service_month'] in months:
            totals[row['billing_npi'], row['service_month']].append(row)
    if set(totals) != set(sources):
        return result | dict(reason='monthly_scope_mismatch', counts=_counts(len(links), incomplete=len(links)))
    for key, records in totals.items():
        neighbors = sources[key]
        if (len(records) != 1 or records[0].get('known_role_fraction') != 1
                or not _positive(records[0]['released_lines'])
                or any(not _positive(e['released_lines']) for e in neighbors.values())
                or sum(e['released_lines'] for e in neighbors.values()) != records[0]['released_lines']):
            invalid.update(neighbors)
    excluded = 0
    for t, group in sorted(links.items(), key=lambda x: str(x[0])):
        members = sorted({b for b, m in group}, key=str)
        degree = len(members)
        if (t in invalid or len(group) != 9 * degree or
                any(e.get('target_global_degree') != degree or
                    e.get('source_global_degree') != len(sources[b, m]) for (b, m), e in group.items())):
            invalid.add(t)
            continue
        if t in members or not 2 <= degree <= plan.max_degree:
            excluded += 1
            continue
        changes = []
        for b in members:
            link = [group[b, m]['released_lines'] for m in months]
            overall = [totals[b, m][0]['released_lines'] for m in months]
            changes.append(_change_dates(link, overall, plan))
        result['hubs'].append(dict(target_npi=t, members=members, degree=degree, changes=changes,
                                   months=[months[i] for i in _repeat_months(changes, plan)],
                                   edges=[group[k] for k in sorted(group)]))
    result['counts'] = _counts(len(links), incomplete=len(invalid), excluded=excluded)
    for hub in result['hubs']:
        if invalid:
            hub['status'] = 'incomplete_scope'
        else:
            peers = [p for p in result['hubs'] if p['degree'] == hub['degree']
                     and set(hub['members']).isdisjoint(p['members'])]
            _compare_hub(hub, peers, plan)
        del hub['changes']
    if not invalid:
        result['status'] = 'descriptive' if result['hubs'] else 'unavailable'
    return result
