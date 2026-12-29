"""Bounded operational discovery with all-origin authorization inside SQL."""
from typing import Literal
from datetime import date
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator
from fraud_buster.api.auth import principal
from fraud_buster.api.cursors import encode, decode
from fraud_buster.contracts.errors import Forbidden
from fraud_buster.contracts.identity import canonical_id


class Filters(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    view: Literal['mine', 'unassigned', 'awaiting-review', 'first-pass'] | None = None
    state: Literal['open', 'triaged', 'in_review', 'ready_for_external_review', 'closed'] | None = None
    assignee: str | None = Field(default=None, min_length=1, max_length=256)
    priority: Literal['normal', 'low', 'high', 'urgent'] | None = None
    disposition: Literal['no_issue', 'data_defect', 'duplicate', 'insufficient_evidence', 'further_review', 'referred'] | None = None
    origin: Literal['oig'] | None = None
    oig_tag: str | None = Field(default=None, pattern=r'^O[0-9]{2,5}$')
    matched_role: Literal['billing', 'servicing'] | None = None
    billing_npi: str | None = Field(default=None, pattern=r'^[12][0-9]{9}$')
    code: str | None = Field(default=None, pattern=r'^[A-Z0-9]{1,10}$')
    end_month: str | None = Field(default=None, pattern=r'^\d{4}-(0[1-9]|1[0-2])$')

    @model_validator(mode='after')
    def compatible(self):
        if self.assignee is not None and (not self.assignee.strip() or self.view in {'mine', 'unassigned'}):
            raise ValueError('Assignee conflicts with view')
        if self.end_month is not None:
            date.fromisoformat(self.end_month+'-01')
        return self


class Related(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    signal_id: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')
    dossier_id: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')

    @model_validator(mode='after')
    def one_origin(self):
        if (self.signal_id is None) == (self.dossier_id is None):
            raise ValueError('Exactly one related origin is required')
        return self


def _page(connection, actor, filters, cursor, limit, secret, related=None, *, settings=None):
    person = principal(actor)
    person.require_action('read')
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Invalid worklist limit')
    scopes = sorted((s.model_dump() for s in person.data_scopes), key=lambda s: tuple(s.values()))
    binding = dict(actor=person.sub, scopes=canonical_id('case_scopes', dict(scopes=scopes)),
                   filters=canonical_id('case_filters', dict(filters=filters, related=related)), sort='case_queue_ordinal_v1')
    view = filters.get('view')
    if view == 'first-pass':
        from fraud_buster.cases.independent import resolve_person
        if 'reviewer' not in person.roles:
            raise Forbidden('Independent review requires the reviewer role')
        reviewer = resolve_person(settings, person.sub)
        binding['reviewer'] = canonical_id('case_reviewer', reviewer)
    last = decode(secret, cursor, binding) if cursor else 0
    # Materialization also keeps malformed unauthorized origin metadata away
    # from the JSON filters; PostgreSQL may reorder ordinary WHERE predicates.
    authorized = 'WITH authorized AS MATERIALIZED (SELECT * FROM review_case WHERE case_worklist_scopes(payload) IS NOT NULL AND %s::jsonb @> case_worklist_scopes(payload)) '
    clauses = []
    values = [Jsonb(scopes)]
    for key in ('state', 'disposition', 'assignee'):
        if filters.get(key) is not None:
            clauses.append(f'c.{key}=%s')
            values.append(filters[key])
    if filters.get('priority'):
        clauses.append("COALESCE(c.payload->>'priority','normal')=%s")
        values.append(filters['priority'])
    if view in {'mine', 'unassigned'}:
        clauses.append('c.assignee=%s')
        values.append(person.sub if view == 'mine' else '')
    elif view == 'awaiting-review':
        clauses.append("c.state='in_review' AND c.payload->'readiness'->>'submitter' IS NOT NULL")
    elif view == 'first-pass':
        # Match the whole live binding, including its revision. Inspect only the
        # caller's slot. Neither the peer's activity nor opinions affect this list.
        clauses.append("""
            c.state='in_review' AND EXISTS (
                SELECT 1 FROM independent_round r
                CROSS JOIN (VALUES (0), (1)) AS mine(slot)
                WHERE r.case_id=c.case_id AND r.retired_at IS NULL AND r.disclosed_at IS NULL
                  AND r.participants->mine.slot = %s::jsonb
                  AND NOT EXISTS (
                      SELECT 1 FROM independent_submission s
                      WHERE s.round_id=r.round_id AND s.slot=mine.slot
                  )
            ) AND NOT EXISTS (
                SELECT 1 FROM independent_round history
                WHERE history.case_id=c.case_id
                  AND (%s::jsonb @> case_worklist_scopes(history.material)) IS NOT TRUE
            )
        """)
        values.extend([Jsonb(reviewer), Jsonb(scopes)])
    if filters.get('origin') == 'oig':
        clauses.append("c.payload ? 'oig_refs'")
    if filters.get('oig_tag'):
        clauses.append("c.payload->'oig_refs'->-1->>'tag'=%s")
        values.append(filters['oig_tag'])
    if filters.get('matched_role'):
        clauses.append("c.payload->'oig_refs'->-1->'roles' ? %s")
        values.append(filters['matched_role'])
    # Each provider/code/window conjunction refers to the same pinned observation.
    origin_filters = {k: filters[k] for k in ('billing_npi', 'code', 'end_month') if filters.get(k)}
    if origin_filters:
        tests = []
        for key, value in origin_filters.items():
            expression = {'billing_npi':"item->'subject'->>'npi'", 'code':"item->'subject'->>'code'", 'end_month':"item->>'end_month'"}[key]
            tests.append(expression+'=%s')
            values.append(value)
        clauses.append("""EXISTS (SELECT 1 FROM (
            SELECT value->'signal' AS item FROM jsonb_array_elements(c.payload->'signals')
            UNION ALL
            SELECT jsonb_build_object('subject',value->'subject','end_month',value->'window'->>'end_month')
            FROM jsonb_array_elements(COALESCE(c.payload->'provider_refs','[]'::jsonb))
            UNION ALL
            SELECT jsonb_build_object('subject',jsonb_build_object('code',code),
                'end_month',c.payload->'oig_refs'->-1->'months'->>-1)
            FROM jsonb_array_elements_text(c.payload->'oig_refs'->-1->'codes') AS codes(code)
        ) origins WHERE """+' AND '.join(tests)+')')
    if related:
        if related.get('signal_id'):
            clauses.append("EXISTS (SELECT 1 FROM jsonb_array_elements(c.payload->'signals') item WHERE item->>'signal_id'=%s)")
            values.append(related['signal_id'])
        else:
            clauses.append("EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE(c.payload->'provider_refs','[]'::jsonb)) item WHERE item->>'dossier_id'=%s)")
            values.append(related['dossier_id'])
    where = ' AND '.join(clauses) or 'TRUE'
    with connection.cursor(row_factory=dict_row) as db:
        db.execute(authorized+'SELECT count(*) AS total FROM authorized c WHERE '+where, values)
        total = db.fetchone()['total']
        db.execute(authorized+'SELECT c.queue_ordinal,c.payload FROM authorized c WHERE '+where+' AND c.queue_ordinal>%s ORDER BY c.queue_ordinal LIMIT %s', values+[last, limit+1])
        rows = db.fetchall()
    more = len(rows) > limit
    rows = rows[:limit]
    summaries = [{key: row['payload'][key] for key in ('case_id', 'version', 'title', 'state', 'assignee', 'disposition')} | dict(priority=row['payload'].get('priority', 'normal')) for row in rows]
    for row, summary in zip(rows, summaries):
        # Expose only the routing signal. The submitter and conclusion stay in the case.
        if summary['state'] == 'in_review' and row['payload'].get('readiness'):
            summary['awaiting_readiness'] = True
        if row['payload'].get('oig_refs'):
            pin = row['payload']['oig_refs'][-1]
            summary['oig_summary'] = {k:pin[k] for k in (
                'tag','roles','months','codes','unknown_servicer','classification','bundle_id')}
        if 'deep_summary' in row['payload']:
            summary['deep_summary'] = row['payload']['deep_summary']
        elif row['payload'].get('provider_refs'):
            from fraud_buster.deep_dive import source, questions
            if any(source.is_episode(p['bundle']) for p in row['payload']['provider_refs']):
                summary['deep_summary'] = questions.summary(questions.initial(summary['assignee']))
    return dict(contract_version=1, items=summaries, total=total,
                next_cursor=encode(secret, binding | dict(last=rows[-1]['queue_ordinal'])) if more else None)


def list_cases(connection, actor, filters=None, cursor=None, limit=50, *, secret, settings=None):
    """Return authorized summaries and total; edits do not change queue order."""
    normalized = Filters.model_validate(filters or {}).model_dump(exclude_none=True)
    return _page(connection, actor, normalized, cursor, limit, secret, settings=settings)


def related_cases(connection, actor, filters, cursor=None, limit=50, *, secret):
    """Return scoped case links for one pinned signal or provider dossier."""
    normalized = Related.model_validate(filters).model_dump(exclude_none=True)
    return _page(connection, actor, {}, cursor, limit, secret, normalized)
