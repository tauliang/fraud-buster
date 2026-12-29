"""Protected, preregistered shadow replay. No change to any live model or cohort."""
from collections import Counter, defaultdict
from datetime import date, datetime
from math import sqrt
from statistics import median, stdev
from typing import Literal
from uuid import UUID

from pydantic import Field

from fraud_buster.cases.records import Scope, Strict
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.playbook.followup import Finding, Key, checkpoint, reconcile

POLICY = 'shadow-replay-v1'
STRATA = ('flagged','borderline','model_only','unflagged')
SUPPORTED = 'independently_supported'
KNOWN = {SUPPORTED,'explained'}


class Protocol(Strict):
    study_id: Key
    source_version: Key
    rule_version: Key
    candidate_version: Key
    classification: Literal['synthetic','investigator']
    scopes: list[Scope] = Field(min_length=1)
    training_groups: list[Key]
    training_end: str
    enrollment_start: str
    enrollment_end: str
    baseline_cutoff: str
    followup_cutoff: str
    minimum_per_stratum: int = Field(ge=2)
    minimum_per_subgroup: int = Field(ge=2)
    minimum_matched: int = Field(ge=2)
    reference_share: float = Field(ge=0,le=1)


class Sample(Strict):
    case_id: Key
    round_id: Key
    question_id: Key
    identity_group: Key
    subgroup: Key
    match_id: Key
    window_start: str
    window_end: str
    stratum: Literal['flagged','borderline','model_only','unflagged']
    probability: float = Field(gt=0,le=1)
    current: bool
    candidate: bool
    excluded: Key | None = None


class Minutes(Strict):
    case_id: Key
    match_id: Key
    measured_at: str
    routine_minutes: float = Field(gt=0,allow_inf_nan=False)
    exception_minutes: float = Field(ge=0,allow_inf_nan=False)
    correction_minutes: float = Field(ge=0,allow_inf_nan=False)


def _when(iso):
    t=datetime.fromisoformat(iso)
    if t.utcoffset() is None:
        raise ValueError('Study dates require time zones')
    return t


def _times(protocol, rows, measurements, *, assisted):
    output={}
    for raw in measurements:
        m=Minutes.model_validate(raw)
        captured=_when(m.measured_at)
        if (m.case_id in output or m.case_id not in rows or rows[m.case_id]['match_id']!=m.match_id or
                captured>_when(protocol['followup_cutoff']) or
                (captured>_when(protocol['baseline_cutoff'])) != assisted):
            raise ValueError('Duplicate, unmatched or out-of-period timing')
        output[m.case_id]=m.model_dump()|dict(total=m.routine_minutes+m.exception_minutes+m.correction_minutes)
    return output


def freeze(protocol, sample, baseline):
    """Freeze new episode-level samples and observed manual work before assistance."""
    p=Protocol.model_validate(protocol)
    if (not date.fromisoformat(p.training_end)<date.fromisoformat(p.enrollment_start)
            <=date.fromisoformat(p.enrollment_end)<=_when(p.baseline_cutoff).date()
            or _when(p.baseline_cutoff)>=_when(p.followup_cutoff) or p.rule_version==p.candidate_version):
        raise ValueError('Overlapping periods or identical versions')
    plan=p.model_dump()
    records=[Sample.model_validate(raw).model_dump() for raw in sample]
    for key in ('case_id','match_id','identity_group'):
        if len({r[key] for r in records})!=len(records):
            raise ValueError('Use one matched observation per provider group')
    training=set(p.training_groups)
    included={}
    for r in records:
        if (str(UUID(r['case_id']))!=r['case_id'] or str(UUID(r['round_id']))!=r['round_id']
                or (r['stratum']=='flagged') != r['current']
                or not p.enrollment_start<=r['window_start']<=r['window_end']<=p.enrollment_end
                or date.fromisoformat(r['window_start'])>date.fromisoformat(r['window_end'])
                or r['identity_group'] in training):
            raise ValueError('Invalid sample dates, assignment or training overlap')
        if not r['excluded']:
            included[r['case_id']]=r
    manual=_times(plan,included,baseline,assisted=False)
    if manual.keys()!=included.keys():
        raise ValueError('Each observation needs a manual baseline')
    payload=dict(policy=POLICY,protocol=plan,sample=records,baseline=manual)
    return payload|dict(digest=canonical_id(POLICY,payload))


def _label(rows, events, protocol):
    cutoff=_when(protocol['followup_cutoff'])
    groups=defaultdict(list)
    for event in sorted(events,key=lambda e:_when(e['received_at'])):
        received=_when(event['received_at'])
        if received>cutoff:
            continue
        finding=Finding.model_validate(event['finding'])
        if _when(finding.available_at)>cutoff:
            continue
        row=rows.get(finding.case_id)
        if (not row or finding.scope.model_dump() not in protocol['scopes']
                or finding.classification!=protocol['classification'] or finding.round_id!=row['round_id']
                or finding.question_id!=row['question_id'] or finding.effective_start>row['window_end']
                or finding.effective_end<row['window_start']):
            raise ValueError('Finding is outside the frozen observation')
        history=groups[finding.case_id]
        if reconcile(history,finding):
            history.append(dict(finding=finding,received_at=received,actor=event['actor']))
    delays=[]
    for cid,row in rows.items():
        history=groups[cid]
        status=checkpoint({row['question_id']:'study'},history,None,cutoff)['items'][0]['outcome']
        row['outcome']='missing_evidence' if status=='pending' else status
        if history:
            delays.append((history[-1]['received_at']-_when(history[-1]['finding'].available_at)).total_seconds()/86400)
    return median(delays) if delays else None


def _estimate(rows, success):
    # Inverse-probability estimate and approximate Wilson interval using Kish effective n.
    weights=[1/r['probability'] for r in rows]
    count=sum(success(r) for r in rows)
    if not rows:
        return dict(n=0,total=0,rate=None,interval_95=None)
    total=sum(weights)
    p=sum(w for r,w in zip(rows,weights,strict=True) if success(r))/total
    n=total**2/sum(w*w for w in weights)
    z=1.96
    center=(p+z*z/(2*n))/(1+z*z/n)
    half=z*sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return dict(n=count,total=len(rows),rate=p,interval_95=[max(0,center-half),min(1,center+half)])


def _arm(rows,name,minutes):
    selected=[r for r in rows if r[name]]
    precision=_estimate([r for r in selected if r['outcome'] in KNOWN],lambda r:r['outcome']==SUPPORTED)
    matched=[r for r in selected if r['case_id'] in minutes]
    effort=sum(minutes[r['case_id']]['total']/r['probability'] for r in matched)
    concerns=sum(1/r['probability'] for r in matched if r['outcome']==SUPPORTED)
    return dict(selected=len(selected),supported=precision['n'],precision=precision,
                known_false_positives=precision['total']-precision['n'],
                missed=sum(r['outcome']==SUPPORTED and not r[name] for r in rows),
                concerns_per_hour=60*concerns/effort if effort and len(matched)==len(selected) else None)


def _effort(measured, rows, manual, assisted):
    pairs=list(assisted)
    result=dict(status='insufficient_evidence',pairs=len(pairs),reduction=None,interval_95=None,
                manual_minutes=None,assisted_minutes=None,correction_minutes=None,exception_minutes=None)
    if not measured:
        return result
    base=[manual[k]['total']/rows[k]['probability'] for k in pairs]
    active=[assisted[k]['total']/rows[k]['probability'] for k in pairs]
    ratio=sum(active)/sum(base)
    # Paired ratio linearization, preserving the sampled unit as the cluster.
    residual=[a-ratio*b for a,b in zip(active,base,strict=True)]
    margin=1.96*sqrt(len(pairs))*stdev(residual)/sum(base)
    return result|dict(status='measured',reduction=1-ratio,interval_95=[1-ratio-margin,1-ratio+margin],
                       manual_minutes=sum(manual[k]['total'] for k in pairs),
                       assisted_minutes=sum(assisted[k]['total'] for k in pairs),
                       **{key:sum(assisted[k][key] for k in pairs)
                          for key in ('exception_minutes','correction_minutes')})


def evaluate(frozen, outcomes, assisted):
    if (frozen.get('policy')!=POLICY or
            frozen.get('digest')!=canonical_id(POLICY,{k:v for k,v in frozen.items() if k!='digest'})):
        raise IntegrityFailure('Frozen sample or protocol changed')
    p=frozen['protocol']
    records={r['case_id']:dict(r) for r in frozen['sample'] if not r['excluded']}
    observations=list(records.values())
    hours=_times(p,records,assisted,assisted=True)
    delay=_label(records,outcomes,p)
    counts=Counter(r['outcome'] for r in observations)
    strata=Counter(r['stratum'] for r in observations)
    reasons=[]
    if p['classification']!='investigator':
        reasons.append('synthetic')
    if min(strata[s] for s in STRATA)<p['minimum_per_stratum']:
        reasons.append('sparse_stratum')
    if len(hours)<p['minimum_matched'] or hours.keys()!=records.keys():
        reasons.append('incomplete_timing')
    if counts['missing_evidence'] or counts['unresolved']:
        reasons.append('incomplete_followup')
    current=_arm(observations,'current',frozen['baseline'])
    candidate=_arm(observations,'candidate',hours)
    subgroups={}
    for name in sorted({r['subgroup'] for r in observations}):
        items=[r for r in observations if r['subgroup']==name]
        losses=_estimate(items,lambda r:r['current'] and not r['candidate'] and r['outcome']==SUPPORTED)
        if losses['n']:
            reasons.append('subgroup_harm')
        if len(items)<p['minimum_per_subgroup']:
            reasons.append('sparse_subgroup')
        subgroups[name]=dict(additional_misses=losses['n'],estimate=losses)
    if (not candidate['concerns_per_hour'] or current['concerns_per_hour'] is None
            or candidate['concerns_per_hour']<=current['concerns_per_hour']
            or candidate['missed']>current['missed']):
        reasons.append('no_demonstrated_gain')
    controls=[r for r in observations if r['stratum']=='unflagged' and r['outcome'] in KNOWN]
    misses=_estimate(controls,lambda r:r['outcome']==SUPPORTED)
    prevalence=_estimate(observations,lambda r:r['current'])
    measured=not set(reasons).difference({'no_demonstrated_gain','subgroup_harm'})
    return dict(study_digest=frozen['digest'],as_of=p['followup_cutoff'],strata=dict(strata),
                excluded=len(frozen['sample'])-len(records),outcomes=dict(counts),median_delay_days=delay,
                coverage=_estimate(observations,lambda r:r['outcome'] not in {'missing_evidence','unresolved'}),
                controls=misses|dict(missed=misses['n'] if controls else None),subgroups=subgroups,
                drift=dict(current_share=prevalence['rate'],reference_share=p['reference_share'],
                           estimate=prevalence),current=current,candidate=candidate,
                effort=_effort(measured,records,frozen['baseline'],hours),
                recommendation='hold' if reasons else 'submit_for_review', reasons=sorted(set(reasons)),
                can_promote=False,required=['governance_approval','rollback_evidence'])
