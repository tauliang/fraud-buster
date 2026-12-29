"""Freeze paid-service samples, then evaluate coded evidence in the protected system."""

from collections import Counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive.payments import Cents, Contract, Day, LineId, Token, reconstruct, validate
from fraud_buster.deep_dive.volume import study


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')


class Plan(_Strict):
    contract_version: int = Field(ge=1, le=1)
    sampled_on: Day
    seed: Token
    per_month: int = Field(gt=0, le=100_000)
    high_units: int = Field(gt=0, le=100_000)


def sample(batch: dict, evidence: dict, plan: dict) -> dict:
    """Draw without replacement. Targeted selection never changes the random draw."""
    settings = validate(Plan, plan)
    claims, paid, volume = study(batch, evidence)
    if settings.sampled_on < claims.as_of:
        raise ValueError('Sampling cannot precede the ledger cutoff')
    duplicates = {key for match in volume['duplicates'] for key in match['line_ids']}
    population = [d.line.line_id for d in paid]
    strata, selected = [], []
    for frame in volume['months']:
        month = frame['month']
        eligible = {d.line.line_id: d.line.units for d in paid if d.line.service_date[:7] == month}

        def rank(key):
            return canonical_id('97530_draw_v1', dict(seed=settings.seed, month=month, line_id=key))

        draws = set(sorted(eligible, key=rank)[:settings.per_month])
        targets = set()
        for key, units in eligible.items():
            reasons = []
            if key in duplicates:
                reasons.append('duplicate')
            if units >= settings.high_units:
                reasons.append('high_units')
            if reasons:
                targets.add(key)
            if key in draws or reasons:
                selected.append(dict(month=month, line_id=key, random=key in draws, targeted=reasons))
        strata.append(dict(
            month=month, period=frame['period'], complete=frame['complete'], eligible=len(eligible),
            requested=settings.per_month, drawn=len(draws), shortfall=settings.per_month - len(draws),
            targeted=len(targets), overlap=len(draws & targets),
        ))
    result = dict(
        plan=settings.model_dump(), claims_version=claims.source_version,
        growth_version=volume['source_version'], reconciliation_id=volume['reconciliation_id'],
        population_id=canonical_id('97530_population_v1', dict(paid=population)),
        eligible=len(population), strata=strata, selected=selected,
        inclusion='Final paid roots by service month. Target independent matches and high billed units.',
    )
    return result | dict(sample_id=canonical_id('97530_sample_v1', result))


def _verify(snapshot):
    basis = {k: v for k, v in snapshot.items() if k != 'sample_id'}
    if snapshot.get('sample_id') != canonical_id('97530_sample_v1', basis):
        raise ValueError('The frozen sample has changed')
    return {r['line_id']: r for r in snapshot['selected']}


class Treatment(_Strict):
    citation: Token
    recorded_on: Day
    service_date: Day
    clinician_key: Token
    minutes: int | None = Field(ge=0, le=1440)
    one_on_one: bool | None


class Encounter(_Strict):
    citation: Token
    recorded_on: Day
    service_date: Day
    clinician_key: Token
    status: Literal['attended', 'canceled', 'no_service', 'overlap']


class Checks(_Strict):
    citation: Token
    covering_clinician: Literal['verified', 'excluded', 'unavailable']
    corrected_date: Literal['verified', 'excluded', 'unavailable']
    resubmission: Literal['verified', 'excluded', 'unavailable']


class Rule(_Strict):
    citation: Token
    version: Token
    program: Token
    payer: Token
    code: Literal['97530']
    effective_start: Day
    effective_end: Day
    minimum_minutes: list[int] = Field(min_length=1, max_length=1440)
    one_on_one_required: bool
    authorization_required: bool
    required_modifiers: list[Token]
    allowed_modifiers: list[Token]


class Authorization(_Strict):
    citation: Token
    effective_start: Day
    effective_end: Day
    approved: bool


class Determination(_Strict):
    citation: Token
    decided_on: Day
    rule_version: Token
    allowable_cents: Cents


class Record(Contract):
    line_id: LineId
    claims_version: Token
    owner: Token
    next_action: Literal['obtain_note', 'review_units', 'verify_encounter', 'independent_review']
    treatment: Treatment | None
    encounters: list[Encounter]
    checks: Checks | None
    authorization: Authorization | None
    rules: list[Rule]
    determination: Determination | None


def _rule(record, line):
    active = []
    for rule in record.rules:
        thresholds = rule.minimum_minutes
        if (thresholds != sorted(set(thresholds)) or thresholds[0] < 1 or thresholds[-1] > 1440
                or rule.effective_start > rule.effective_end
                or not set(rule.required_modifiers) <= set(rule.allowed_modifiers)):
            raise ValueError('Check rule dates, modifiers and strictly increasing minute thresholds')
        if ((rule.program, rule.payer) == line.scope[:2]
                and rule.effective_start <= line.service_date <= rule.effective_end):
            active.append(rule)
    if len(active) > 1:
        raise ValueError('Resolve overlapping effective payer rules')
    return active[0] if active else None


def _care(record, decision, reasons):
    note, checks, line = record.treatment, record.checks, decision.line
    if not note:
        reasons.append('Treatment note unavailable')
        return 'unavailable'
    reasons.append('Dated treatment record supplied')
    if note.recorded_on < note.service_date:
        raise ValueError('Check treatment service and record dates')
    covered = checks and checks.covering_clinician == 'verified'
    corrected = checks and checks.corrected_date == 'verified'
    if (note.service_date != line.service_date or line.servicing_role != 'rendering'
            or (note.clinician_key != line.clinician_key and not covered)):
        reasons.append('Treatment date or rendering clinician needs verification')
        return 'inconclusive'

    attendance = False
    contrary = False
    overlap = False
    for event in record.encounters:
        if event.service_date != line.service_date:
            if corrected and event.status == 'canceled':
                reasons.append('Earlier cancellation reconciled to a corrected service date')
                continue
            raise ValueError('Encounter must address this service or a verified date correction')
        if event.clinician_key not in (line.clinician_key, note.clinician_key):
            raise ValueError('Check the clinician or covering clinician linkage')
        if event.status == 'attended' and event.clinician_key == note.clinician_key:
            attendance = True
            reasons.append('Independent attendance recorded')
        elif event.status == 'overlap':
            overlap = not (covered and event.clinician_key != note.clinician_key) or overlap
            reasons.append('Concurrent session recorded')
        elif event.status in ('canceled', 'no_service'):
            contrary = True
            reasons.append('Independent cancellation or nonattendance recorded')

    if covered:
        reasons.append('Covering clinician verified')
    if overlap or contrary:
        if (contrary and not overlap and not attendance and checks
                and checks.covering_clinician == checks.corrected_date == checks.resubmission == 'excluded'):
            return 'contradicted'
        reasons.append('Reconcile encounter, covering clinician, date and resubmission')
        return 'inconclusive'
    if not attendance:
        reasons.append('Attendance confirmation unavailable')
        return 'inconclusive'
    return 'supported'


def _units(record, decision, rule, reasons):
    note, line = record.treatment, decision.line
    if not rule:
        reasons.append('Effective payer rule unavailable')
        return 'unavailable'
    if not note or note.minutes is None:
        reasons.append('Documented minutes unavailable')
        return 'unavailable'
    rejected, missing = False, False
    if rule.one_on_one_required and note.one_on_one is not True:
        rejected = note.one_on_one is False
        missing = note.one_on_one is None
        reasons.append('Individual service requirement unconfirmed' if missing else 'Individual service contradicted')
    if not set(rule.required_modifiers) <= set(line.modifiers) <= set(rule.allowed_modifiers):
        rejected = True
        reasons.append('Modifiers conflict with the effective rule')
    if rule.authorization_required:
        auth = record.authorization
        if not auth or not auth.effective_start <= line.service_date <= auth.effective_end:
            missing = True
            reasons.append('Applicable authorization unavailable')
        elif not auth.approved:
            rejected = True
            reasons.append('Authorization denied')
    allowed = sum(note.minutes >= threshold for threshold in rule.minimum_minutes)
    if line.units > allowed:
        rejected = True
        reasons.append('Billed units exceed the dated rule for documented minutes')
    if rejected:
        checks = record.checks
        if (not checks or 'unavailable' in (checks.resubmission, checks.corrected_date, checks.covering_clinician)
                or (checks.resubmission == 'verified') != (decision.submissions > 1)):
            reasons.append('Check the covering clinician, corrected date and latest submission')
            return 'inconclusive'
        return 'contradicted'
    if missing:
        return 'unavailable'
    reasons.append('Documented units meet the effective rule')
    return 'supported'


def assess(batch: dict, sample: dict, record: dict) -> dict:
    """Evaluate one selected line. Citations resolve inside the registered notes edition."""
    selected = _verify(sample)
    item = validate(Record, record)
    claims, decisions, identity = reconstruct(batch)
    if item.claims_version != claims.source_version or identity != sample['reconciliation_id']:
        raise ValueError('Claims or evidence have changed since the draw')
    if item.line_id not in selected:
        raise ValueError('Clinical review must address a selected line')
    decision = next(d for d in decisions if d.line.line_id == item.line_id)
    line = decision.line
    rule = _rule(item, line)
    if item.authorization and item.authorization.effective_start > item.authorization.effective_end:
        raise ValueError('Check authorization dates')
    reasons = []
    care = _care(item, decision, reasons)
    units = _units(item, decision, rule, reasons)
    if care != 'supported' and units != 'unavailable':
        units = 'inconclusive'
    if care == 'unavailable':
        outcome = 'missing'
    elif 'contradicted' in (care, units):
        outcome = 'unsupported'
    elif 'inconclusive' in (care, units):
        outcome = 'disputed'
    elif units == 'unavailable':
        outcome = 'missing'
    else:
        outcome = 'supported'

    determination = item.determination
    if determination and (not rule or determination.rule_version != rule.version
                          or determination.decided_on < line.service_date):
        raise ValueError('Payer determination must cite the effective rule and follow service')
    sources = [item.treatment, *item.encounters, item.checks, item.authorization, rule, determination]
    citations = sorted({s.citation for s in sources if s})
    result = dict(
        line_id=item.line_id, sample_id=sample['sample_id'], source_version=item.source_version,
        owner=item.owner, next_action=item.next_action, care=care, units=units, outcome=outcome,
        rule_version=rule.version if rule else None, citations=citations, rationale=reasons,
        determination_ref=determination.citation if determination else None,
        allowable_cents=determination.allowable_cents if determination and decision.net is not None else None,
    )
    return result | dict(assessment_id=canonical_id('97530_assessment_v1', result))


def summarize(sample: dict, outcomes: list[dict]) -> dict:
    selected = _verify(sample)
    results = {}
    for item in outcomes:
        key = item['line_id']
        basis = {k: v for k, v in item.items() if k != 'assessment_id'}
        if item.get('assessment_id') != canonical_id('97530_assessment_v1', basis):
            raise ValueError('Clinical assessment has changed')
        if (item['sample_id'] != sample['sample_id'] or key not in selected
                or results.setdefault(key, item) != item):
            raise ValueError('Use one current outcome per selected line in this sample')

    def counts(keys):
        tally = Counter(results[key]['outcome'] for key in keys if key in results)
        return dict(selected=len(keys), examined=tally.total(), pending=len(keys) - tally.total(),
                    supported=tally['supported'], unsupported=tally['unsupported'],
                    disputed=tally['disputed'], missing=tally['missing'])

    random = {k for k, r in selected.items() if r['random']}
    targeted = {k for k, r in selected.items() if r['targeted']}
    return dict(random=counts(random), targeted=counts(targeted), unique=counts(random | targeted),
                overlap=len(random & targeted), scope='Reviewed lines only. No projection.')
