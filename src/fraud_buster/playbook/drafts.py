"""Local, structured drafting exercise. Only the renderer can write prose."""
from dataclasses import asdict, dataclass, field
from types import MappingProxyType
import re
from statistics import median
from typing import Callable, Literal

from fraud_buster.contracts.errors import CapabilityBlocked, Forbidden
from fraud_buster.contracts.identity import canonical_id

TASK = 'summary_and_request_v1'

Focus = Literal['units', 'mix']


@dataclass(frozen=True, slots=True)
class Facts:
    bundle_id: str
    revision_id: str
    code: str
    start: str
    end: str
    twice_median: int
    minimum: int


def proposal(facts: Facts) -> dict:
    """Offline stand-in for exercising the candidate contract, not a trained model."""
    return asdict(facts) | {'focus': 'units' if 2 * facts.minimum > facts.twice_median else 'mix'}


@dataclass(frozen=True)
class Trial:
    approved: dict[str, str]
    generate: Callable[[Facts], dict] = proposal
    version: str = 'offline-example-v1'
    trial_id: str = 'synthetic-walkthrough'
    trial_hash: str = field(init=False)

    def __post_init__(self):
        # Copy the operator manifest before hashing so later edits cannot change
        # what this trial authorized. New manifests always create a new basis.
        frozen = dict(self.approved)
        object.__setattr__(self, 'approved', MappingProxyType(frozen))
        object.__setattr__(self, 'trial_hash', canonical_id('draft_protocol_v1', dict(
            trial_id=self.trial_id, approved=frozen, generator=self.version, task=TASK)))


def exhibit(case, trial):
    if len(case.get('provider_refs', [])) != 1 or case.get('signals') or case.get('cluster_refs'):
        raise Forbidden('A single approved provider exhibit is required')
    bundle = case['provider_refs'][0]['bundle']
    if trial.approved.get(bundle['bundle_id']) not in ('synthetic', 'public'):
        raise Forbidden('This exhibit has no current trial approval')
    if any(s.get('conflicts') for s in case.get('supplements', [])):
        raise CapabilityBlocked('Resolve evidence conflicts before drafting')
    # Only original, independently verified fields. Never pass user text, titles,
    # assessments, provider identity, selection, attachments or opinions to the model.
    calc = bundle['calculation']
    base, final = calc['baseline_counts'], calc['scoring_counts']
    months, code = calc['scoring_months'], bundle['subject']['code']
    if (len(base) != 6 or len(final) != 3 or len(months) != 3
            or any(type(x) is not int or x < 0 for x in base + final)
            or not re.fullmatch(r'[A-Z0-9]{1,10}', code)
            or any(not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', m) for m in months)):
        raise CapabilityBlocked('The approved exhibit cannot support a complete comparison')
    return Facts(bundle['bundle_id'], bundle['source']['revision_id'], code, months[0], months[-1],
                 sum(sorted(base)[2:4]), min(final))


def verify(candidate, facts) -> Focus:
    """A candidate can choose one question, never supply its own prose or figures."""
    expected = asdict(facts)
    if (type(candidate) is not dict or candidate.keys() != expected.keys() | {'focus'}
            or type(candidate['focus']) is not str or candidate['focus'] not in ('units', 'mix')
            or any(type(candidate[k]) is not type(v) or candidate[k] != v for k, v in expected.items())):
        raise ValueError('Unsupported statement or citation')
    return candidate['focus']


def render(facts, focus):
    middle = str(facts.twice_median // 2) + ('.5' if facts.twice_median % 2 else '')
    options = {
        'units': ('Did reporting units change during this window?',
                  'Request dated billing guidance and a reporting-unit crosswalk for the comparison period. '
                  'Check whether applying one definition explains the counts.'),
        'mix': ('Did a change in service mix or billing consolidation explain the pattern?',
                'Request a dated aggregate service-mix breakdown and billing consolidation history. '
                'Compare the counts on a consistent organizational basis.'),
    }
    question, request = options[focus]
    return dict(observation=f'For {facts.code}, the lowest monthly released-line count from {facts.start} '
                            f'through {facts.end} was {facts.minimum}. The prior six-month median was {middle}.',
                citation=dict(bundle_id=facts.bundle_id, revision_id=facts.revision_id),
                alternatives='Reporting units, service mix or billing consolidation could affect these counts.',
                question=question, request=request)


def summarize(rows):
    """Paired public tasks only. Test data can exercise the code but cannot qualify a pilot."""
    all_rows = list(rows)
    protocols = {(r['trial_hash'], r['generator'], r['task']) for r in all_rows}
    if len(protocols) > 1:
        raise ValueError('Cannot pool draft trial protocols')

    def observation(row):
        return row['basis'], row['exhibit'], row['version']

    rows = [r for r in all_rows if r['classification'] == 'public']
    arms = ('template', 'assistant')
    if len({(observation(r),r['arm']) for r in rows}) != len(rows):
        raise ValueError('Duplicate trial observation')
    paired = set.intersection(*({observation(r) for r in rows if r['arm'] == a and r['outcome'] == 'accept'}
                                for a in arms))
    report = dict(paired_tasks=len(paired), status='unavailable', enabled=False)
    report['synthetic_tasks'] = len(all_rows) - len(rows)
    report['safety_failures'] = sum(bool(r.get('disclosure') or r.get('unsupported') or r.get('citation_error')
        or r['outcome'] in ('invalid_candidate','service_failure')) for r in all_rows)
    blocked = bool(report['safety_failures'])
    for arm in arms:
        tasks = [r for r in rows if r['arm'] == arm]
        seconds = [r['seconds'] for r in tasks if observation(r) in paired and r['outcome'] == 'accept']
        report[arm] = dict(tasks=len(tasks), median_seconds=median(seconds) if seconds else None,
                           corrections=sum(r.get('corrected', False) for r in tasks),
                           unsupported=sum(r.get('unsupported', False) for r in tasks),
                           citation_errors=sum(r.get('citation_error', False) for r in tasks),
                           disclosures=sum(r.get('disclosure', False) for r in tasks),
                           rejected=sum(r['outcome'] != 'accept' for r in tasks))
        if any(report[arm][key] for key in ('unsupported','citation_errors','disclosures','rejected')):
            blocked = True
    if blocked:
        report['status'] = 'blocked'
    elif paired and len(rows) == 2 * len(paired):
        improvement = report['assistant']['median_seconds'] < report['template']['median_seconds']
        report['status'] = 'eligible_for_review' if improvement else 'blocked'
    return report
