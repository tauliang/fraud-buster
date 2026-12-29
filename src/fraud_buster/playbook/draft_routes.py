"""Private, server-authenticated draft trial, isolated from the case event stream."""
from dataclasses import replace
from time import monotonic
from typing import Literal

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.api.auth import principal
from fraud_buster.api.record_routes import bounded_json
from fraud_buster.cases.independent import require_qualification, resolve_person
from fraud_buster.cases.service import get_case, review_role
from fraud_buster.contracts.errors import CapabilityBlocked, Forbidden, IdempotencyConflict, StaleVersion
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.playbook.draft_model import load_trial
from fraud_buster.playbook.drafts import TASK, Focus, Trial, exhibit, proposal, render, summarize, verify


class Begin(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    expected_version: int = Field(gt=0)


class Decision(Begin):
    draft_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    outcome: Literal['accept','discard']
    focus: Focus
    unsupported: bool
    citation_error: bool
    disclosure: bool


def trial_report(connection, trial: Trial):
    """Read the exact frozen protocol, including failed trials and incomplete starts."""
    rows = connection.execute('''SELECT payload,phase FROM draft_trial_event e
        WHERE payload->>'trial_hash'=%s AND payload->>'generator'=%s AND payload->>'task'=%s
          AND (phase != 'start' OR NOT EXISTS (
            SELECT 1 FROM draft_trial_event d
            WHERE d.basis=e.basis AND d.arm=e.arm AND d.phase='decision'))''',
        (trial.trial_hash, trial.version, TASK)).fetchall()
    report = summarize(payload if phase != 'start' else payload | dict(outcome='incomplete')
                       for payload,phase in rows)
    return report | dict(trial_hash=trial.trial_hash, generator=trial.version, task=TASK)


def _next(history, body, current, facts, trial):
    if isinstance(body, Decision):
        for (arm, phase), (start, seconds) in history.items():
            if phase == 'start' and start['draft_id'] == body.draft_id:
                if body.outcome == 'accept' and (body.unsupported or body.citation_error or body.disclosure):
                    raise ValueError('Discard a draft with an unresolved issue')
                digest = canonical_id('draft_decision', body.model_dump())
                existing = history.get((arm,'decision'))
                if existing:
                    if existing[0]['command_hash'] != digest:
                        raise IdempotencyConflict('This exercise already has a decision')
                    return None, existing[0]
                receipt = start | dict(outcome=body.outcome, focus=body.focus, command_hash=digest,
                    corrected=body.focus != start['focus'], seconds=seconds + start['generation_seconds'], unsupported=body.unsupported,
                    citation_error=body.citation_error, disclosure=body.disclosure,
                    draft=render(facts, body.focus) if body.outcome == 'accept' else None)
                return 'decision', receipt
        raise IdempotencyConflict('Draft no longer matches the approved exercise')

    # Counterbalance public exercises reproducibly. Keep fixture walkthroughs fixed.
    order = ('template','assistant')
    if current['classification']=='public' and int(facts.bundle_id[0],16) % 2:
        order = order[::-1]
    arm = order[1] if (order[0],'decision') in history else order[0]
    if (arm,'decision') in history or (arm,'failure') in history:
        raise IdempotencyConflict('Exercise already completed')
    if (arm,'start') in history:
        return None, history[(arm,'start')][0]
    base = current | dict(arm=arm, assisted=arm=='assistant', final_arm=arm==order[1])
    started = monotonic()
    focus = 'mix'
    if arm == 'assistant':
        try:
            candidate = trial.generate(replace(facts))
        except ValueError:
            return 'failure', base | dict(outcome='invalid_candidate', unsupported=True)
        except Exception:
            # The model is an optional dependency. Neither diagnostics nor rejected
            # output may enter an API response, normal case history or an export.
            return 'failure', base | dict(outcome='service_failure')
        try:
            focus = verify(candidate, facts)
        except ValueError:
            return 'failure', base | dict(outcome='invalid_candidate', citation_error=True)
    return 'start', base | dict(draft_id=canonical_id('draft_trial', base), focus=focus,
                                draft=render(facts, focus),
                                choices={k: render(facts,k) for k in ('units','mix')},
                                generation_seconds=monotonic() - started)


def _run(db, case_id, who, body, settings, trial):
    if settings.get('draft_trial_file'):
        try:
            trial = load_trial(settings['draft_trial_file'])
        except (ValueError, OSError):
            raise Forbidden('Trial approval is unavailable') from None
    if not isinstance(trial, Trial):
        raise Forbidden('Draft trials are disabled')
    person = principal(who)
    review_role(person)
    with db.transaction(), db.cursor(row_factory=dict_row) as cur:
        case = get_case(db, case_id, who, lock=True)
        case_id = case['case_id']  # Use one trial key across equivalent UUID spellings.
        if case['assignee'] != person.sub or case['state'] != 'in_review':
            raise Forbidden('Only the assigned investigator can run this exercise')
        if case['version'] != body.expected_version:
            raise StaleVersion('Reload the current case')
        binding = resolve_person(settings, person.sub)
        qualification = require_qualification(db, case, who, settings)
        facts = exhibit(case, trial)
        classification = trial.approved[facts.bundle_id]
        if classification == 'public' and trial.generate is proposal:
            raise CapabilityBlocked('The example generator is restricted to synthetic exercises')
        basis = canonical_id('draft_trial_v1', dict(case=case_id, version=case['version'], person=binding,
            review=qualification, exhibit=facts.bundle_id, trial_hash=trial.trial_hash))
        current = dict(basis=basis, version=case['version'], classification=classification,
                       trial_hash=trial.trial_hash, generator=trial.version, task=TASK, exhibit=facts.bundle_id)
        cur.execute("""SELECT arm, phase, payload,
                       extract(epoch FROM clock_timestamp() - recorded_at)::float8 AS seconds
                       FROM draft_trial_event WHERE basis=%s""", (basis,))
        history = {(r['arm'], r['phase']): (r['payload'], r['seconds']) for r in cur.fetchall()}
        phase, result = _next(history, body, current, facts, trial)
        if phase:
            cur.execute("""INSERT INTO draft_trial_event (basis,case_id,actor,arm,phase,payload)
                           VALUES (%s,%s,%s,%s,%s,%s)""",
                        (basis, case_id, person.sub, result['arm'], phase, Jsonb(result)))
    if phase == 'failure':
        raise CapabilityBlocked('No verified draft is available')
    return result


def register_drafts(app, auth):
    async def respond(case_id, request, schema):
        who = auth(request).model_dump()
        body = schema.model_validate(await bounded_json(request, limit=2048))
        result = await run_in_threadpool(_run, request.state.connection, case_id, who, body, app.state.settings,
                      app.state.services.get('draft_trial'))
        return JSONResponse(result | dict(contract_version=1, request_id=request.state.request_id),
                            headers={'Cache-Control': 'no-store'})

    @app.post('/v1/cases/{case_id}/draft-trial')
    async def start(case_id: str, request: Request):
        return await respond(case_id, request, Begin)

    @app.post('/v1/cases/{case_id}/draft-trial/decision')
    async def decide(case_id: str, request: Request):
        return await respond(case_id, request, Decision)
