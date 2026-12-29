"""Only a server-approved external record can change a follow-up disposition."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import Field

from fraud_buster.api.auth import principal
from fraud_buster.api.record_routes import bounded_json
from fraud_buster.cases.independent import independent_review_view
from fraud_buster.cases.limits import Capacity, MAX_EXPORT_BYTES, export_budget
from fraud_buster.cases.records import Strict
from fraud_buster.cases.service import get_case, review_role
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict, StaleVersion
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.playbook.followup import Finding, checkpoint, reconcile, visible

ROUTE = '/v1/cases/{case_id}/independent-reviews/{round_id}/followup'
MAX_RECORDS = 512


class Admission(Strict):
    expected_version: int = Field(ge=1)
    evidence_id: str = Field(pattern=r'^[0-9a-f]{64}$')


class Catalog(Strict):
    contract_version: Literal[1]
    findings: list[Finding] = Field(max_length=MAX_RECORDS)


def _approved(settings, person, decision, questions, case_id, now):
    """Reload operator approvals and filter before exposing even record identifiers."""
    path = settings.get('followup_file') or os.environ.get('FRAUD_BUSTER_FOLLOWUP_FILE')
    if not path:
        return {}, 'disabled'
    try:
        with Path(path).open('rb') as stream:
            raw = stream.read(2_097_153)
        if len(raw) > 2_097_152:
            raise ValueError
        catalog = Catalog.model_validate_json(raw)
    except (OSError, ValueError):
        return {}, 'unavailable'
    synthetic = any(s['cohort'] == 'fictional' for s in decision['required_scopes'])
    available = {}
    for finding in catalog.findings:
        if (
            finding.case_id != case_id
            or finding.round_id != decision['round_id']
            or finding.question_id not in questions
            or datetime.fromisoformat(finding.available_at) > now
            or (finding.classification != 'synthetic' and (synthetic or finding.scope.cohort == 'fictional'))
        ):
            continue
        try:
            person.require_scope(finding.scope.model_dump())
        except Forbidden:
            continue
        available[canonical_id('followup_finding_v1', finding.model_dump())] = finding
    return available, 'ready'


def _history(cur, round_id, person):
    cur.execute(
        """SELECT finding,actor,received_at FROM followup_evidence WHERE round_id=%s
                   ORDER BY sequence LIMIT %s""",
        (round_id, MAX_RECORDS + 1),
    )
    events = cur.fetchall()
    for event in events:
        event['finding'] = Finding.model_validate(event['finding'])
        person.require_scope(event['finding'].scope.model_dump())
    if len(events) > MAX_RECORDS:
        raise Capacity('Follow-up exceeds the record limit')
    return events


def _choices(approved, history):
    choices = []
    for key, record in approved.items():
        try:
            if reconcile(history, record):
                choices.append(dict(evidence_id=key, **record.model_dump(exclude={'scope'})))
        except IdempotencyConflict:
            # An edition cannot be recorded before its predecessor or in a different study arm.
            continue
    return choices


def _decision(view, round_id):
    if not view['human_identity_eligible'] or not view['rounds']:
        raise Forbidden('Verified review identity and disclosed opinions required')
    current = view['rounds'][0]
    if (
        current['round_id'] != round_id
        or current['stale']
        or 'disclosed_at' not in current
        or 'evidence_integrity_unavailable' in current['block_reasons']
    ):
        raise Forbidden('A current disclosed decision is required')
    return current


def _run(db, case_id, round_id, who, settings, action, body=None):
    person = principal(who)
    review_role(person)
    # Same case lock as independent review. No case mutation or study re-scoring.
    with db.transaction(), db.cursor(row_factory=dict_row) as cur:
        case = get_case(db, case_id, who, lock=True)
        case_id = case['case_id']
        view = independent_review_view(
            db,
            case_id,
            who,
            settings=settings,
            budget_bytes=settings.get('independent_review_limit_bytes', MAX_EXPORT_BYTES),
        )
        decision = _decision(view, round_id)
        anchor = datetime.fromisoformat(decision['disclosed_at']).astimezone(UTC)
        questions = {
            item['request_id']: item['question']
            for item in decision['frozen_material'].get('evidence_requests', [])
        }
        if not questions:
            questions = {'case': decision['question']}
        history = _history(cur, round_id, person)
        assignee = person.sub == case['assignee']
        now = cur.execute('SELECT clock_timestamp() AS moment').fetchone()['moment'].astimezone(UTC)
        if action != 'export':
            approved, status = _approved(settings, person, decision, questions, case_id, now)
        if body:
            if not assignee or body.evidence_id not in approved:
                raise Forbidden('Only an assignee can link a currently approved record')
            if case['version'] != body.expected_version:
                raise StaleVersion('Reload the current case')
            finding = approved[body.evidence_id]
            if reconcile(history, finding):
                if len(history) >= MAX_RECORDS:
                    raise Capacity('Follow-up exceeds the record limit')
                cur.execute(
                    """INSERT INTO followup_evidence(round_id,case_id,finding,evidence_id,actor)
                    VALUES(%s,%s,%s,%s,%s) RETURNING received_at""",
                    (round_id, case_id, Jsonb(finding.model_dump()), body.evidence_id, person.sub),
                )
                now = cur.fetchone()['received_at'].astimezone(UTC)
                history.append(dict(finding=finding, received_at=now, actor=person.sub))
            else:
                action = 'replay'
        result = dict(
            case_id=case_id,
            round_id=round_id,
            case_version=case['version'],
            timezone='UTC',
            decision_at=anchor.isoformat(),
            material_hash=decision['public_material_hash'],
            original_opinions=[s['outcome'] for s in decision['submissions']],
            classification=history[0]['finding'].classification if history else None,
            history=[visible(event) for event in history],
            current=checkpoint(questions, history, anchor, now),
            checkpoints=[checkpoint(questions, history, anchor, now, d) for d in (90, 180)],
        )
        if action != 'export':
            result.update(
                can_record=assignee,
                catalog_status=status,
                approved=_choices(approved, history) if assignee else [],
            )
        audit = dict(
            audit_id=str(uuid4()),
            actor=person.sub,
            accessed_at=now.isoformat(),
            action=action,
            snapshot_hash=canonical_id('followup_snapshot_v1', result),
        )
        snapshot = result | dict(audit=audit)
        budget = (
            export_budget(settings.get('case_export_limit_bytes', MAX_EXPORT_BYTES))
            if action == 'export'
            else MAX_EXPORT_BYTES
        )
        if len(json.dumps(snapshot, ensure_ascii=False).encode('utf-8')) + 96 > budget:
            raise Capacity('Follow-up exceeds the output budget')
        cur.execute(
            """INSERT INTO followup_access(audit_id,actor,accessed_at,action,snapshot_hash,round_id)
           VALUES(%(audit_id)s,%(actor)s,%(accessed_at)s,%(action)s,%(snapshot_hash)s,%(round_id)s)""",
            audit | dict(round_id=round_id),
        )
        return snapshot


def register_followup(app, auth):
    async def respond(case_id, round_id, request, action):
        who = auth(request).model_dump()
        body = (
            Admission.model_validate(await bounded_json(request, limit=1024)) if action == 'record' else None
        )
        result = await run_in_threadpool(
            _run, request.state.connection, case_id, round_id, who, app.state.settings, action, body
        )
        headers = {'Cache-Control': 'no-store'}
        if action == 'export':
            headers['Content-Disposition'] = 'attachment; filename="evidence-followup.json"'
        return JSONResponse(
            result | dict(contract_version=1, request_id=request.state.request_id), headers=headers
        )

    @app.get(ROUTE)
    async def view(case_id: str, round_id: str, request: Request):
        return await respond(case_id, round_id, request, 'view')

    @app.post(ROUTE)
    async def record(case_id: str, round_id: str, request: Request):
        return await respond(case_id, round_id, request, 'record')

    @app.get(ROUTE + '/export')
    async def export(case_id: str, round_id: str, request: Request):
        return await respond(case_id, round_id, request, 'export')
