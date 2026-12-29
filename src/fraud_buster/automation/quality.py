"""Bounded case preflight. Only a human case command can change a disposition."""
from uuid import UUID

from fraud_buster.automation.packet import verify as verify_packet
from fraud_buster.cases.cluster_cases import verify_cluster_refs
from fraud_buster.cases.provider_cases import verify_provider_refs
from fraud_buster.cases.records import verify_supplements
from fraud_buster.contracts.errors import IdempotencyConflict, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive.questions import guard_close
from fraud_buster.evidence.verify import verify_bundle

POLICY = 'preflight-1'
ACTIONS = {
    'scope': 'Renew access to every source before continuing.',
    'integrity': 'Recheck the pinned packet and original evidence bytes.',
    'independence': 'Obtain independent reviews from distinct eligible people.',
    'approval': 'Reopen the review and obtain a fresh approval on the current evidence.',
    'disposition': 'Select a supported disposition and check any duplicate reference.',
    'citation': 'Pin a supporting exhibit for each claim.',
    'hypotheses': 'Run applicable checks and record the remaining questions.',
    'conflict': 'Compare the conflicting evidence and document the resolution.',
    'records': 'Verify the missing record or prepare an unsent request.',
    'request': 'Review the draft or reconcile the missing response.',
    'unanswered': 'Resolve the open question or document the limit of available evidence.',
    'network': 'Review the limits of the available relationship data.',
    'unresolved_payments': 'Resolve the payment chain before relying on the amount.',
    'unsupported_amount': 'Remove the unsupported amount or reconcile final records.',
    'payment_history': 'Obtain the authorized payment history before estimating an amount.',
    'deep_review': 'Verify the episode and resolve the identifier and volume questions separately.',
}


def _intact(case, packet):
    try:
        return (verify_packet(packet) and packet['case_id'] == case['case_id']
                and 0 < packet['version'] <= case['version']
                and all(verify_bundle(item['bundle']) for item in case.get('signals', []))
                and verify_cluster_refs(case) and verify_provider_refs(case) and verify_supplements(case))
    except (KeyError, TypeError, ValueError, IntegrityFailure, OSError):
        return False


def _invalid(case, context):
    disposition = context.get('disposition', case.get('disposition'))
    if 'disposition' not in context and (case.get('state') == 'closed') != bool(disposition):
        return True
    if disposition == 'duplicate' and 'disposition' in context:
        try:
            return (UUID(context.get('duplicate_case_id') or '') == UUID(case['case_id'])
                    or context.get('duplicate_verified') is not True)
        except (ValueError, AttributeError):
            return True
    return disposition not in {None, 'no_issue', 'data_defect', 'duplicate', 'insufficient_evidence',
                               'further_review', 'referred'}


def check(case, packet, hypotheses, requests, payments, links, *, context=None):
    """Use a locked server projection and trusted scope/identity checks, never client input."""
    ctx = context or {}
    issues = {}
    disposition = ctx.get('disposition', case.get('disposition'))
    facts = packet.get('facts', [])
    pinned = {row['id'] for row in facts}
    performed = set()

    def test(code, failed, severity='blocking', *, subject=None, refs=()):
        performed.add(code)
        if failed:
            identity = canonical_id('quality_issue', dict(case_id=case['case_id'], code=code, subject=subject))
            issues[identity] = dict(id=identity, code=code, severity=severity,
                                    owner=case.get('assignee') or 'supervisor', action=ACTIONS[code],
                                    evidence_refs=sorted(pinned.intersection(refs))[:4])

    test('integrity', not pinned or len(pinned) != len(facts) or not ctx.get('integrity_verified', True)
         or not _intact(case, packet))
    test('scope', not ctx.get('scope_verified', True))
    if 'independence_verified' in ctx:
        test('independence', ctx['independence_verified'] is not True)
    readiness = case.get('readiness') or {}
    test('approval', ctx.get('review_stale') or (
        (case.get('state') == 'ready_for_external_review' or readiness) and (
            not case.get('approval_basis_hash') or readiness.get('basis_hash') != case['approval_basis_hash'])))
    test('disposition', _invalid(case, ctx))
    if 'deep_verified' in case or 'deep_summary' in case:
        try:
            if disposition or ctx.get('handoff'):
                guard_close(case, disposition)
            test('deep_review', not case.get('deep_verified', True))
        except (KeyError, IdempotencyConflict):
            test('deep_review', True)

    test('conflict', any(item.get('conflicts') for item in case.get('supplements', [])))
    test('records', packet.get('gaps'), 'gap')
    test('network', links.get('status') != 'available', 'warning')
    test('request', any(not item.get('usable') or item.get('exceptions') for item in requests), 'gap')
    test('payment_history', payments.get('status') == 'unavailable', 'gap')
    test('unresolved_payments', payments.get('unresolved') or payments.get('status') not in
         ('unavailable', 'reconciled'))
    if 'claimed_cents' in ctx:
        amount = ctx['claimed_cents']
        test('unsupported_amount', type(amount) is not int or payments.get('status') != 'reconciled'
             or amount != payments.get('verified_cents'))
    checks = hypotheses.get('checks', [])
    test('hypotheses', not checks, 'gap')
    answers = {}
    for item in checks:
        subject = [item.get(key) for key in ('kind', 'question', 'code', 'payer', 'month')]
        refs = item.get('evidence_refs', [])
        status = item.get('status')
        answered = status in {'supported', 'contradicted'}
        test('integrity', not answered and status not in {'inconclusive', 'missing_evidence'})
        test('citation', (answered and not refs) or not pinned.issuperset(refs), subject=subject, refs=refs)
        test('unanswered', not answered, 'gap', subject=subject, refs=refs)
        if answered:
            test('conflict', answers.setdefault(tuple(subject), status) != status, subject=subject, refs=refs)

    if disposition == 'no_issue':
        test('disposition', any(row['code'] in {'unanswered', 'hypotheses', 'records', 'request'}
                                for row in issues.values()))
    rows = sorted(issues.values(), key=lambda r: (r['severity'], r['code'], r['id']))
    blocked = any(row['severity'] == 'blocking' for row in rows)
    previous = ctx.get('previous') or {}
    resolved = sorted({r['id'] for r in previous.get('checks', [])}.difference(issues))
    result = dict(policy_version=POLICY, case_id=case['case_id'], version=case['version'],
                  packet_id=packet.get('packet_id'), checks=rows[:100], omitted=max(len(rows)-100, 0),
                  resolved=resolved, blocked=blocked, status='blocked' if blocked else 'attention' if rows else 'clear',
                  metrics=dict(executed=len(performed), applicable=len(performed),
                               excluded=len(ACTIONS)-len(performed), target_pct=95))
    return result | dict(digest=canonical_id('quality_report', result))


def require(result):
    """Recompute with check() inside the case lock before invoking this guard."""
    if (not result or result.get('policy_version') != POLICY or result.get('digest') !=
            canonical_id('quality_report', {k: v for k, v in result.items() if k != 'digest'})):
        raise IntegrityFailure('Missing or invalid preflight')
    if result['blocked']:
        raise IdempotencyConflict('Resolve blocking checks before the decision')
