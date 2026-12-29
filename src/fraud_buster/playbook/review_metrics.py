"""Restricted comparison report. No opinion text or unreviewed negative labels."""

from statistics import median
import os

import jwt

from psycopg.rows import dict_row

from fraud_buster.api.auth import principal
from fraud_buster.cases.independent import _opinions, _qualification, resolve_person
from fraud_buster.contracts.errors import IntegrityFailure, Forbidden
from fraud_buster.cases.service import get_case
from fraud_buster.investigations.evaluation import promotion_gate
from fraud_buster.playbook.review import BUDGETS, validate_plan
from fraud_buster.playbook.review_packets import binding, verify_review_packet


def _group(workload, key, evidence, gate_records):
    ids = workload['groups'][key]
    included = {i: evidence[i] for i in ids if i in evidence}
    available = {i: v for i, v in included.items() if not v.get('excluded')}
    # Incomparable and retired work still consumed the investigation budget.
    seconds = sum(r['seconds'] for r in included.values())
    entities = {workload['observations'][i]['identity_group'] for i in ids}
    durations = []
    agreed = defects = unresolved = 0
    concerns = set()
    for obs, result in available.items():
        opinions = result['outcomes']
        if len(opinions) != 2:
            continue
        item = workload['observations'][obs]
        durations.append(result['seconds'])
        same = opinions[0] == opinions[1]
        agreed += int(same)
        final = opinions[0] if same else result.get('adjudicated', 'unresolved')
        unresolved += int(final == 'unresolved')
        defects += int(final == 'data_defect')
        if same and final == 'supported_concern' and result['corroborated']:
            concerns.add(item['identity_group'])
        # Never rewrite dissent into two affirmative reviews. The existing gate
        # requires two original supported concerns with independent corroboration.
        if key in ('baseline', 'model'):
            for person, opinion in zip(result['reviewers'], opinions, strict=True):
                gate_records.append(
                    dict(
                        channel=key,
                        stratum='top',
                        member_npi=item['billing_npi'],
                        identity_group=item['identity_group'],
                        reviewer_id=person,
                        disposition=opinion,
                        independent_corroboration=result['corroborated'],
                        selection_reason='model_only' if key == 'model' and not item['any_flag'] else 'rule',
                    )
                )
    count = len(durations)
    return dict(
        selected=len(ids),
        selected_entities=len(entities),
        entity_shortfall=BUDGETS[key] - len(entities),
        unavailable=len(ids) - len(available),
        pending=len(available) - count,
        reviewed=count,
        unresolved=unresolved,
        data_defects=defects,
        initial_agreements=agreed,
        initial_agreement=agreed / count if count else None,
        median_seconds=median(durations) if count else None,
        unresolved_share=unresolved / count if count else None,
        supported_concerns=len(concerns),
        review_seconds=seconds,
        concerns_per_hour=len(concerns) * 3600 / seconds if count and seconds else None,
    )


def summarize(workload, evidence, cases, max_seconds, blocks=()):
    """Pure aggregation for attested results. No writes or promotion side effects."""
    records = []
    groups = {key: _group(workload, key, evidence, records) for key in BUDGETS}
    gate = promotion_gate(cases, records, budget=BUDGETS['model'])
    reasons = set(blocks) | set(gate['reasons'])
    if any(item['unavailable'] for item in groups.values()):
        reasons.add('missing_evidence')
    if any(group['entity_shortfall'] for group in groups.values()):
        reasons.add('entity_budget_incomplete')
    if any(groups[key]['reviewed'] != budget for key, budget in BUDGETS.items()):
        reasons.add('review_budget_incomplete')
    if any(groups[key]['review_seconds'] > max_seconds for key in ('baseline', 'model')):
        reasons.add('workload_limit_exceeded')
    baseline = groups['baseline']['concerns_per_hour']
    model = groups['model']['concerns_per_hour']
    if baseline is None or model is None or model <= baseline:
        reasons.add('no_hourly_yield_improvement')
    return dict(
        status='shadow' if reasons else 'pilot_consideration_only',
        groups=groups,
        reasons=sorted(reasons),
        heldout_eligible_cases=gate['heldout_eligible_cases'],
        seconds_limit_per_method=max_seconds,
        unique_selected=len(workload['observations']),
        interpretation='Selected review yield only. Unreviewed or unflagged does not mean clean.',
    )


def _corroboration(token, study, obs, row, packet, settings, outcomes):
    """Only a signed, dedicated assessment of this pair and a qualified fact counts."""
    if token is None:
        return 0
    try:
        review = jwt.decode(
            token,
            os.environ['FRAUD_BUSTER_REVIEW_PUBLIC_KEY'],
            algorithms=['EdDSA'],
            issuer='fraud-buster-review-events',
            audience='review-corroboration-v1',
            options={'require': ['exp', 'iat', 'sub']},
        )
        person = resolve_person(settings, review['sub'])
        if (
            outcomes != ['supported_concern'] * 2
            or review['person_id'] != person['person_id']
            or person['person_id'] in {b['person_id'] for b in row['participants']}
            or review['round_id'] != str(row['round_id'])
            or review['sample_id'] != study['sample_id']
            or review['observation_id'] != obs
            or review['bundle_id'] != packet['bundle_id']
            or review['fact_id'] not in study['corroboration'].get(obs, {})
            or review['mechanism'] != 'dated_exclusion_activity_context'
            or not review['rationale'].strip()
            or int(row['disclosed_at'].timestamp()) > review['iat']
            or type(review['review_seconds']) is not int
            or not 1 <= review['review_seconds'] <= 86400
        ):
            raise ValueError('Inapplicable corroboration')
        return review['review_seconds']
    except (jwt.PyJWTError, KeyError, TypeError, ValueError, AttributeError, Forbidden):
        raise IntegrityFailure('Invalid observation corroboration') from None


def _evidence(connection, cursor, actor, study, obs, settings, attestation):
    token = binding(study, obs)
    cursor.execute(
        """SELECT case_id FROM review_case WHERE idempotency_key=%s
                      AND payload->'provider_refs'->0->'bundle'->'coverage'->>'binding'=%s""",
        ('review-v2:' + token, token),
    )
    matches = cursor.fetchall()
    if len(matches) != 1:
        return None
    case = get_case(connection, str(matches[0]['case_id']), actor, lock=True)
    packet = case['provider_refs'][0]['bundle']
    target = study['observations'][obs]
    excluded = []
    if len(case['provider_refs']) != 1 or any(
        case.get(k)
        for k in (
            'signals',
            'cluster_refs',
            'provider_assessments',
            'supplements',
            'notes',
            'evidence_requests',
        )
    ):
        excluded.append('material_changed')
    if (
        packet['origin'] != 'review_observation'
        or packet['source'] != study['source']
        or packet['scope'] != study['scope']
        or packet['subject']['npi'] != target['billing_npi']
        or packet['subject']['code'] != target['hcpcs']
        or packet['window']['end_month'] != target['service_month']
    ):
        excluded.append('observation_mismatch')
    cursor.execute(
        'SELECT * FROM independent_round WHERE case_id=%s ORDER BY source_version', (case['case_id'],)
    )
    rounds = cursor.fetchall()
    outcome = dict(seconds=0, outcomes=[], known_at=[], excluded=excluded)
    if not rounds:
        if not verify_review_packet(packet):
            excluded.append('missing_evidence')
        return outcome
    # Preserve all charged time but never replace a frozen first pair with a
    # more favorable result from a second round.
    row = rounds[0]
    _, reasons = _qualification(cursor, row, case, settings)
    excluded.extend(
        sorted(
            set(reasons)
            - {'awaiting_independent_submissions', 'unresolved_disagreement', 'evidence_unresolved'}
        )
    )
    submissions, resolutions = _opinions(cursor, row)
    events = sorted(submissions + resolutions, key=lambda r: r['accepted_version'])
    for other in rounds[1:]:
        extra, decisions = _opinions(cursor, other)
        events.extend(extra + decisions)
    outcome.update(
        seconds=sum(r['opinion']['review_seconds'] for r in events),
        known_at=[r['accepted_at'].isoformat() for r in events],
    )
    if row['disclosed_at'] is not None and len(submissions) == 2:
        original = [r['opinion']['outcome'] for r in submissions]
        extra = _corroboration(attestation, study, obs, row, packet, settings, original)
        outcome['seconds'] += extra
        outcome.update(
            outcomes=original, reviewers=[p['person_id'] for p in row['participants']], corroborated=extra > 0
        )
        if resolutions and resolutions[-1]['opinion']['status'] == 'resolved':
            outcome['adjudicated'] = resolutions[-1]['opinion']['outcome']
    return outcome


def report_workload(connection, actor, study, settings, *, attestations=None):
    """Administrator-only offline evaluation of the actual protected review records."""
    person = principal(actor)
    person.require_action('analysis')
    validate_plan(study)
    person.require_scope(study['scope'])
    evidence = {}
    attestations = attestations or {}
    if not attestations.keys() <= study['observations'].keys():
        raise IntegrityFailure('Unknown observation in corroboration')
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cursor:
        for obs in sorted(study['observations']):
            item = _evidence(connection, cursor, actor, study, obs, settings, attestations.get(obs))
            if item is not None:
                evidence[obs] = item
    blocks = ['synthetic'] if study['synthetic'] else []
    if study['mode'] != 'point_in_time':
        blocks.append('retrospective')
    result = summarize(study, evidence, study['benchmarks'], study['max_seconds_per_method'], blocks)
    excluded = {i: r['excluded'] for i, r in evidence.items() if r.get('excluded')}
    return result | dict(
        excluded=excluded,
        sample_id=study['sample_id'],
        mode=study['mode'],
        synthetic=study['synthetic'],
        shortfall=study['shortfall'],
        overlap_count=len(study['overlap']),
        outcome_known_at={obs: r['known_at'] for obs, r in evidence.items() if len(r['outcomes']) == 2},
    )
