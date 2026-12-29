"""Transactional intake. An alert is evidence, never a finding."""
from collections import Counter
from fastapi import Request
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fraud_buster.api.auth import principal
from fraud_buster.cases.service import authorize, create_case, event, get_case, insert_signal, pin_signal, review_role
from fraud_buster.contracts.errors import Forbidden, StaleVersion


def matches(left, right):
    keys=('dataset','program','provider_role','cohort')
    subject=left['subject']
    return bool(subject.get('npi') and subject==right['subject']
                and all(left['scope'][k]==right['scope'][k] for k in keys)
                and left['start_month']<=right['end_month'] and right['start_month']<=left['end_month'])


def _decide(conn, cur, actor, signal):
    person=principal(actor)
    sid=signal['signal_id']
    cur.execute("""SELECT payload FROM review_case WHERE EXISTS (
        SELECT FROM jsonb_array_elements(payload->'signals') pin
        WHERE pin->'signal'->'subject'=%s::jsonb) ORDER BY case_id FOR UPDATE""",
        (Jsonb(signal['subject']),))
    candidates=[]
    for case in cur.fetchall():
        case=case['payload']
        try:
            authorize(person,case)
        except Forbidden:
            continue
        if any(pin['signal_id']==sid for pin in case['signals']):
            return case['case_id'],'replay','same pinned signal'
        if any(matches(signal,pin['signal']) for pin in case['signals']):
            candidates.append(case)
    if not candidates:
        new=create_case(conn,actor,'intake-'+sid,dict(signal_ids=[sid],unassigned=True,
                        title='Review overlapping '+signal['subject']['code']+' alerts'))
        return new['case_id'],'created','first eligible window'
    if len(candidates)>1:
        return None,'held','multiple matching investigations'
    case=candidates[0]
    cid=case['case_id']
    if (case['state']!='open' or case['assignee'] or case.get('readiness') or case.get('provider_refs')
            or case.get('cluster_refs') or case.get('supplements') or len(case['signals'])>=32):
        return cid,'held','protected or active investigation'
    item=pin_signal(conn,sid,person)
    insert_signal(cur,cid,item,person.sub)
    _change(cur,case,person.sub,'attach_signal',sid,'same scoped subject and overlapping period',
            case['signals']+[item])
    return cid,'linked','same scoped subject and overlapping period'


def _change(cur,case,actor,action,sid,reason,items):
    version=case['version']
    event(cur,case|dict(version=version+1,signals=items),actor,
          dict(command_id=action+'-'+sid,type=action,reason=reason,
               evidence_refs=[sid],parameters={'signal_id':sid}),version)


def consume(conn, event_id, actor):
    person=principal(actor)
    person.require_action('analysis')
    review_role(person)
    with conn.transaction(),conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended('alert_intake',0))")
        cur.execute("""SELECT checkpoint FROM surveillance_run r JOIN snapshot_channel c
            ON c.channel_name=r.channel AND c.snapshot_id=r.snapshot_id
            WHERE event_id=%s AND r.mode='live' AND r.status='complete' FOR SHARE""",(event_id,))
        row=cur.fetchone()
        if not row:
            raise Forbidden('Inactive release')
        totals=Counter()
        for sid in row['checkpoint']['signals']:
            cur.execute('SELECT payload FROM signal WHERE signal_id=%s',(sid,))
            signal=cur.fetchone()['payload']
            person.require_scope(signal['scope'])
            cur.execute("SELECT action FROM automation_intake WHERE event_id=%s AND signal_id=%s AND action!='split'",
                        (event_id,sid))
            prior=cur.fetchone()
            if prior:
                action=prior['action']
            else:
                cid,action,reason=_decide(conn,cur,actor,signal)
                cur.execute("""INSERT INTO automation_intake(event_id,signal_id,case_id,action,reason,actor)
                            VALUES (%s,%s,%s,%s,%s,%s)""",(event_id,sid,cid,action,reason,person.sub))
            totals[action]+=1
        return dict(totals)


def history(conn,cid,actor):
    get_case(conn,cid,actor)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT action,i.reason,i.signal_id,r.policy,s.payload->>'start_month' AS start_month,
             s.payload->>'end_month' AS end_month FROM automation_intake i JOIN surveillance_run r USING(event_id)
             JOIN signal s USING(signal_id) WHERE i.case_id=%s ORDER BY seq""",(cid,))
        return cur.fetchall()


def split(conn,cid,actor,sid,version,reason):
    person=principal(actor)
    review_role(person)
    with conn.transaction(),conn.cursor(row_factory=dict_row) as cur:
        case=get_case(conn,cid,actor,lock=True)
        if version!=case['version']:
            raise StaleVersion('Refresh the case')
        if (case['state']!='open' or case['assignee'] not in ('',person.sub) or case.get('provider_refs')
                or not isinstance(reason,str) or not 1<=len(reason.strip())<=1000):
            raise Forbidden('Requires editable open case and rationale')
        cur.execute("SELECT event_id FROM automation_intake WHERE case_id=%s AND signal_id=%s AND action='linked'",(cid,sid))
        link=cur.fetchone()
        remaining=[i for i in case['signals'] if i['signal_id']!=sid]
        if not link or not remaining or len(remaining)==len(case['signals']):
            raise Forbidden('Only an active automatic link can be corrected')
        new=create_case(conn,actor,'split-'+sid,dict(signal_ids=[sid],unassigned=True,title='Separated alert'))
        _change(cur,case,person.sub,'split',sid,reason,remaining)
        cur.execute("""INSERT INTO automation_intake(event_id,signal_id,case_id,action,reason,actor)
                       VALUES (%s,%s,%s,'split',%s,%s)""",(link['event_id'],sid,cid,reason,person.sub))
        return new['case_id']




def register_intake(app,auth):
    @app.get('/v1/cases/{case_id}/windows')
    def windows(case_id:str,request:Request):
        return {'contract_version':1,'request_id':request.state.request_id,'items':history(request.state.connection,case_id,auth(request).model_dump())}

    @app.post('/v1/cases/{case_id}/windows/split')
    async def separate(case_id:str,request:Request):
        from fraud_buster.api.case_routes import bounded_json
        actor=auth(request).model_dump()
        data=await bounded_json(request)
        return {'contract_version':1,'request_id':request.state.request_id,'case_id':split(request.state.connection,case_id,actor,data['signal_id'],
                                data['expected_version'],data['reason'])}
