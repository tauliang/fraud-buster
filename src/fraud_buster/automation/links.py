"""One-hop comparisons from active, independently authorized evidence only."""
from fastapi import Request
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fraud_buster.api.auth import principal
from fraud_buster.api.record_routes import bounded_json
from fraud_buster.automation.packet import _origin
from fraud_buster.cases.service import authorize,get_case,review_role
from fraud_buster.contracts.errors import Forbidden,StaleVersion

POLICY='relationships.v1'


def compare(a,b):
    if (not a['npi'] or not b['npi'] or a['program']!=b['program'] or a['role']!=b['role']):
        return None
    overlap=a['start']<=b['end'] and b['start']<=a['end']
    common=a['code']==b['code']
    if a['npi']==b['npi']:
        kind,priority='same provider',1
    elif a['edges'] & b['edges']:
        kind,priority='shared verified relationship',2
    elif common and overlap:
        kind,priority='similar procedure window',3
    else:
        return None
    limits=['A shared service or hub does not corroborate an allegation.']
    if not common:
        limits.append('Different procedures')
    if not overlap:
        limits.append('Nonoverlapping periods')
    return dict(kind=kind,priority=priority,reason=f"{a['code']} {a['start']}–{a['end']} and "
                f"{b['code']} {b['start']}–{b['end']}",shared_codes=[a['code']] if common else [],
                evidence_refs=[a['ref'],b['ref']],limitations=limits)


def _pins(case):
    edges={item['bundle_id'] for item in case.get('cluster_refs',[]) if item.get('bundle_id')}
    for pin,sub,window,_ in _origin(case):
        yield dict(npi=sub.get('npi'),code=sub['code'],program=sub['program'],role=sub['role'],
                   start=window['start_month'],end=window['end_month'],ref=pin['bundle_id'],
                   edges=edges,cohort=pin['scope']['cohort'],dataset=pin['scope']['dataset'])


def find(conn,case,actor):
    person=principal(actor)
    review_role(person)
    authorize(person,case)
    matches=[]
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT payload, (SELECT decision FROM automation_relationship r
                   WHERE r.case_id=%s AND r.other_id=c.case_id ORDER BY seq DESC LIMIT 1) AS decision
                   FROM review_case c WHERE c.case_id<>%s ORDER BY c.case_id""",(case['case_id'],case['case_id']))
        for row in cur:
            other=row['payload']
            try:
                authorize(person,other)
            except Forbidden:
                continue
            hits=[match for a in _pins(case) for b in _pins(other)
                  if a['dataset']==b['dataset'] and a['cohort']==b['cohort']
                  and (match:=compare(a,b))]
            if hits:
                best=min(hits,key=lambda hit:hit['priority'])
                matches.append(best|dict(case_id=other['case_id'],state=row['decision'] or 'suggested',
                        prior_disposition=other.get('disposition') if other['state']=='closed' else None))
    matches.sort(key=lambda hit:(hit['priority'],hit['case_id']))
    return dict(policy=POLICY,matches=matches[:20],status='partial' if len(matches)>20 else 'available',
                limitations=['At most 20 authorized cases in this cohort. Shared pins only. No inferred network.'])


def decide(conn,cid,actor,body):
    with conn.transaction():
        case=get_case(conn,cid,actor,lock=True)
        if actor['sub']!=case['assignee'] or case['state']=='closed':
            raise Forbidden('Only the active assignee can review a relationship')
        if case['version']!=body['expected_version']:
            raise StaleVersion('Refresh the case')
        if body['decision'] not in ('confirm','dismiss','correct') or not 1<=len(body['reason'].strip())<=1000:
            raise ValueError('Choose a decision and give a reason')
        choice=next((m for m in find(conn,case,actor)['matches'] if m['case_id']==body['other']),None)
        if not choice:
            raise Forbidden('Relationship unavailable')
        conn.execute("""INSERT INTO automation_relationship(case_id,other_id,decision,actor,reason,basis)
                    VALUES (%s,%s,%s,%s,%s,%s)""",(cid,body['other'],body['decision'],actor['sub'],
                    body['reason'],Jsonb(choice)))
        return body['decision']


def register_links(app,auth):
    @app.post('/v1/cases/{case_id}/automation/relationships')
    async def review(case_id:str,request:Request):
        actor=auth(request).model_dump()
        decision=decide(request.state.connection,case_id,actor,await bounded_json(request))
        return dict(contract_version=1,request_id=request.state.request_id,decision=decision)
