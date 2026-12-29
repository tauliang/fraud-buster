"""Line-specific independent opinions. Only project() may cross the protected boundary."""

from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.cases.independent import resolve_person
from fraud_buster.contracts.errors import Forbidden
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive.payments import Day, LineId, Token, validate


Text = Annotated[str, Field(min_length=1, max_length=500, pattern=r"^[\w .,'()&-]+$")]
Account = Annotated[str, Field(min_length=1, max_length=256)]
Finding = Literal['supported_service', 'billing_error', 'missing_evidence', 'investigation_needed']


class _Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, str_strip_whitespace=True)


class Start(_Strict):
    line_id: LineId
    reviewers: list[Account] = Field(min_length=2, max_length=2)
    adjudicator: Account
    replaces_round_id: Token | None = None


class Opinion(_Strict):
    round_id: Token
    outcome: Finding
    rationale: Text
    active_seconds: int = Field(ge=1, le=86400)
    citations: list[Token] = Field(min_length=1, max_length=128)
    amount_check: Literal['verified', 'disputed', 'unavailable']


class Adjudication(Opinion):
    resolved: bool


class Decision(_Strict):
    question_id: Literal['identifiers', 'volume']
    outcome: Finding | Literal['reporting_defect']
    citation: Token | None
    review_round_ids: list[Token] = Field(default_factory=list,max_length=100)
    claim_roots: list[LineId] = Field(default_factory=list,max_length=100)
    rationale: Text
    contrary: Text
    indicator: Literal['dated_alteration', 'repeated_after_warning'] | None = None
    indicator_date: Day | None = None


class Urgent(_Strict):
    scope: Literal['identifiers', 'volume', 'both']
    reason: Text
    unresolved: Text


def _binding(identity):
    # Equality covers namespace, authority revision, attestation and validity, without
    # storing external attestation references or exposing identities in the projection.
    return dict(sub=identity['sub'], person_id=identity['person_id'],
                fingerprint=canonical_id('97530_binding_v1', identity))


def _assigned(context):
    return context['person'].sub == context['case']['assignee']


def _reviewer(context):
    return 'reviewer' in context['person'].roles


def authorized(state, context):
    """Outer service must also check the case, each registry scope and live identity."""
    current = _binding(context['identity'])
    return _reviewer(context) and any(
        not r['retired_at'] and (current in r['participants']
                                 or (r['disclosed_at'] and current == r['adjudicator']))
        for r in state.get('reviews', [])
    )


def blind(state, context):
    # A reviewer using another account (including the assignee) stays blinded.
    return any(not r['retired_at'] and not r['disclosed_at']
               and context['identity']['person_id'] in {b['person_id'] for b in r['participants']}
               for r in state.get('reviews', []))


def _material(context, line_id):
    analysis = context['analysis']
    payments = analysis['payments']
    clinical = analysis['clinical']
    required = ('claims', 'growth', 'notes')
    if not payments or not clinical or not clinical['sample'] or not all(k in context['active'] for k in required):
        raise ValueError('Register claims, growth evidence and clinical references before review')
    sample = clinical['sample']
    assessment = next((a for a in clinical['outcomes'] if a['line_id'] == line_id), None)
    line = next((v for v in payments['lines'] if v['line_id'] == line_id), None)
    sources = {k: context['active'][k].edition().evidence_id for k in required}
    versions = {k: context['active'][k].version for k in required}
    if (not assessment or not line or line['status'] != 'paid'
            or sample['reconciliation_id'] != payments['reconciliation_id']
            or assessment['sample_id'] != sample['sample_id']
            or versions != dict(claims=sample['claims_version'], growth=sample['growth_version'],
                                notes=assessment['source_version'])):
        raise ValueError('Use an examined paid line with current source editions')
    # Keep the assessment, selection reasons and automated analysis outside the packet.
    neutral = dict(
        line_id=line_id, month=line['month'], units=line['units'], submissions=line['submissions'],
        net_paid_cents=line['net_paid_cents'], adjustment_cents=line['adjustment_cents'],
        allowable_cents=assessment['allowable_cents'], rule_version=assessment['rule_version'],
        citations=list(assessment['citations']), determination_ref=assessment['determination_ref'], versions=versions,
    )
    return dict(case_id=context['case']['case_id'], source=context['proof']['source_sha256'],
                sources=sources, reconciliation_id=payments['reconciliation_id'], sample_id=sample['sample_id'],
                assessment_id=assessment['assessment_id'], material=neutral)


def _same_material(item, context):
    try:
        return item['basis'] == _material(context, item['line_id'])
    except ValueError:
        return False


def _current_people(item, context):
    try:
        return all(_binding(resolve_person(context['settings'], b['sub'])) == b
                   for b in [*item['participants'], item['adjudicator']])
    except Forbidden:
        return False


def _live(item, context):
    return _same_material(item, context) and _current_people(item, context)


def invalidate(state, now, *, question=None, source=None):
    """Retire dependent decisions on correction. Never disclose abandoned first passes."""
    for item in state.get('reviews', []):
        if item['retired_at'] is None and (not source or source in item['basis']['sources']):
            item['retired_at'] = now.isoformat()
    if question is None:
        state['decisions'] = {}
    else:
        state.get('decisions',{}).pop(question,None)


def _available(material):
    return (material['net_paid_cents'] is not None and material['allowable_cents'] is not None
            and material['determination_ref'] is not None)


def _disputed(item):
    votes = item['opinions']
    if item['resolutions']:
        return not item['resolutions'][-1]['resolved']
    return (votes[0]['amount_check'] == 'disputed'
            or len({(v['outcome'], v['amount_check']) for v in votes}) > 1)


def _start(state, command, now, context):
    rounds = state.setdefault('reviews', [])
    if len(rounds) >= 100:
        raise ValueError('Review history reached its limit')
    previous = None
    if command.replaces_round_id:
        if blind(state, context):
            raise Forbidden('Only an unblinded assignee may replace a stale review')
        previous = next((r for r in rounds if r['round_id'] == command.replaces_round_id), None)
        if (not previous or previous['retired_at'] or previous['line_id'] != command.line_id
                or _current_people(previous, context) or not _same_material(previous, context)):
            raise ValueError('Restart only a stale review of the same current evidence')
    if any(r is not previous and not r['retired_at']
           and (not r['disclosed_at'] or r['line_id'] == command.line_id) for r in rounds):
        raise ValueError('Finish the pending review or select a different examined line')
    from fraud_buster.automation.routing import eligible, policy
    if policy(context['settings']):
        for sub in [*command.reviewers, command.adjudicator]:
            eligible(context['settings'],context['case'],state,sub,reviewer=True)
    people = [_binding(resolve_person(context['settings'], sub))
              for sub in [*command.reviewers, command.adjudicator]]
    if len({b['person_id'] for b in people}) != 3:
        raise Forbidden('Choose two distinct reviewers and a separate adjudicator')
    basis = _material(context, command.line_id)
    replacement = dict(round_id=str(uuid4()), line_id=command.line_id, basis=basis,
                       participants=people[:2], adjudicator=people[2], started_at=now.isoformat(),
                       disclosed_at=None, retired_at=None, opinions=[], resolutions=[])
    if previous:
        # Retire only after validation. The old participant bindings and sealed votes stay intact.
        previous['retired_at'] = now.isoformat()
        replacement['replaces_round_id'] = previous['round_id']
        decisions = state.get('decisions', {})
        finding = decisions.get('volume', {})
        supporting = finding.get('review_round_ids')
        if (previous['disclosed_at'] and finding.get('outcome') in ('supported_service', 'billing_error')
                and (not supporting or previous['round_id'] in supporting)):
            del decisions['volume']
            if 'questions' in state:
                state['questions']['volume'].update(status='contested', citation=None)
    rounds.append(replacement)


def _submit(state, command, now, context):
    item = next((r for r in state.get('reviews', []) if r['round_id'] == command.round_id), None)
    actor = _binding(context['identity'])
    resolving = isinstance(command, Adjudication)
    if not item or item['retired_at'] or not _reviewer(context) or not _live(item, context):
        raise Forbidden('A current round and verified reviewer are required')
    if resolving:
        if (actor != item['adjudicator'] or not item['disclosed_at'] or not _disputed(item)
                or len(item['resolutions']) >= 20):
            raise Forbidden('Only the designated adjudicator can address an open disagreement')
        slot = 3
    else:
        if actor not in item['participants'] or item['disclosed_at']:
            raise Forbidden('Only an assigned reviewer can submit a first pass')
        slot = item['participants'].index(actor) + 1
        if any(v['slot'] == slot for v in item['opinions']):
            raise Forbidden('This independent opinion is already recorded')

    material = item['basis']['material']
    references = set(command.citations)
    if len(references) != len(command.citations) or not references <= set(material['citations']):
        raise ValueError('Cite only distinct references from this frozen finding')
    if _available(material) == (command.amount_check == 'unavailable'):
        raise ValueError('Check the availability of a current payer determination')
    if command.amount_check == 'verified' and material['determination_ref'] not in references:
        raise ValueError('Cite the payer determination for a verified check')
    if resolving and command.resolved and command.amount_check == 'disputed':
        raise ValueError('An amount in dispute must stay unresolved')
    record = command.model_dump(exclude={'round_id'}) | dict(slot=slot, accepted_at=now.isoformat())
    if resolving:
        item['resolutions'].append(record)
    else:
        item['opinions'].append(record)
        if len(item['opinions']) == 2:
            item['disclosed_at'] = now.isoformat()


def _support(state, context, outcome, citation, ids, roots):
    # A pre-upgrade client may omit the ID only when exactly one active line exists.
    active = [r for r in state.get('reviews', []) if not r['retired_at']]
    if not ids and len(active)==1:
        ids=[active[0]['round_id']]
    selected=[r for r in active if r['round_id'] in ids]
    lines=[r['line_id'] for r in selected]
    if (not selected or len(selected)!=len(ids) or (roots and sorted(roots)!=sorted(lines))):
        raise ValueError('Identify exact supporting line reviews')
    for item in selected:
        projected=_round(item,context)
        if (projected['status']!='resolved' or projected['outcome']!=outcome
                or citation not in item['basis']['sources'].values()):
            raise ValueError('The cited edition and outcome must match each selected line review')
    return selected


def _editions(context, selected, citation):
    versions={}
    for name,ref in context['active'].items():
        edition=ref.edition()
        if edition.evidence_id==citation or any(name in r['basis']['sources'] for r in selected):
            versions[name]=dict(evidence_id=edition.evidence_id,digest=edition.payload_hash,
                                source_version=edition.version,finding_id=edition.finding_id)
    return versions


def _decide(state, decision, now, context):
    key = decision.question_id
    sources = {ref.edition().evidence_id: ref for ref in context['active'].values() if ref.question_id == key}
    if decision.citation not in sources and (decision.citation or decision.outcome != 'missing_evidence'):
        raise ValueError('Cite an approved current source for this question')
    if key == 'identifiers' and decision.outcome in ('supported_service', 'billing_error'):
        raise ValueError('A service finding belongs to the volume question')
    if decision.outcome == 'investigation_needed':
        if (not decision.indicator or not decision.indicator_date or decision.indicator_date > now.date().isoformat()
                or sources[decision.citation].source_type not in ('notes', 'audit', 'handoff')):
            raise ValueError('Document independent, dated conduct evidence and contrary findings')
    elif decision.indicator or decision.indicator_date:
        raise ValueError('Reserve conduct indicators for authorized investigation')
    selected=[]
    if decision.outcome in ('supported_service', 'billing_error'):
        selected=_support(state,context,decision.outcome,decision.citation,
                          decision.review_round_ids,decision.claim_roots)
    elif decision.review_round_ids or decision.claim_roots:
        raise ValueError('Only service findings can cite line reviews')
    state.setdefault('decisions', {})[key] = decision.model_dump() | dict(
        at=now.isoformat(),finding_id=key,review_round_ids=[r['round_id'] for r in selected],
        claim_roots=[r['line_id'] for r in selected],
        rules={r['line_id']:r['basis']['material']['rule_version'] for r in selected},
        editions=_editions(context,selected,decision.citation))


def change(state, action, params, now, context):
    if context['case']['state'] == 'closed':
        raise Forbidden('Reopen the case before changing findings')
    if action in ('review_vote', 'review_adjudicate'):
        model = Opinion if action == 'review_vote' else Adjudication
        _submit(state, validate(model, params), now, context)
        return
    if not _assigned(context):
        raise Forbidden('Only the verified case assignee can manage independent work')
    if action == 'review_start':
        _start(state, validate(Start, params), now, context)
    elif action == 'review_decision' and not blind(state, context):
        _decide(state, validate(Decision, params), now, context)
    elif action == 'review_urgent':
        urgent = validate(Urgent, params)
        if any(c.isdigit() for c in urgent.reason + urgent.unresolved):
            raise ValueError('Omit figures from the urgent handoff. Use verified totals separately.')
        state.setdefault('urgent', []).append(urgent.model_dump() | dict(at=now.isoformat()))
    else:
        raise ValueError('Unavailable review command')


def _round(item, context):
    material = item['basis']['material']
    disclosed = bool(item['disclosed_at'])
    status = 'collecting'
    difference = None
    outcome = None
    if disclosed:
        status = 'disagreement' if _disputed(item) else 'resolved'
        final = (item['resolutions'] or item['opinions'])[-1]
        if status == 'resolved':
            outcome = final['outcome']
            checks = sum(o['amount_check'] == 'verified' for o in item['opinions'])
            if item['resolutions']:
                checks += int(final['amount_check'] == 'verified')
            if checks >= 2 and _available(material) and final['amount_check'] == 'verified':
                difference = material['net_paid_cents'] - material['allowable_cents']
    if item['retired_at']:
        status = 'superseded'
    elif not _live(item, context):
        status = 'stale'
    actor = _binding(context['identity'])
    prior = difference if status == 'superseded' else None
    if status != 'resolved':
        difference = None
    can_vote = (_reviewer(context) and status == 'collecting' and actor in item['participants']
                and not any(v['slot'] == item['participants'].index(actor)+1 for v in item['opinions']))
    return dict(
        round_id=item['round_id'], line_id=item['line_id'], status=status,
        started_at=item['started_at'], disclosed_at=item['disclosed_at'], retired_at=item['retired_at'],
        material=material, opinions=item['opinions'] if disclosed else [],
        resolutions=item['resolutions'] if disclosed else [], outcome=outcome,
        difference_cents=difference, prior_difference_cents=prior,
        can_vote=can_vote,
        can_adjudicate=_reviewer(context) and actor == item['adjudicator'] and status == 'disagreement',
    )


def _totals(rounds, unreviewed):
    values = [r['difference_cents'] for r in rounds if r['difference_cents'] is not None]
    totals = dict(
        verified_lines=len(values),
        positive_cents=sum(v for v in values if v > 0) if values else None,
        negative_cents=sum(v for v in values if v < 0) if values else None,
        verified_difference_cents=sum(values) if values else None,
        missing=0, disputed=0, pending=0, superseded=0,
    )
    for line in unreviewed:
        totals['pending' if _available(line) else 'missing'] += 1
    for item in rounds:
        if item['status'] in ('superseded', 'stale'):
            totals['superseded'] += 1
        elif not _available(item['material']):
            totals['missing'] += 1
        elif item['status'] == 'collecting':
            totals['pending'] += 1
        elif item['difference_cents'] is None:
            totals['disputed'] += 1
    return totals


def ready(state, context):
    """Evaluate all current rounds, including those outside the caller's projection."""
    decisions = state.get('decisions', {})
    if set(decisions) != {'identifiers', 'volume'}:
        return False
    sources = {ref.edition().evidence_id: ref.question_id for ref in context['active'].values()}
    for question, decision in decisions.items():
        if decision['outcome'] == 'missing_evidence' or sources.get(decision['citation']) != question:
            return False
        if decision['outcome'] in ('supported_service','billing_error'):
            if not decision.get('review_round_ids') or not decision.get('claim_roots'):
                return False
            try:
                selected=_support(state,context,decision['outcome'],decision['citation'],
                                  decision['review_round_ids'],decision['claim_roots'])
            except ValueError:
                return False
            if (_editions(context,selected,decision['citation']) != decision.get('editions') or
                    {r['line_id']:r['basis']['material']['rule_version'] for r in selected} != decision.get('rules')):
                return False
    for item in state.get('reviews', []):
        if item['retired_at']:
            continue
        row = _round(item, context)
        if (row['status'] != 'resolved' or row['outcome'] == 'missing_evidence'
                or (_available(row['material']) and row['difference_cents'] is None)):
            return False
    return True


def project(state, context):
    """Return only neutral evidence during each participant's first pass, including aliases."""
    hidden = blind(state, context)
    assigned = _assigned(context)
    actor = _binding(context['identity'])
    visible = []
    rounds = state.get('reviews', [])
    pending = {r['round_id'] for r in rounds if not r['disclosed_at'] and not r['retired_at']}
    may_restart = assigned and not hidden and context['case']['state'] != 'closed' and len(rounds) < 100
    for item in rounds:
        if hidden and (item['disclosed_at'] or item['retired_at']):
            continue
        if assigned or actor in item['participants'] or (item['disclosed_at'] and actor == item['adjudicator']):
            row = _round(item, context)
            if (may_restart and row['status'] == 'stale' and not pending - {row['round_id']}
                    and _same_material(item, context)):
                row['can_restart'] = True
            visible.append(row)

    result = dict(rounds=visible, eligible_lines=[], sources=[], totals=None, decisions={}, urgent=[])
    if hidden:
        return result
    if assigned:
        active = {r['line_id'] for r in visible if not r['retired_at']}
        clinical = context['analysis']['clinical']
        if clinical:
            for assessment in clinical['outcomes']:
                key = assessment['line_id']
                if key not in active:
                    result['eligible_lines'].append(_material(context, key)['material'])
        result.update(decisions=state.get('decisions', {}), urgent=state.get('urgent', []),
                      sources=[dict(question_id=ref.question_id, label=ref.source_type+' · '+ref.version,
                                    value=ref.edition().evidence_id) for ref in context['active'].values()])
    result['totals'] = _totals(visible, result['eligible_lines'])
    return result
