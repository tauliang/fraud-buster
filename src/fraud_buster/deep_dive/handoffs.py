"""Trace servicing ID coverage from operator-approved, aligned aggregate counts."""

from datetime import date
from statistics import median
from typing import Annotated, Literal

from pydantic import Field, model_validator

from fraud_buster.cases.records import Strict
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive.registry import Handle
from fraud_buster.deep_dive.source import COUNTS

MONTHS = ('2022-06', '2022-07', '2022-08', '2022-09', '2022-10', '2022-11', '2022-12', '2023-01', '2023-02')
STAGES = ('submission', 'conversion', 'publication')
FIELDS = ('lines', 'usable', 'missing', 'invalid', 'unmatched', 'withheld')
Count = Annotated[int, Field(ge=0, le=10**9)]


class _Counts(Strict):
    lines: Count
    usable: Count

    @model_validator(mode='after')
    def denominator(self):
        if self.usable > self.lines:
            raise ValueError('Usable IDs exceed the line count')
        return self


class _Stage(_Counts):
    record: Handle
    processed_on: str | None
    population: Handle
    missing: Count
    invalid: Count
    unmatched: Count
    withheld: Count

    @model_validator(mode='after')
    def reconcile(self):
        if self.usable + self.missing + self.invalid != self.lines:
            raise ValueError('ID counts must partition the observed lines')
        return self


class _Path(Strict):
    submission: _Stage | None = None
    conversion: _Stage | None = None
    publication: _Stage | None = None
    replay: _Stage | None = None

    @model_validator(mode='after')
    def compare(self):
        a, b = self.publication, self.replay
        if b and (
            not a
            or b.record == a.record
            or (b.population, b.lines, b.unmatched, b.withheld)
            != (a.population, a.lines, a.unmatched, a.withheld)
        ):
            raise ValueError('Replay needs a distinct record for the same published population')
        return self


class _Route(Strict):
    program: Handle
    payer: Handle
    system: Handle

    @property
    def key(self):
        return self.program, self.payer, self.system


class _Contributor(_Route):
    months: dict[str, _Path]

    @model_validator(mode='after')
    def chronology(self):
        for month, path in self.months.items():
            if month not in MONTHS:
                raise ValueError('Outside the service period')
            earliest = month + '-01'
            for stage in (*STAGES, 'replay'):
                row = getattr(path, stage)
                if row and row.processed_on:
                    day = row.processed_on
                    if date.fromisoformat(day).isoformat() != day or day < earliest:
                        raise ValueError('Invalid processing date or sequence')
                    earliest = day
        return self


class _Peer(_Route):
    biller: Handle
    months: dict[str, _Counts]


class _Trace(Strict):
    contract_version: int = Field(ge=1, le=1)
    classification: Literal['historical', 'synthetic']
    source_record: Handle
    source_version: Handle
    mapping_version: Handle
    replay_version: Handle | None = None
    target: Handle
    contributors: list[_Contributor] = Field(min_length=1, max_length=64)
    peers: list[_Peer] = Field(max_length=10000)

    @model_validator(mode='after')
    def provenance(self):
        if len({(c.program, c.payer) for c in self.contributors}) != len(self.contributors):
            raise ValueError('One contributor per program and payer')
        if len({p.biller for p in self.peers}) != len(self.peers):
            raise ValueError('One history per comparison biller')
        has_replay = any(row.replay for c in self.contributors for row in c.months.values())
        if self.replay_version == self.mapping_version or has_replay != bool(self.replay_version):
            raise ValueError('A corrected mapping requires its own version and counts')
        return self


def _comparison(trace):
    routes = {c.key for c in trace.contributors}
    eligible = matching = incomplete = excluded = 0
    for peer in trace.peers:
        if peer.key not in routes or peer.biller == trace.target:
            excluded += 1
        elif not all(m in peer.months and peer.months[m].lines for m in MONTHS):
            incomplete += 1
        else:
            eligible += 1
            if all(
                peer.months[m].usable == (peer.months[m].lines if i < 6 else 0) for i, m in enumerate(MONTHS)
            ):
                matching += 1
    return dict(
        eligible=eligible,
        matching=matching,
        incomplete=incomplete,
        excluded=excluded,
        limitation=None if eligible else 'No other biller has a complete comparable history.',
    )


def _loss(month, source, path):
    """Never bridge a missing log or assume equal counts alone identify the same lines."""
    prior = None
    for i, stage in enumerate(STAGES):
        row = getattr(path, stage)
        if row and not (row.unmatched or row.withheld):
            if i == 0:
                lost = row.lines - row.usable
            elif (
                prior
                and not (prior.unmatched or prior.withheld)
                and (prior.population, prior.lines) == (row.population, row.lines)
            ):
                lost = prior.usable - row.usable
            else:
                lost = 0
            if lost > 0:
                return dict(
                    month=month,
                    program=source.program,
                    payer=source.payer,
                    stage=stage,
                    from_stage=STAGES[i - 1] if prior else None,
                    lost=lost,
                    before_record=prior.record if prior else None,
                    after_record=row.record,
                )
        prior = row
    return None


def _combine(contributors, stage):
    if any(item[stage] is None for item in contributors):
        return None
    return {key: sum(item[stage][key] for item in contributors) for key in FIELDS}


def _monthly(sources, month, released):
    contributors = []
    for source in sources:
        path = source.months.get(month, _Path())
        # Do not expose the operator's private population tokens or peer identifiers.
        rows = {name: row.model_dump(exclude={'population'}) if row else None for name, row in path}
        contributors.append(
            dict(
                program=source.program,
                payer=source.payer,
                system=source.system,
                loss=_loss(month, source, path),
                **rows,
            )
        )
    published = _combine(contributors, 'publication')
    return dict(
        month=month,
        released_lines=released,
        publication=published,
        replay=_combine(contributors, 'replay'),
        line_difference=published['lines'] - released if published else None,
        contributors=contributors,
    )


def _surge(months, key):
    if any(m[key] is None for m in months[6:]):
        return dict(lines=None, usable=None)
    return {field: sum(m[key][field] for m in months[6:]) for field in ('lines', 'usable')}


def trace_handoffs(payload: dict, evidence_id: str, previous: dict | None = None) -> dict:
    """Analyze one approved edition without changing the question or any previous result."""
    try:
        trace = _Trace.model_validate(payload)
    except ValueError:
        raise ValueError('Check handoff schema, counts, processing dates and mapping versions') from None
    sources = sorted(trace.contributors, key=lambda source: source.key)
    original = canonical_id(
        'handoff_original_v1',
        dict(
            classification=trace.classification,
            mapping=trace.mapping_version,
            target=trace.target,
            sources=[c.model_dump(exclude={'months': {'__all__': {'replay'}}}) for c in sources],
        ),
    )
    if previous:
        if previous['evidence_id'] == evidence_id:
            return previous
        if (
            not trace.replay_version
            or previous['original_hash'] != original
            or previous['source_version'] == trace.source_version
            or previous['replay_version'] == trace.replay_version
        ):
            raise ValueError('Supply a new mapping edition and preserve the original handoff records')

    months = [_monthly(sources, month, lines) for month, lines in zip(MONTHS, COUNTS, strict=True)]
    losses = [c['loss'] for m in months for c in m['contributors'] if c['loss']]
    first_loss = min(losses, key=lambda loss: (loss['month'], STAGES.index(loss['stage'])), default=None)
    before = _surge(months, 'publication')
    after = _surge(months, 'replay') if trace.replay_version else None
    restored = change = increase = None
    if after and after['lines'] is not None:
        restored = after['usable'] - before['usable']
        change = after['lines'] - before['lines']
    current = 'replay' if after else 'publication'
    if all(m[current] and m['line_difference'] == 0 for m in months):
        baseline = median(m[current]['lines'] for m in months[:6])
        increase = (after or before)['lines'] / 3 - baseline
    return dict(
        evidence_id=evidence_id,
        prior_evidence_id=previous['evidence_id'] if previous else None,
        classification=trace.classification,
        source_record=trace.source_record,
        source_version=trace.source_version,
        mapping_version=trace.mapping_version,
        replay_version=trace.replay_version,
        original_hash=original,
        months=months,
        first_loss=first_loss,
        comparison=_comparison(trace),
        before=before,
        after=after,
        restored_ids=restored,
        line_change=change,
        residual_lines=(after or before)['lines'],
        monthly_increase=increase,
    )
