"""Compare submitted lines, final paid services and dated alternative explanations."""

from collections import defaultdict
from statistics import median
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.deep_dive.payments import (
    MONTHS, Contract, Day, LineId, Token, _totals, reconstruct, validate,
)


Factor = Literal['staffing', 'patients', 'clinics', 'enrollment', 'consolidation',
                 'software', 'policy', 'bundling', 'modifiers']
EXPANSION = {'staffing', 'patients', 'clinics', 'enrollment', 'consolidation'}
REPORTING = {'software', 'policy', 'bundling', 'modifiers'}


class Observation(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    factor: Factor
    status: Literal['supported', 'contradicted', 'unchanged', 'unavailable']
    effective_start: Day
    effective_end: Day
    citation: Token | None
    line_ids: list[LineId] = Field(default_factory=list)


class Growth(Contract):
    claims_version: Token
    linked_recipients: bool
    linked_clinicians: bool
    observations: list[Observation]


def _evidence(growth, paid):
    linked = {d.line.line_id: d.line.service_date for d in paid}
    alternatives = []
    observed = set()
    for item in growth.observations:
        if (item.effective_start > item.effective_end or item.effective_end < '2022-06-01'
                or item.effective_start > '2023-02-28'):
            raise ValueError('Check evidence dates against the service period')
        if (item.status == 'unavailable') != (item.citation is None):
            raise ValueError('Cite dated evidence for each observed change or absence of change')
        if item.line_ids and (item.status != 'supported' or item.factor not in EXPANSION):
            raise ValueError('Only supported expansion can attribute additional paid units')
        if any(k not in linked or not item.effective_start <= linked[k] <= item.effective_end
               for k in item.line_ids):
            raise ValueError('Expansion attribution needs paid lines in the effective period')
        observed.add(item.factor)
        alternatives.append(item.model_dump(exclude={'line_ids'}) | dict(linked_lines=len(set(item.line_ids))))
    for factor in get_args(Factor):
        if factor not in observed:
            alternatives.append(dict(factor=factor, status='unavailable', citation=None, linked_lines=0))
    return alternatives


def _supported(facts, day):
    opinions = defaultdict(set)
    for item in facts:
        if item.effective_start <= day <= item.effective_end and item.status != 'unavailable':
            opinions[item.factor].add(item.status)
    return {factor for factor, statuses in opinions.items() if statuses == {'supported'}}


def _service(line, growth):
    # Never merge local patient/clinician keys across scopes without trusted linkage.
    scope = () if growth.linked_recipients and growth.linked_clinicians else line.scope[:2]
    return (scope, line.patient_key, line.service_date, line.code, tuple(sorted(line.modifiers)),
            line.clinician_key, line.servicing_role)


def _duplicates(decisions, growth):
    groups = defaultdict(list)
    for d in decisions:
        if (d.line.clinician_key and d.line.servicing_role == 'rendering'
                and d.status in ('paid', 'denied', 'voided', 'reversed')):
            groups[_service(d.line, growth), d.line.units].append(d)
    candidates = []
    counts = defaultdict(lambda: defaultdict(int))
    for items in groups.values():
        paid = [d.line for d in items if d.status == 'paid']
        if not paid:
            continue
        month = counts[paid[0].service_date[:7]]
        month['repeat_submissions'] += len(items) - len(paid)
        if len(paid) < 2:
            continue
        encounters = defaultdict(list)
        for row in paid:
            encounters[row.encounter_key].append(row)
        if None in encounters:
            # An unidentified service may match any of the other paid roots.
            groups_to_check = [paid]
        else:
            month['distinct_same_day'] += len(encounters) if len(encounters) > 1 else 0
            groups_to_check = encounters.values()
        for group in groups_to_check:
            if len(group) < 2:
                continue
            change = _supported(growth.observations, group[0].service_date)
            if (group[0].encounter_key and len({r.encounter_key for r in group}) == 1
                    and len({r.local_key[:3] for r in group}) == 1 and 'bundling' in change):
                month['bundled_lines'] += len(group)
                continue
            candidates.append(dict(
                line_ids=sorted(r.line_id for r in group), action='review',
                reason='Separate paid roots match on recipient, date, code, modifiers, clinician and units.',
                could_disprove='Check separate encounter times, split-line rules or a later payer reversal.',
            ))
    return candidates, counts


def _month(month, claims, decisions, growth, counts):
    scopes = [c for c in claims.coverage if c.month == month]
    rows = [d for d in decisions if d.line.service_date[:7] == month]
    totals = _totals(rows, scopes)
    complete = totals['complete'] and not (totals['unmatched_lines'] or totals['unresolved_lines'])
    paid = [d for d in rows if d.status == 'paid']
    known = [d for d in paid if d.line.clinician_key and d.line.servicing_role == 'rendering']
    comparable = len(scopes) <= 1 or (growth.linked_recipients and growth.linked_clinicians)
    services = {(_service(d.line, growth), d.line.encounter_key or d.line.line_id) for d in paid}
    return dict(
        month=month, period='baseline' if month in MONTHS[:6] else 'surge',
        payers=[dict(program=c.program, payer=c.payer, complete=c.complete) for c in scopes],
        complete=complete, published_lines=claims.published[month],
        submitted_lines=totals['submitted_lines'] if totals['complete'] else None,
        paid_lines=len(paid) if complete else None,
        covered_units=totals['covered_units'] if complete else None,
        distinct_service_dates=totals['distinct_service_dates'] if complete else None,
        net_paid_cents=totals['net_paid_cents'],
        recipients=(len({d.line.patient_key for d in paid})
                    if complete and (growth.linked_recipients or len(scopes) == 1) else None),
        clinician_known_lines=len(known), clinician_denominator=len(paid),
        clinician_count=(len({d.line.clinician_key for d in known})
                         if complete and (growth.linked_clinicians or len(scopes) == 1) else None),
        standardized_lines=len(services) if complete and comparable and len(known) == len(paid) else None,
        modified_lines=sum(bool(d.line.modifiers) for d in paid) if complete else None,
        replacement_chains=sum(d.submissions > 1 for d in rows),
        repeated_submissions=counts['repeat_submissions'], distinct_same_day=counts['distinct_same_day'],
        bundled_lines=counts['bundled_lines'], duplicate_check_unknown=len(paid) - len(known),
    )


def _baseline(months):
    result = dict(months=6)
    for key in ('paid_lines', 'standardized_lines', 'covered_units', 'distinct_service_dates', 'recipients'):
        values = [m[key] for m in months[:6]]
        result[key] = median(values) if None not in values else None
    return result


def _explain(row, baseline, paid, growth, flagged, baseline_modifiers):
    selected = [d for d in paid if d.line.service_date[:7] == row['month']]
    modifiers = {tuple(sorted(d.line.modifiers)) for d in selected}
    row['modifier_mix_changed'] = (modifiers != baseline_modifiers
                                   if row['complete'] and baseline['paid_lines'] is not None else None)
    row.update(explanation='insufficient_evidence', residual_increase_units=None, linked_expansion_units=0)
    if baseline['covered_units'] is None or row['covered_units'] is None:
        return
    delta = row['covered_units'] - baseline['covered_units']
    dates = {d.line.service_date for d in selected}
    supported = {day: _supported(growth.observations, day) for day in dates}
    attributed = defaultdict(set)
    for item in growth.observations:
        for key in item.line_ids:
            attributed[key].add(item.factor)
    linked = sum(d.units for d in selected if d.line.line_id not in flagged
                 and attributed[d.line.line_id] & supported[d.line.service_date])
    row.update(linked_expansion_units=linked, residual_increase_units=max(0, delta - linked))
    if delta > 0:
        row['explanation'] = 'expansion_supported' if linked >= delta else 'unexplained_growth'
    elif row['paid_lines'] > baseline['paid_lines'] and delta == 0:
        stable = all(row[key] is not None and row[key] == baseline[key]
                     for key in ('standardized_lines', 'distinct_service_dates', 'recipients'))
        confirmed = (stable and all(facts & REPORTING for facts in supported.values())
                     and not any(d.line.line_id in flagged for d in selected))
        row['explanation'] = 'line_splitting_supported' if confirmed else 'possible_line_splitting'
    else:
        row['explanation'] = 'no_unit_increase'


def study(batch, evidence):
    """Protected context shared with sampling. Only the third return value may leave it."""
    claims, decisions, identity = reconstruct(batch)
    growth = validate(Growth, evidence)
    if growth.claims_version != claims.source_version:
        raise ValueError('Growth evidence must address the current claims version')
    paid = [d for d in decisions if d.status == 'paid']
    alternatives = _evidence(growth, paid)
    duplicates, counts = _duplicates(decisions, growth)
    flagged = {k for group in duplicates for k in group['line_ids']}
    months = [_month(m, claims, decisions, growth, counts[m]) for m in MONTHS]
    baseline = _baseline(months)
    modifiers = {tuple(sorted(d.line.modifiers)) for d in paid if d.line.service_date[:7] in MONTHS[:6]}
    for row in months[6:]:
        _explain(row, baseline, paid, growth, flagged, modifiers)
    result = dict(source_version=growth.source_version, claims_version=claims.source_version,
                  reconciliation_id=identity, months=months, baseline=baseline,
                  alternatives=alternatives, duplicates=duplicates)
    return claims, paid, result


def analyze(batch: dict | None, evidence: dict | None) -> dict:
    if batch is None:
        return dict(status='claims_unavailable', months=[], alternatives=[], duplicates=[])
    return study(batch, evidence)[2]
