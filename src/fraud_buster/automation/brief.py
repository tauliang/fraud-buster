"""Render verified evidence first. Optional local assistance can select one question."""
from datetime import date, datetime
from http.client import HTTPException
import re
from statistics import median

from fraud_buster.automation import hypotheses as rules
from fraud_buster.automation.packet import verify
from fraud_buster.contracts.errors import CapabilityBlocked, Forbidden, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.playbook.draft_model import load_trial
from fraud_buster.playbook.drafts import TASK, Trial, exhibit, proposal, render, verify as verify_candidate

TEMPLATE = 'investigation-brief-v1'
CHOICES = {
    'template': 'Review alternative explanations and document unresolved questions.',
    'records': 'Verify the record definitions and prepare a targeted request for any missing records.',
    'scope': 'Check the scope and source history with a second reviewer before interpreting the pattern.',
}
QUESTIONS = {
    'volume': 'Could service mix or reporting units explain the change in released lines?',
    'identifiers': 'Does an identifier mapping or reporting change explain missing servicing identifiers?',
}


def _model(case, packet, series, ctx):
    trial = ctx.get('draft_trial')
    path = ctx.get('draft_trial_file')
    result = dict(suggestion=None, model_version=None, trial_hash=None)
    if not trial and not path:
        return result | dict(reason='disabled')
    if ctx.get('disclosed') is not True:
        return result | dict(reason='blinded')
    try:
        trial = load_trial(path) if path else trial
        if not isinstance(trial, Trial):
            raise ValueError
        facts = exhibit(case, trial)
        if trial.approved[facts.bundle_id] == 'public' and trial.generate is proposal:
            raise ValueError
    except (ValueError, OSError, Forbidden, CapabilityBlocked, KeyError, TypeError):
        return result | dict(reason='not_approved')
    result.update(model_version=trial.version, trial_hash=trial.trial_hash)
    try:
        row = series[facts.code]
        counts = row['counts']
        if (packet['bundle_id'] != facts.bundle_id or len(counts) != 9 or
                case['provider_refs'][0]['bundle']['calculation']['scoring_months'] != row['months'][-3:] or
                not all(type(n) is int for n in counts) or min(counts[-3:]) != facts.minimum or
                median(counts[:6])*2 != facts.twice_median):
            raise ValueError
        focus = verify_candidate(trial.generate(facts), facts)
        return result | dict(reason='verified', suggestion=render(facts, focus)['question'])
    except TimeoutError:
        return result | dict(reason='timeout')
    except (OSError, HTTPException):
        return result | dict(reason='model_unavailable')
    except (ValueError, TypeError, KeyError):
        return result | dict(reason='invalid_output')


def _lines(packet, hypotheses, requests, payments, links):
    facts = {row['id']:row for row in packet['facts']}
    observation = next((row for row in facts.values() if row['kind']=='observations'), None)
    if not observation:
        raise IntegrityFailure('A pinned observation is required')
    lines = []
    primary = [observation['id']]

    def add(heading, text, refs=primary):
        if not refs or not facts.keys() >= set(refs):
            raise IntegrityFailure('Unknown brief source')
        lines.append(dict(heading=heading,text=text,evidence_refs=sorted(set(refs))))

    start, end = packet['start_month'], packet['end_month']
    cutoff = datetime.fromisoformat(packet['as_of']).date()
    if (start > end or date.fromisoformat(end+'-01') > cutoff or
            any(datetime.fromisoformat(f['available_at']).date() > cutoff for f in facts.values())):
        raise IntegrityFailure('Inconsistent evidence dates')
    add('Scope', f'Published lines from {start} through {end}. Evidence cutoff {cutoff.isoformat()}.')
    series = observation['data']['codes']
    for code, row in sorted(series.items()):
        months, counts = row['months'], row['counts']
        if (not re.fullmatch('[A-Z0-9]{5}',code) or not months or
                (months[0],months[-1]) != (start,end) or months != sorted(set(months)) or
                len(counts) != len(months) or any(type(n) is not int or n < 0 for n in counts if n is not None)):
            raise IntegrityFailure('Inconsistent observation series')
        present = [n for n in counts if n is not None]
        add('Observations', f'{code} has {sum(present):,} released lines in {len(present)} of {len(counts)} months.'
            if present else f'{code} has no usable monthly observations.')
        if len(present) == len(counts) == 9:
            add('Calculation',f'{code} · first six months median {median(counts[:6]):,g}. '
                f'Lowest monthly count in the last three months {min(counts[-3:]):,}.')
        else:
            add('Limits', 'The nine-month comparison is unavailable. Missing values are never zero-filled.')
    pair = next((f for f in facts.values() if f['kind'] == 'comparison'), None)
    if pair:
        sections = [row['scoring'] for row in pair['data']['codes'].values()]
        total = sum(row['released_lines'] for row in sections)
        absent = sum(row['missing_id_lines'] for row in sections)
        add('Calculation', f'Across 97530 and 97110, {absent:,} of {total:,} published lines lacked '
            'usable servicing identifiers in the last three months. The cause remains unresolved.', [pair['id']])
    for row in hypotheses.get('checks', []):
        status = row['status']
        question = QUESTIONS.get(row.get('question'), 'Which competing explanation fits the evidence?')
        heading = {'contradicted':'Contrary evidence', 'supported':'Hypothesis'}.get(status,'Open questions')
        if status not in {'contradicted','supported','missing_evidence','inconclusive'}:
            raise IntegrityFailure('Unknown hypothesis state')
        kind = row['kind']
        label = kind.replace('_',' ') if kind in {
            'peer_trend','units','conversion','enrollment','caseload','modifiers','payment_trace',
            *rules.LEDGER, *(item[0] for item in rules.CAPACITY)} else 'evidence'
        purpose = row.get('code') if row.get('code') in series else 'Scope'
        add(heading, f"{purpose} · {label} — {status.replace('_',' ')}. {question}",
            row.get('evidence_refs') or ([] if status in {'contradicted','supported'} else primary))
    if packet['gaps']:
        add('Open questions', 'Some sources were unavailable. Review the evidence gaps before drawing conclusions.')
    for draft in requests:
        add('Unsent request', 'Request dated identifier crosswalks and missing-value definitions.'
            if draft.get('question') == 'identifiers' else
            'Request dated service counts, unit definitions and corrections for this period.',
            draft.get('evidence_refs') or primary)
    if payments.get('status') != 'reconciled':
        add('Limits', 'Final payment records remain unverified. No amount is inferred from counts.')
    if links.get('matches'):
        add('Limits', 'Review related cases separately. Shared attributes cannot establish responsibility.')
    add('Limits', 'Released lines alone cannot establish delivery of services, wrongdoing or loss.')
    return lines, series


def prepare(case, packet, hypotheses, requests, payments, links, quality, *, context=None):
    if (not verify(packet) or packet['case_id'] != case['case_id'] or packet['version'] != case['version']
            or not quality or quality['packet_id'] != packet['packet_id']
            or quality['digest'] != canonical_id('quality_report', {k:v for k,v in quality.items() if k!='digest'})
            or any(item['code'] in {'integrity','citation','scope'} for item in quality['checks'])):
        raise IntegrityFailure('A verified case packet is required')
    lines, series = _lines(packet, hypotheses, requests, payments, links)
    model = (_model(case,packet,series,context or {}) if not quality['blocked'] else
             dict(reason='blocked', model_version=None, trial_hash=None, suggestion=None))
    value = dict(template=TEMPLATE, prompt=TASK, packet_id=packet['packet_id'], quality_id=quality['digest'],
                 lines=lines, choices=CHOICES.copy(), **model,
                 metrics=dict(prepared=1, applicable=1, excluded=0, target_pct=90))
    return value | dict(brief_id=canonical_id(TEMPLATE,value))


def project(brief, *, blinded):
    if blinded or not brief:
        return None
    if brief.get('brief_id') != canonical_id(TEMPLATE,{k:v for k,v in brief.items() if k!='brief_id'}):
        raise IntegrityFailure('Invalid brief')
    return brief
