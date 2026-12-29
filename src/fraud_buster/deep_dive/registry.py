"""Pre-review evidence requests. Only the operator can supply a protected payload."""

import json
import os
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from fraud_buster.cases.records import Scope, Strict
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.playbook.followup import reconcile

START, END = '2022-06-01', '2023-02-28'
MAX_RECORDS = 512
MAX_BYTES = 8 * 1024**2
Question = Literal['identifiers', 'volume']
Handle = Annotated[str, Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9._-]*$', max_length=128)]
Digest = Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]
Description = Annotated[str, Field(pattern=r"^[\w .,'()&-]+$", max_length=240)]
ITEMS = {
    'identifiers': (
        'Identify the source custodian and contributing programs. Request submission versions, '
        'layouts, conversion logs, validation errors, rejected records, correction history and '
        'publication filters. Include counts and processing dates at each handoff.'
    ),
    'volume': (
        'Request protected claim histories, remittance decisions, units and applicable rules. '
        'Check staffing, enrollment, schedules and dated clinical documentation in the source system.'
    ),
}


class _Metadata(Strict):
    classification: Literal['historical', 'synthetic']
    case_id: str
    question_id: Question
    source_type: Literal['handoff', 'claims', 'growth', 'notes', 'audit']
    finding_id: Handle
    source_record: Handle
    version: Handle
    supersedes: Handle | None = None
    custodian: Handle
    payer: Handle | None = None
    scope: Scope
    effective_start: str
    effective_end: str
    available_at: str
    outcome: Literal['unresolved', 'explained', 'data_defect', 'independently_supported'] | None = None

    @field_validator('available_at')
    @classmethod
    def timestamp(cls, value):
        when = datetime.fromisoformat(value)
        if when.utcoffset() is None:
            raise ValueError('Availability requires a time zone')
        return when.astimezone(UTC).isoformat()

    @model_validator(mode='after')
    def verify(self):
        if str(UUID(self.case_id)) != self.case_id or self.version == self.supersedes:
            raise ValueError('Invalid reference identity')
        if self.source_type != 'audit' and (self.question_id == 'identifiers') != (
            self.source_type == 'handoff'
        ):
            raise ValueError('Source does not address this question')
        if self.scope.program != 'Medicaid' or (
            self.classification == 'historical' and self.scope.cohort == 'fictional'
        ):
            raise ValueError('Invalid source scope')
        start, end = self.effective_start, self.effective_end
        if date.fromisoformat(start).isoformat() != start or date.fromisoformat(end).isoformat() != end:
            raise ValueError('Expected ISO dates')
        if start > end or end < START or start > END:
            raise ValueError('Evidence must overlap the service period')
        return self


class _Edition(_Metadata):
    payload_hash: Digest

    @property
    def authority(self):
        # The same linear correction and republication rules as dated follow-up.
        return self.case_id, self.source_type, self.custodian

    @property
    def evidence_id(self):
        return canonical_id('deep_dive_reference_v1', self.model_dump())


class Reference(_Metadata):
    """Server-side only. The payload is absent from repr, JSON and ordinary dumps."""

    payload: dict = Field(default_factory=dict, exclude=True, repr=False)

    @model_validator(mode='after')
    def verify_payload(self):
        if (
            self.payload.get('source_record', self.source_record) != self.source_record
            or self.payload.get('source_version', self.version) != self.version
            or self.payload.get('classification', self.classification) != self.classification
        ):
            raise ValueError('Protected source identity differs from approval metadata')
        return self

    def edition(self):
        # Metadata already pins the source handle. A publisher may reissue the
        # same material under a different handle without adding a second finding.
        contents = {k: v for k, v in self.payload.items() if k != 'source_record'}
        return _Edition(**self.model_dump(), payload_hash=canonical_id('deep_dive_payload_v1', contents))


class _Catalog(Strict):
    contract_version: Literal[1]
    records: list[Reference] = Field(max_length=MAX_RECORDS)


def _unique(items):
    record = dict(items)
    if len(record) != len(items):
        raise ValueError('Duplicate registry field')
    return record


def approved(settings, person, case_id, classification, now: datetime) -> dict[str, Reference]:
    """Reload the operator's private file and filter before returning even an opaque key."""
    path = settings.get('deep_dive_file') or os.environ.get('FRAUD_BUSTER_DEEP_DIVE_FILE')
    if not path:
        return {}
    try:
        path = Path(path)
        if not path.is_absolute() or not path.is_file():
            return {}
        with path.open('rb') as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return {}
        catalog = _Catalog.model_validate(json.loads(raw, object_pairs_hook=_unique))
        result = {}
        for item in catalog.records:
            if (
                item.case_id != case_id
                or item.classification != classification
                or datetime.fromisoformat(item.available_at) > now
            ):
                continue
            try:
                person.require_scope(item.scope.model_dump())
            except Forbidden:
                continue
            result[item.edition().evidence_id] = item
        return result
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        return {}


def draft_requests(owner: str, due_date: str | None = None) -> list[dict]:
    """The enclosing case owns these two requests. Creating one has no external effect."""
    return [
        dict(
            question_id=q,
            program='Medicaid',
            custodian=None,
            payer=None,
            service_start=START,
            service_end=END,
            records=items,
            owner=owner,
            due_date=due_date,
            access_basis=None,
            status='draft',
            reason=None,
            next_step=None,
            history=[],
            conflict=False,
        )
        for q, items in ITEMS.items()
    ]


class _Change(Strict):
    question_id: Question
    status: Literal['draft', 'requested', 'blocked', 'unavailable', 'received', 'resolved']
    custodian: Handle | None = None
    owner: str | None = Field(default=None, max_length=256, pattern=r'^[\w .@|+_-]+$')
    due_date: str | None = None
    access_basis: Description | None = None
    reason: Description | None = None
    next_step: Description | None = None
    evidence_id: Digest | None = None

    @model_validator(mode='after')
    def validate_change(self):
        if any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError('Cannot clear request metadata')
        if self.due_date and date.fromisoformat(self.due_date).isoformat() != self.due_date:
            raise ValueError('Invalid due date')
        if (self.status == 'received') != bool(self.evidence_id):
            raise ValueError('Receipts require an approved reference')
        return self


def _edition(entry):
    fields = {k: v for k, v in entry.items() if k not in ('evidence_id', 'received_at')}
    try:
        edition = _Edition.model_validate(fields)
        if edition.evidence_id == entry['evidence_id']:
            return edition
    except (KeyError, ValueError, OverflowError):
        pass
    raise IntegrityFailure('Evidence history is inconsistent')


def require_scopes(person, requests):
    """Check superseded editions too, before any read, mutation, review or export."""
    for request in requests:
        for entry in request['history']:
            edition = _edition(entry)
            if edition.question_id != request['question_id']:
                raise IntegrityFailure('Evidence is linked to the wrong question')
            person.require_scope(edition.scope.model_dump())


def current_history(request):
    return list({entry['finding_id']: entry for entry in request['history']}.values())


_FLOW = {
    'draft': {'draft', 'requested', 'blocked', 'unavailable', 'received'},
    'requested': {'requested', 'blocked', 'unavailable', 'received'},
    'blocked': {'blocked', 'requested', 'unavailable', 'received'},
    'unavailable': {'unavailable', 'requested', 'blocked', 'received'},
    'received': {'received', 'resolved'},
    'resolved': {'received'},
}


def update_request(requests, change, catalog, now: datetime) -> list[dict]:
    """Apply to a case under its lock. A receipt never changes a question disposition."""
    try:
        edit = _Change.model_validate(change)
    except ValueError:
        raise ValueError('Invalid request fields or evidence reference') from None
    old = next(r for r in requests if r['question_id'] == edit.question_id)
    if edit.status not in _FLOW[old['status']]:
        raise ValueError('Invalid evidence request transition')
    record = (
        old | dict(reason=None, next_step=None) | edit.model_dump(exclude_unset=True, exclude={'evidence_id'})
    )
    if edit.status in ('blocked', 'unavailable') and not (edit.reason and record['owner'] and edit.next_step):
        raise ValueError('Record the reason, responsible owner and next step')
    if edit.status == 'requested' and not all(
        record[k] for k in ('custodian', 'access_basis', 'owner', 'due_date')
    ):
        raise ValueError('An external request needs a custodian, access basis, owner and due date')
    if edit.status == 'resolved' and (record['conflict'] or not edit.reason):
        raise ValueError('A request needs a rationale and no conflicting responses to be resolved')
    if edit.status == 'received':
        source = catalog.get(edit.evidence_id)
        if (
            not source
            or source.question_id != edit.question_id
            or datetime.fromisoformat(source.available_at) > now
            or source.edition().evidence_id != edit.evidence_id
        ):
            raise Forbidden('An approved reference for this question is required')
        if not record['access_basis']:
            raise ValueError('A receipt requires an access basis')
        history = [{'finding': _edition(entry)} for r in requests for entry in r['history']]
        edition = source.edition()
        if not reconcile(history, edition):
            return requests
        if len(history) >= MAX_RECORDS:
            raise ValueError('Evidence history reached its limit')
        receipt = edition.model_dump() | dict(
            evidence_id=edit.evidence_id, received_at=now.astimezone(UTC).isoformat()
        )
        record['history'] = [*old['history'], receipt]
        active = current_history(record)
        payers = {item['payer'] for item in active if item['payer']}
        record['payer'] = next(iter(payers)) if len(payers) == 1 else None
        record['custodian'] = record['custodian'] or source.custodian
        record['conflict'] = len({item['outcome'] for item in active if item['outcome']}) > 1
    return [record if item is old else item for item in requests]
