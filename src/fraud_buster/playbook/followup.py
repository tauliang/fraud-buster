"""Dated independent findings. A separate projection never feeds the frozen study."""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from fraud_buster.cases.records import Scope, Strict
from fraud_buster.contracts.errors import IdempotencyConflict

Key = Annotated[str, Field(max_length=128, pattern=r'^[A-Za-z0-9][A-Za-z0-9._:-]*$')]
OUTCOMES = ('pending', 'unresolved', 'explained', 'data_defect', 'independently_supported')


class Finding(Strict):
    """Operator-verified metadata only. Never accept these fields from an API caller."""

    classification: Literal['synthetic', 'investigator']
    case_id: Key
    round_id: Key
    question_id: Key
    authority: Literal['payer', 'independent_audit']
    finding_id: Key
    source_record: Key
    version: Key
    supersedes: Key | None = None
    effective_start: str
    effective_end: str
    available_at: str
    scope: Scope
    outcome: Literal['unresolved', 'explained', 'data_defect', 'independently_supported']

    @field_validator('available_at')
    @classmethod
    def timestamp(cls, value):
        when = datetime.fromisoformat(value)
        if when.utcoffset() is None:
            raise ValueError('Availability requires an explicit time zone')
        return when.astimezone(UTC).isoformat()

    @model_validator(mode='after')
    def validate_basis(self):
        for key in (self.case_id, self.round_id):
            if str(UUID(key)) != key:
                raise ValueError('Canonical UUID required')
        if self.supersedes == self.version:
            raise ValueError('Cannot supersede the same version')
        start, end = date.fromisoformat(self.effective_start), date.fromisoformat(self.effective_end)
        if end < start or start.isoformat() != self.effective_start or end.isoformat() != self.effective_end:
            raise ValueError('Invalid effective period')
        return self


def reconcile(history, candidate):
    """Accept a new finding or a linear correction. Retrying any edition is safe."""
    same = []
    for event in history:
        prior = event['finding']
        if prior.classification != candidate.classification:
            raise IdempotencyConflict('Cannot mix investigator and synthetic records')
        if prior.finding_id == candidate.finding_id:
            if prior.version == candidate.version:
                # Two publications of the same finding have a single canonical origin.
                if prior.model_copy(update={'source_record': candidate.source_record}) == candidate:
                    return False
                raise IdempotencyConflict('A changed finding requires a new version')
            same.append(prior)
        if prior.finding_id != candidate.finding_id and prior.source_record == candidate.source_record:
            raise IdempotencyConflict('Source record already linked')
    if same:
        last = same[-1]
        if (
            candidate.supersedes != last.version
            or last.authority != candidate.authority
            or last.question_id != candidate.question_id
            or last.available_at > candidate.available_at
        ):
            raise IdempotencyConflict('Correction must supersede the latest matching finding')
    elif candidate.supersedes is not None:
        raise IdempotencyConflict('Original finding unavailable')
    return True


def visible(event):
    item = event['finding'].model_dump(exclude={'scope'})
    return item | dict(received_at=event['received_at'].astimezone(UTC).isoformat(), actor=event['actor'])


def checkpoint(questions, history, decision_at, now, days=None):
    """Cut off BOTH public availability and actual receipt, inclusively."""
    due = decision_at + timedelta(days=days) if days else None
    cutoff = min(due, now) if due else now
    current = {key: {} for key in questions}
    for event in history:
        finding = event['finding']
        if event['received_at'] <= cutoff and datetime.fromisoformat(finding.available_at) <= cutoff:
            current[finding.question_id][finding.finding_id] = event
    counts = dict.fromkeys(OUTCOMES, 0)
    items = []
    for key, question in questions.items():
        sources = [visible(e) for e in current[key].values()]
        conclusions = {s['outcome'] for s in sources}
        conflict = len(conclusions) > 1
        outcome = 'unresolved' if conflict else next(iter(conclusions), 'pending')
        counts[outcome] += 1
        items.append(
            dict(question_id=key, question=question, outcome=outcome, conflict=conflict, sources=sources)
        )
    if due and now < due:
        status = 'pending'
    elif counts['pending'] or counts['unresolved']:
        status = 'due' if due else 'open'
    else:
        status = 'completed'
    return dict(
        days=days,
        due_at=due.isoformat() if due else None,
        cutoff=cutoff.isoformat(),
        status=status,
        counts=counts,
        denominator=len(items),
        missing_evidence=counts['pending'],
        items=items,
    )
