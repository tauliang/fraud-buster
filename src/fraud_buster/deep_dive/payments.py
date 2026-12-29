"""Reconstruct protected payer ledgers locally. Only reconcile() is a safe projection."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from fraud_buster.contracts.identity import canonical_id


MONTHS = ('2022-06', '2022-07', '2022-08', '2022-09', '2022-10', '2022-11',
          '2022-12', '2023-01', '2023-02')
Token = Annotated[str, Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$')]
LineId = Annotated[str, Field(pattern=r'^ln_[a-f0-9]{12,64}$')]
Units = Annotated[int, Field(ge=0, le=100_000)]
Cents = Annotated[int, Field(ge=0, le=10**10)]


def _day(value):
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError('Expected ISO calendar date')
    return value


Day = Annotated[str, AfterValidator(_day)]


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid', hide_input_in_errors=True)
    contract_version: int = Field(ge=1, le=1)
    source_record: Token
    source_version: Token


def validate(model, data):
    """Do not echo payloads, user-controlled field names or paths on contract errors."""
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        issue = exc.errors(include_input=False, include_url=False)[0]
        # Report positions, but only return field names declared by the schema.
        positions = [str(item) for item in issue['loc'] if isinstance(item, int)]
        location = ' row ' + '/'.join(positions) if positions else ''
        field = issue['loc'][-1] if issue['loc'] else None
        schema = model.model_json_schema()
        models = [schema, *schema.get('$defs', {}).values()]
        if not any(field in m.get('properties', {}) for m in models):
            field = 'schema'
        message = f"Check {model.__name__}{location} {field} ({issue['type']})"
    raise ValueError(message)


class Coverage(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    program: Token
    payer: Token
    month: str
    complete: bool
    policy_version: Token | None

    @property
    def key(self):
        return self.program, self.payer, self.month


class Event(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    event_id: Token
    previous: Token | None
    sequence: int = Field(gt=0)
    decided_on: Day
    kind: Literal['submitted', 'paid', 'denied', 'corrected', 'replaced', 'voided', 'reversed']
    amount_cents: Cents
    covered_units: Units


class Line(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    line_id: LineId
    program: Token
    payer: Token
    biller_key: Token
    patient_key: Token
    claim_key: Token
    line_key: Token
    service_date: Day
    clinician_key: Token | None
    servicing_role: Literal['rendering', 'supervising', 'unknown']
    encounter_key: Token | None
    cross_payer_match: Token | None
    code: Literal['97530']
    modifiers: list[Annotated[str, Field(pattern=r'^[0-9A-Z]{2}$')]] = Field(max_length=4)
    units: int = Field(gt=0, le=100_000)
    release: Literal['included', 'filtered', 'withheld', 'unlinked']
    events: list[Event] = Field(min_length=1)

    @property
    def scope(self):
        return self.program, self.payer, self.service_date[:7]

    @property
    def local_key(self):
        return self.program, self.payer, self.claim_key, self.line_key


class Claims(Contract):
    as_of: Day
    biller_key: Token
    currency: Literal['USD']
    published: dict[str, Annotated[int, Field(ge=0)] | None]
    coverage: list[Coverage] = Field(min_length=1)
    lines: list[Line]


@dataclass(frozen=True)
class Decision:
    line: Line  # stays in the protected process
    status: str
    submissions: int
    units: int | None
    net: int | None
    reversed_cents: int | None
    reason: str | None

    def minimized(self):
        return dict(line_id=self.line.line_id, month=self.line.service_date[:7], status=self.status,
                    submissions=self.submissions, units=self.units, net_paid_cents=self.net,
                    adjustment_cents=-self.reversed_cents if self.reversed_cents is not None else None,
                    reason=self.reason)


def _decide(line, coverage, conflict):
    events = line.events
    submissions = sum(e.kind in ('submitted', 'corrected', 'replaced') for e in events)

    def unknown(reason, status='unresolved'):
        return Decision(line, status, submissions, None, None, None, reason)

    if conflict:
        return unknown(conflict)
    if events[0].kind != 'submitted':
        return unknown('missing_original', 'unmatched')
    balance = reversed_cents = units = 0
    status = previous = None
    for index, event in enumerate(events, start=1):
        kind, cents = event.kind, event.amount_cents
        if (event.sequence != index or event.previous != previous
                or (index > 1 and event.decided_on < events[index - 2].decided_on)):
            return unknown('broken_lineage')
        previous = event.event_id
        if event.covered_units > line.units:
            return unknown('incompatible_units')
        if kind in ('submitted', 'denied', 'voided') and (cents or event.covered_units):
            return unknown('nonzero_inactive_line')
        if kind == 'submitted':
            if status is not None:
                return unknown('repeated_original')
            status = 'pending'
        elif kind == 'reversed':
            if not 0 < cents <= balance or event.covered_units > units:
                return unknown('unmatched_reversal')
            balance -= cents
            reversed_cents += cents
            status = 'paid' if balance else 'reversed'
        elif kind in ('denied', 'voided'):
            if kind == 'denied' and status != 'pending':
                return unknown('conflicting_decision')
            reversed_cents += balance
            balance, status = 0, kind
        else:
            if kind == 'paid' and status != 'pending':
                return unknown('multiple_payments')
            # Corrected and replacement events carry the new total, never a delta.
            reversed_cents += balance
            balance, status = cents, 'paid'
        units = event.covered_units
        if bool(balance) != bool(units):
            return unknown('payment_unit_mismatch')
    if status == 'pending':
        return unknown('awaiting_decision')
    available = coverage.complete and coverage.policy_version is not None
    return Decision(line, status, submissions, units, balance if available else None,
                    reversed_cents if available else None, None if available else 'records_or_policy_missing')


def reconstruct(batch):
    """Internal protected result for volume and sampling. Never serialize Decisions."""
    claims = validate(Claims, batch)
    coverage = {item.key: item for item in claims.coverage}
    if len(coverage) != len(claims.coverage) or any(key[2] not in MONTHS for key in coverage):
        raise ValueError('Check payer-month coverage uniqueness and service period')
    if set(claims.published) != set(MONTHS):
        raise ValueError('Supply all nine published months, using null for unknown counts')

    roots, local_ids, conflicts = {}, {}, {}
    matches = defaultdict(set)
    for line in claims.lines:
        if (line.biller_key != claims.biller_key or line.scope not in coverage
                or len(set(line.modifiers)) != len(line.modifiers)):
            raise ValueError('Check biller, payer-month coverage and distinct modifiers')
        if any(not line.service_date <= e.decided_on <= claims.as_of for e in line.events):
            raise ValueError('Adjudication date must be between service date and source cutoff')
        key = line.line_id
        if local_ids.setdefault(line.local_key, key) != key:
            raise ValueError('Assign exactly one opaque ID to each program and payer line root')
        if key in roots:
            prior = roots[key]
            if prior.local_key != line.local_key:
                raise ValueError('Opaque line IDs must be unique across programs and payers')
            if prior.model_dump(exclude={'events'}) != line.model_dump(exclude={'events'}):
                conflicts[key] = 'conflicting_line_version'
            prior.events.extend(line.events)
        else:
            roots[key] = line
        if line.cross_payer_match:
            matches[line.cross_payer_match].add(key)

    for keys in matches.values():
        if len({roots[k].scope[:2] for k in keys}) > 1:
            conflicts.update(dict.fromkeys(keys, 'ambiguous_cross_payer_match'))

    # Keep conflicting editions in the fingerprint even when they cannot be priced.
    disputed = {
        key: canonical_id('97530_disputed_line_v1', line.model_dump())
        for key, line in roots.items() if key in conflicts
    }
    decisions = []
    for key, line in sorted(roots.items()):
        unique = {}
        for event in line.events:
            if unique.setdefault(event.event_id, event) != event:
                conflicts[key] = 'conflicting_event_version'
                disputed[key] = canonical_id('97530_disputed_line_v1', line.model_dump())
        line.events = sorted(unique.values(), key=lambda e: (e.sequence, e.event_id))
        decisions.append(_decide(line, coverage[line.scope], conflicts.get(key)))

    # Reordered feeds and exact replays describe the same ledger.
    claims.lines = [d.line for d in decisions]
    claims.coverage = sorted(coverage.values(), key=lambda c: c.key)
    identity = canonical_id('97530_claims_v1', dict(ledger=claims.model_dump(), disputed=disputed))
    return claims, decisions, identity


def _totals(rows, scopes):
    complete = bool(scopes) and all(c.complete for c in scopes)
    measurable = complete and all(c.policy_version for c in scopes) and all(d.net is not None for d in rows)
    counts = Counter(d.status for d in rows)
    paid = [d for d in rows if d.status == 'paid']
    return dict(
        complete=complete, submitted_lines=sum(d.submissions for d in rows),
        distinct_claims=len({d.line.local_key[:3] for d in rows}),
        distinct_service_dates=len({d.line.service_date for d in paid}),
        covered_units=sum(d.units for d in paid),
        paid_lines=len(paid), denied_lines=counts['denied'], voided_lines=counts['voided'],
        reversed_lines=counts['reversed'], unresolved_lines=counts['unresolved'],
        unmatched_lines=counts['unmatched'],
        net_paid_cents=sum(d.net for d in rows) if measurable else None,
        reversed_cents=sum(d.reversed_cents for d in rows) if measurable else None,
    )


def reconcile(batch: dict) -> dict:
    claims, decisions, identity = reconstruct(batch)
    groups = defaultdict(list)
    for decision in decisions:
        groups[decision.line.scope].append(decision)

    months = []
    for month in MONTHS:
        published = claims.published[month]
        scopes = [item for item in claims.coverage if item.month == month]
        rows = [d for item in scopes for d in groups[item.key]]
        filters = Counter(d.line.release for d in rows)
        totals = _totals(rows, scopes)
        gap = published - filters['included'] if published is not None and totals['complete'] else None
        months.append(dict(
            month=month, published_lines=published, published_gap=gap,
            release_counts={state: filters[state] for state in ('included', 'filtered', 'withheld', 'unlinked')},
            payers=[dict(program=c.program, payer=c.payer, policy_version=c.policy_version,
                         **_totals(groups[c.key], [c])) for c in scopes],
            **totals,
        ))
    return dict(contract_version=1, source_version=claims.source_version, as_of=claims.as_of,
                reconciliation_id=identity, months=months, lines=[d.minimized() for d in decisions])
