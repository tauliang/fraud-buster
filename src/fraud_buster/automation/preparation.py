"""Prepare versioned, scoped evidence. Reading a stale packet never refreshes authority."""
from fastapi import Request
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fraud_buster.api.auth import principal
from fraud_buster.api.catalog import CatalogReads, public
from fraud_buster.automation import intake, packet, hypotheses, inputs, requests, payments, links, routing, reassessment, quality, brief
from fraud_buster.cases.service import get_case, review_role
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id


def prepare(conn, cid, actor, context):
    with conn.transaction():
        case=get_case(conn,cid,actor,lock=True)
        ctx=context | {'case_id':cid,'actor':actor,'case':case,'owner':case['assignee']}
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('''SELECT payload FROM automation_packet WHERE case_id=%s
                           ORDER BY created_at DESC LIMIT 1''',(cid,))
            prior=cur.fetchone()
        previous=prior['payload'] if prior else {}
        ctx['previous']=previous.get('packet')
        ctx=inputs.with_supplements(case,ctx)
        evidence=packet.build(case,ctx)
        data=dict(case_id=cid,version=case['version'],packet=evidence)
        report=payments.reconcile(ctx)
        data["payments"]=payments.summary(report)
        data["hypotheses"]=hypotheses.evaluate(evidence,payments=report if report['evidence_refs'] else None)
        data["requests"]=requests.prepare(evidence,data["hypotheses"],ctx)
        data["links"]=links.find(conn,case,actor)
        report_args=[case,evidence,data['hypotheses'],data['requests'],data['payments'],data['links']]
        baseline=previous.get('quality')
        data['quality']=quality.check(*report_args,context={'previous':baseline})
        if baseline and baseline.get('packet_id')==evidence['packet_id']:
            # Preserve resolved IDs on an exact replay of a changed packet.
            if data['quality']['checks']==baseline.get('checks') and baseline.get('resolved'):
                data['quality']=baseline
        try:
            data['brief']=brief.prepare(*report_args,data['quality'],context=ctx)
        except IntegrityFailure:
            data['brief']=None
        digest=canonical_id('preparation',data)
        data['digest']=digest
        conn.execute("""INSERT INTO automation_packet(case_id,version,digest,payload)
            VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",(cid,case['version'],digest,Jsonb(data)))
        return data


def latest(conn,case_id,actor,settings=None,*,validation_only=False):
    person=principal(actor)
    review_role(person)
    case=get_case(conn,case_id,actor)
    if not validation_only and case.get('provider_refs') and case['assignee']!=person.sub:
        return None
    with conn.cursor(row_factory=dict_row) as cur:
        # Withhold all prepared conclusions while either first pass remains sealed.
        # This also covers reviewers with multiple accounts.
        cur.execute("""SELECT 1 FROM independent_round WHERE case_id=%s
                     AND retired_at IS NULL AND disclosed_at IS NULL""",(case_id,))
        if cur.fetchone():
            return None
        cur.execute("""SELECT payload,digest FROM automation_packet WHERE case_id=%s AND version=%s
            ORDER BY created_at DESC LIMIT 1""",(case_id,case['version']))
        row=cur.fetchone()
    if not row:
        return None
    data=row['payload']
    if (canonical_id('preparation',{k:v for k,v in data.items() if k!='digest'})!=row['digest']
            or data['digest']!=row['digest'] or not packet.verify(data['packet'])):
        raise IntegrityFailure('Prepared case failed verification')
    for fact in data['packet']['facts']:
        for scope in fact['scopes']:
            person.require_scope(scope)
        if fact['kind']=='paired':
            if settings is None:
                raise Forbidden('Live paired evidence approval is required')
            current = inputs.receipts(conn,case,actor,settings)
            if fact['dependencies'] != [r.edition().evidence_id for r in current['paired_records']]:
                raise Forbidden('The paired records have changed. Refresh the investigation.')
    if 'links' in data:
        visible=links.find(conn,case,actor)
        if data['links']!=visible:
            # A cached sentence about another case can disclose its existence.
            data['brief']=None
        data['links']=visible
    return data


def observations(conn,snapshot,actor):
    publication=CatalogReads(conn).snapshot(snapshot,principal(actor))
    rows={}
    for unit in publication['evaluation']['units']:
        npi,program,code=unit['subject']
        ev=unit['evaluation']
        for period in ('baseline','scoring'):
            for month,value in zip(ev[period+'_months'],ev[period+'_counts'],strict=True):
                if value is not None:
                    rows[npi,program,code,month]=dict(npi=npi,program=program,code=code,month=month,count=value)
    return list(rows.values())


def dispatch(conn,event_id,actor,settings):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT DISTINCT i.case_id,r.snapshot_id FROM automation_intake i
            JOIN surveillance_run r USING(event_id) JOIN review_case c USING(case_id)
            WHERE event_id=%s AND i.action IN ('created','linked','replay') AND c.state!='closed'
            ORDER BY i.case_id""",(event_id,))
        work=cur.fetchall()
    if not work:
        return 0
    rows=observations(conn,work[0]['snapshot_id'],actor)
    for item in work:
        cid=str(item['case_id'])
        routing.route(conn,cid,actor,settings=settings)
        reassessment.observe(conn,cid,actor,settings.get('editions',{}).get(cid,[]),settings=settings)
        prepare(conn,cid,actor,dict(as_of=settings['as_of'],observations=rows,
                                     sources=settings.get('case_sources',{}).get(cid,{}),
                                     draft_trial_file=settings.get('draft_trial_file'),
                                     custodians=settings.get('custodians',{})))
    return len(work)


def register_preparation(app,auth):
    @app.get('/v1/cases/{case_id}/automation')
    def read(case_id:str,request:Request):
        actor=auth(request).model_dump()
        conn=request.state.connection
        with conn.transaction():
            case=get_case(conn,case_id,actor,lock=True)
            data=latest(conn,case_id,actor,app.state.settings)
            if data:
                data['editable']=case['assignee']==actor['sub'] and case['state']=='in_review'
                data['brief']=brief.project(data.get('brief'),blinded=False)
            return dict(contract_version=1,request_id=request.state.request_id,
                        windows=intake.history(conn,case_id,actor),**public(data or {}))


def guard_handoff(conn,case,actor,settings=None,*,decision=None):
    # Recheck evidence inside the command transaction, even between scheduled ticks.
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute('SELECT 1 FROM automation_packet WHERE case_id=%s LIMIT 1',(case['case_id'],))
        if not cur.fetchone():
            return
    data=latest(conn,case['case_id'],actor,settings,validation_only=True)
    if not data:
        raise IntegrityFailure('A current preparation is required. Refresh the packet.')
    ctx={'handoff':True}
    if decision:
        ctx.update(disposition=decision['disposition'],duplicate_case_id=decision.get('duplicate_case_id'),
                   duplicate_verified=decision['disposition']=='duplicate')
    quality.require(quality.check(case,data['packet'],data['hypotheses'],data['requests'],
                                  data['payments'],data['links'],context=ctx))
