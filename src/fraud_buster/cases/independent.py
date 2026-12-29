"""Protected first passes; only an immutable two-submission disclosure releases opinions.

The application database credential and person authority are trusted. General case,
event and export workers never query opinion rows. Fixtures attest synthetic people
only; configuring this service does not establish actual reviewer availability.
"""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator
from fraud_buster.api.auth import principal
from fraud_buster.api.catalog import public
from fraud_buster.cases.service import authorize, get_case, review_role, event
from fraud_buster.cases.records import material_records
from fraud_buster.cases.assessments import material_assessments
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict, StaleVersion
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.cases.limits import Capacity, MAX_EXPORT_BYTES, export_budget

POLICY='case_scope_after_both_v1'
MAX_ROUNDS=100
MAX_RESOLUTIONS=20
QUESTION='Case-wide conclusion on the frozen material, including all recorded assessments'


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)

    @model_validator(mode='after')
    def text(self):
        if any(isinstance(v,str) and not v.strip() for v in self.__dict__.values()):
            raise ValueError('Text is required')
        return self


class PrivateCommand(Strict):
    command_id:str
    expected_version:int=Field(ge=1)

    @model_validator(mode='after')
    def identity(self):
        if str(UUID(self.command_id))!=self.command_id:
            raise ValueError('Canonical command UUID required')
        return self


class Start(PrivateCommand):
    reviewers:list[str]=Field(min_length=2,max_length=2)

    @model_validator(mode='after')
    def accounts(self):
        if any(not s.strip() or len(s)>256 for s in self.reviewers) or len(set(self.reviewers))!=2:
            raise ValueError('Two distinct accounts required')
        return self


class Submission(PrivateCommand):
    review_seconds:int | None=Field(default=None,ge=1,le=86400)
    outcome:Literal['supported_concern','explained','data_defect','unresolved']
    rationale:str=Field(min_length=1,max_length=10000)
    evidence_refs:list[str]=Field(min_length=1,max_length=100)


class Resolution(Submission):
    status:Literal['resolved','unresolved']

    @model_validator(mode='after')
    def conclusion(self):
        if self.status=='resolved' and self.outcome=='unresolved':
            raise ValueError('Resolved conclusion must be supported')
        return self


class Binding(Strict):
    namespace:str=Field(min_length=1,max_length=2000)
    sub:str=Field(min_length=1,max_length=256)
    person_id:str=Field(min_length=1,max_length=256)
    authority_id:str=Field(min_length=1,max_length=256)
    revision:str=Field(min_length=1,max_length=256)
    attestation_ref:str=Field(min_length=1,max_length=2000)
    verified_human:Literal[True]
    valid_from:str
    valid_until:str

    @model_validator(mode='after')
    def dates(self):
        start,end=(datetime.fromisoformat(v) for v in (self.valid_from,self.valid_until))
        if start.tzinfo is None or end.tzinfo is None or end<=start:
            raise ValueError('Bounded UTC validity required')
        return self


class AuthorityFile(Strict):
    contract_version:Literal[1]
    bindings:list[Binding]=Field(max_length=4096)


class FilePersonAuthority:
    """Operator-mounted JSON, reloaded on every use so revocation is immediate.

    resolve(namespace, sub) is also the trusted IdP adapter contract: return a
    Binding-compatible dict or None. It must never derive attestation from claims.
    File paths are server configuration only; there is no registration endpoint.
    """
    def __init__(self,path):
        self.path=Path(path)
        self._read()

    def _read(self):
        with self.path.open('rb') as stream:raw=stream.read(1024**2+1)
        if len(raw)>1024**2:
            raise ValueError('Person authority exceeds limit')
        entries=AuthorityFile.model_validate(json.loads(raw)).bindings
        keys=[(b.namespace,b.sub) for b in entries]
        if len(keys)!=len(set(keys)):
            raise ValueError('Duplicate person authority binding')
        return entries

    def resolve(self,namespace,sub):
        return next((b.model_dump() for b in self._read() if (b.namespace,b.sub)==(namespace,sub)),None)


def identity_namespace(settings):
    settings=settings or {}
    namespace=settings.get('oidc_issuer') if settings.get('auth_mode')=='oidc' else settings.get('person_identity_namespace')
    if not isinstance(namespace,str) or not namespace.strip():
        raise Forbidden('Trusted person authority is unavailable')
    return namespace


def resolve_person(settings,sub):
    namespace=identity_namespace(settings);authority=(settings or {}).get('person_authority')
    if authority is None:
        raise Forbidden('Verified human identity mapping is required')
    try:
        binding=Binding.model_validate(authority.resolve(namespace,sub)).model_dump()
        now=datetime.now(timezone.utc)
        if binding['namespace']!=namespace or binding['sub']!=sub or not datetime.fromisoformat(binding['valid_from'])<=now<datetime.fromisoformat(binding['valid_until']):
            raise ValueError('Invalid identity')
        return binding
    except (ValueError,TypeError,OSError,KeyError):
        raise Forbidden('Verified human identity mapping is unavailable or expired') from None


def material_snapshot(case):
    result={k:deepcopy(case[k]) for k in ('signals','notes','provider_refs_version','provider_refs','cluster_refs','cluster_assessments','oig_refs_version','oig_refs','oig_receipt') if k in case}
    result.update(material_records(case));result.update(material_assessments(case))
    return result


def material_basis(case):return canonical_id('independent_material',material_snapshot(case))


def standalone(case):
    return (case.get('provider_refs_version')==1 and bool(case.get('provider_refs'))
            or case.get('oig_refs_version')==1 and bool(case.get('oig_refs')))


def invalidate_round(cursor,case):
    cursor.execute('UPDATE independent_round SET retired_at=now() WHERE case_id=%s AND retired_at IS NULL RETURNING round_id',(case['case_id'],))
    row=cursor.fetchone()
    if row:case['independent_review']={'contract_version':1,'round_id':str(row['round_id']),'status':'invalidated'}


def _round(cursor,case,person,round_id):
    UUID(round_id)
    cursor.execute('SELECT * FROM independent_round WHERE case_id=%s AND round_id=%s',(case['case_id'],round_id))
    row=cursor.fetchone()
    if row is None:
        raise IdempotencyConflict('Independent round is unavailable')
    authorize(person,row['material'])
    return row


def _live(row,case,settings):
    if row['retired_at'] is not None or row['material_hash']!=material_basis(case):
        raise IdempotencyConflict('Independent material basis has changed; start a fresh round')
    from fraud_buster.automation.routing import eligible, policy
    if policy(settings):
        for participant in row['participants']:
            eligible(settings,case,{},participant['sub'],reviewer=True)
    bindings=[resolve_person(settings,b['sub']) for b in row['participants']]
    if bindings!=row['participants'] or len({b['person_id'] for b in bindings})!=2:
        raise Forbidden('Person authority changed; start a fresh round')
    return bindings


def _opinions(cursor,row):
    cursor.execute('SELECT record_id,slot,opinion,accepted_version,accepted_at FROM independent_submission WHERE round_id=%s ORDER BY slot',(row['round_id'],))
    submissions=cursor.fetchall()
    cursor.execute('SELECT record_id,binding,opinion,accepted_version,accepted_at FROM independent_resolution WHERE round_id=%s ORDER BY accepted_version',(row['round_id'],))
    return submissions,cursor.fetchall()


def _qualification(cursor,row,case,settings):
    reasons=[]
    from fraud_buster.evidence.verify import verify_bundle
    from fraud_buster.cases.cluster_cases import verify_cluster_refs
    from fraud_buster.cases.provider_cases import verify_provider_refs
    from fraud_buster.cases.records import verify_supplements
    if any(not verify_bundle(i['bundle']) for i in case.get('signals',[])) or not verify_cluster_refs(case) or not verify_provider_refs(case) or not verify_supplements(case):reasons.append('evidence_integrity_unavailable')
    try:_live(row,case,settings)
    except IdempotencyConflict:reasons.append('material_basis_stale')
    except Forbidden:reasons.append('human_identity_unqualified')
    if row['disclosed_at'] is None:
        return False,reasons+['awaiting_independent_submissions']
    submissions,resolutions=_opinions(cursor,row)
    if len(submissions)!=2:
        return False,reasons+['incomplete_submissions']
    outcomes=[s['opinion']['outcome'] for s in submissions]
    if outcomes[0]!=outcomes[1]:
        if not resolutions or resolutions[-1]['opinion']['status']!='resolved':reasons.append('unresolved_disagreement')
        else:
            binding=resolutions[-1]['binding']
            try:
                if resolve_person(settings,binding['sub'])!=binding or binding['person_id'] in {b['person_id'] for b in row['participants']}:
                    raise Forbidden('Changed adjudicator')
            except Forbidden:reasons.append('adjudicator_identity_unqualified')
    elif outcomes[0]=='unresolved':reasons.append('evidence_unresolved')
    return not reasons,reasons


def require_qualification(connection,case,actor,settings):
    """Standalone readiness uses live authority, never the cached state string."""
    person=principal(actor)
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('SELECT round_id FROM independent_round WHERE case_id=%s AND retired_at IS NULL',(case['case_id'],));active=cursor.fetchone()
        if not active:
            raise Forbidden('Qualified independent human review is required')
        row=_round(cursor,case,person,str(active['round_id']));qualified,_=_qualification(cursor,row,case,settings)
        if not qualified:
            raise Forbidden('Qualified independent human review is required')
        return {'round_id':str(row['round_id']),'material_hash':row['material_hash']}


def _retry(cursor,case,person,body,settings,operation,round_id):
    cursor.execute('SELECT * FROM independent_command WHERE case_id=%s AND command_id=%s',(case['case_id'],body['command_id']))
    prior=cursor.fetchone()
    if prior:
        _round(cursor,case,person,str(prior['round_id']))
        if prior['actor']!=person.sub or prior['namespace']!=identity_namespace(settings):
            raise Forbidden('Command belongs to another identity')
        if prior['body_hash']!=canonical_id('independent_command',{'operation':operation,'round_id':round_id,'body':body}):
            raise IdempotencyConflict('Command ID was already used')
        return prior['acknowledgement']
    cursor.execute('SELECT actor FROM review_event WHERE case_id=%s AND command_id=%s',(case['case_id'],body['command_id']))
    ordinary=cursor.fetchone()
    if ordinary:
        if ordinary['actor']!=person.sub:
            raise Forbidden('Command belongs to another identity')
        raise IdempotencyConflict('Command ID was already used')
    return None


def _record(cursor,case,person,body,settings,operation,round_id,record_id,status):
    before=case['version'];case['version']+=1
    case['independent_review']={'contract_version':1,'round_id':round_id,'status':status}
    safe={'command_id':body['command_id'],'type':'independent_'+operation,'expected_version':before,'reason':'Independent review '+operation+' recorded','evidence_refs':[],'parameters':{'round_id':round_id,'record_id':record_id,'status':status}}
    result=event(cursor,case,person.sub,safe,before)
    ack={'contract_version':1,'case_id':case['case_id'],'round_id':round_id,'record_id':record_id,'case_version':case['version'],'status':status}
    cursor.execute('INSERT INTO independent_command(case_id,command_id,round_id,namespace,actor,body_hash,acknowledgement,event_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',(case['case_id'],body['command_id'],round_id,identity_namespace(settings),person.sub,canonical_id('independent_command',{'operation':operation,'round_id':None if operation=='start' else round_id,'body':body}),Jsonb(ack),result['event_id']))
    return ack


def _version(case,body):
    if case['version']!=body['expected_version']:
        raise StaleVersion('Case version has changed')
    if case['state']!='in_review':
        raise IdempotencyConflict('Independent review requires an in-review case')


def start_independent_review(connection,case_id,actor,command,*,settings=None):
    person=principal(actor);review_role(person);body=Start.model_validate(command).model_dump()
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        case=deepcopy(get_case(connection,case_id,actor,lock=True))
        prior=_retry(cursor,case,person,body,settings,'start',None)
        if prior:
            return prior
        if person.sub!=case['assignee']:
            raise Forbidden('Only the assigned reviewer can start review')
        _version(case,body)
        from fraud_buster.automation.routing import check_access, check_reviewers
        check_access(cursor,settings,case,person)
        check_reviewers(cursor,settings,case,body['reviewers'])
        participants=[resolve_person(settings,sub) for sub in body['reviewers']]
        if participants[0]['person_id']==participants[1]['person_id']:
            raise Forbidden('Two distinct verified people are required')
        cursor.execute('SELECT count(*) AS count FROM independent_round WHERE case_id=%s',(case_id,))
        if cursor.fetchone()['count']>=MAX_ROUNDS:
            raise IdempotencyConflict('Independent round limit reached')
        invalidate_round(cursor,case)
        case['readiness']=None;case['approval_basis_hash']=None
        cursor.execute('UPDATE review_approval SET valid=false WHERE case_id=%s AND valid',(case_id,))
        identity=str(uuid4())
        cursor.execute('INSERT INTO independent_round(round_id,case_id,policy,material_hash,material,source_version,participants,started_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',(identity,case_id,POLICY,material_basis(case),Jsonb(material_snapshot(case)),case['version'],Jsonb(participants),person.sub))
        return _record(cursor,case,person,body,settings,'start',identity,identity,'awaiting_submissions')


def _decision(connection,case_id,round_id,actor,command,settings,resolution):
    person=principal(actor)
    if 'reviewer' not in person.roles:
        raise Forbidden('Reviewer role is required')
    body=(Resolution if resolution else Submission).model_validate(command).model_dump(exclude_none=True);operation='resolution' if resolution else 'submission'
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        case=deepcopy(get_case(connection,case_id,actor,lock=True));row=_round(cursor,case,person,round_id)
        from fraud_buster.automation.routing import check_access
        check_access(cursor,settings,case,person,reviewer=True)
        prior=_retry(cursor,case,person,body,settings,operation,round_id)
        if prior:
            return prior
        _version(case,body);participants=_live(row,case,settings)
        if case.get('oig_receipt'):
            from fraud_buster.oig import adjudication
            adjudication.require_current(cursor,case,person,settings)
        allowed={i['bundle_id'] for origin in ('signals','provider_refs','cluster_refs','oig_refs') for i in case.get(origin,[])}|{i['supplement_id'] for i in case.get('supplements',[])}
        if len(set(body['evidence_refs']))!=len(body['evidence_refs']) or not set(body['evidence_refs'])<=allowed:
            raise ValueError('Evidence is not attached to this case')
        for item in case.get('provider_refs', []):
            if item['bundle'].get('origin') == 'review_observation':
                from fraud_buster.playbook.review_packets import verify_review_packet
                if not body.get('review_seconds') or item['bundle_id'] not in body['evidence_refs']:
                    raise ValueError('Cite the selected observation and supply active review time')
                if not verify_review_packet(item['bundle']):
                    raise IdempotencyConflict('Frozen review evidence is unavailable')
        opinion={k:v for k,v in body.items() if k not in {'command_id','expected_version'}};identity=str(uuid4())
        submissions,resolutions=_opinions(cursor,row)
        if resolution:
            if row['disclosed_at'] is None or len(submissions)!=2 or submissions[0]['opinion']['outcome']==submissions[1]['opinion']['outcome']:
                raise IdempotencyConflict('Disclosed disagreement is required')
            binding=resolve_person(settings,person.sub)
            if binding['person_id'] in {p['person_id'] for p in participants}:
                raise Forbidden('A distinct third person must adjudicate')
            if resolutions and resolutions[-1]['opinion']['status']=='resolved':
                raise IdempotencyConflict('Disagreement already resolved')
            if len(resolutions)>=MAX_RESOLUTIONS:
                raise IdempotencyConflict('Resolution limit reached')
            cursor.execute('INSERT INTO independent_resolution(record_id,round_id,binding,opinion,accepted_version) VALUES(%s,%s,%s,%s,%s)',(identity,round_id,Jsonb(binding),Jsonb(opinion),case['version']+1))
            status='resolution_recorded'
        else:
            slots=[i for i,b in enumerate(participants) if b['sub']==person.sub]
            if not slots:
                raise Forbidden('Only a bound reviewer may submit')
            slot=slots[0]
            if any(s['slot']==slot for s in submissions):
                raise IdempotencyConflict('First pass is immutable')
            cursor.execute('INSERT INTO independent_submission(record_id,round_id,slot,opinion,accepted_version) VALUES(%s,%s,%s,%s,%s)',(identity,round_id,slot,Jsonb(opinion),case['version']+1))
            status='comparison_available' if submissions else 'awaiting_submissions'
            if submissions:cursor.execute('UPDATE independent_round SET disclosed_at=now() WHERE round_id=%s',(round_id,))
        return _record(cursor,case,person,body,settings,operation,round_id,identity,status)


def submit_independent_review(connection,case_id,round_id,actor,command,*,settings=None):
    return _decision(connection,case_id,round_id,actor,command,settings,False)


def resolve_disagreement(connection,case_id,round_id,actor,command,*,settings=None):
    return _decision(connection,case_id,round_id,actor,command,settings,True)


def _public_binding(binding):
    # Operator attestations may name private files. Never serialize their location.
    return {k:binding[k] for k in ('sub','person_id','authority_id','revision','verified_human','valid_from','valid_until')}


def independent_preflight(connection,case_id,actor,*,budget_bytes=MAX_EXPORT_BYTES):
    """Authorize frozen scopes and bound reads before materializing opinion/basis JSON."""
    person=principal(actor);budget=export_budget(budget_bytes)
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('SELECT count(*) AS count FROM independent_round WHERE case_id=%s',(case_id,))
        count=cursor.fetchone()['count']
        if count>MAX_ROUNDS:
            raise IdempotencyConflict('Independent history exceeds the complete-view limit')
        cursor.execute('SELECT case_worklist_scopes(material) AS scopes FROM independent_round WHERE case_id=%s',(case_id,))
        for row in cursor.fetchall():
            if not row['scopes']:
                raise Forbidden('Independent source scopes are unavailable')
            for scope in row['scopes']:person.require_scope(scope)
        cursor.execute("""SELECT COALESCE(sum(octet_length(participants::text) + octet_length(case_worklist_scopes(material)::text) +
            CASE WHEN disclosed_at IS NULL THEN 0 ELSE octet_length(material::text) +
            COALESCE((SELECT sum(octet_length(opinion::text)) FROM independent_submission s WHERE s.round_id=r.round_id),0) +
            COALESCE((SELECT sum(octet_length(opinion::text)+octet_length(binding::text)) FROM independent_resolution a WHERE a.round_id=r.round_id),0)
            END),0) AS bytes FROM independent_round r WHERE case_id=%s""",(case_id,))
        size=int(cursor.fetchone()['bytes'])+count*8192+1024
        if size>budget:
            raise Capacity('Independent review exceeds the input budget')
        return size


def _viewer_action(cursor, row, result, binding):
    """Offer only the caller's next decision on a live, verified round."""
    participants = row['participants']
    reasons = result['block_reasons']
    if reasons == ['awaiting_independent_submissions'] and binding in participants:
        # Check only this account's immutable submission. No opinion or counts
        # are read, including whether the other reviewer has acted.
        cursor.execute('SELECT 1 FROM independent_submission WHERE round_id=%s AND slot=%s',
                       (row['round_id'], participants.index(binding)))
        if cursor.fetchone() is None:
            return 'submit'
    if (reasons == ['unresolved_disagreement'] and len(result['resolutions']) < MAX_RESOLUTIONS
            and binding['person_id'] not in {p['person_id'] for p in participants}):
        return 'adjudicate'
    return None


def independent_review_view(connection,case_id,actor,*,settings=None,budget_bytes=MAX_EXPORT_BYTES,
                            include_viewer_action=False):
    # Every material/protocol writer takes this same case lock. Hold it through
    # scope authorization, byte preflight and complete disclosure materialization.
    with connection.transaction():
        person=principal(actor);case=get_case(connection,case_id,actor,lock=True)
        independent_preflight(connection,case_id,actor,budget_bytes=budget_bytes)
        try:
            binding = resolve_person(settings, person.sub)
        except Forbidden:
            binding = None
        # Only the protected interactive GET opts in. Export snapshots must
        # remain independent of the account requesting them.
        actionable = (include_viewer_action and binding is not None and 'reviewer' in person.roles
                      and case['state'] == 'in_review')
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute('SELECT round_id,policy,source_version,material_hash,participants,disclosed_at,retired_at,case_worklist_scopes(material) AS scopes FROM independent_round WHERE case_id=%s ORDER BY started_at DESC',(case_id,));rows=cursor.fetchall();rounds=[]
            for row in rows:
                qualified,reasons=_qualification(cursor,row,case,settings)
                result={'round_id':str(row['round_id']),'policy':row['policy'],'required_scopes':row['scopes'],'question':QUESTION,'source_case_version':row['source_version'],'internal_material_hash':row['material_hash'],'qualified':qualified,'block_reasons':reasons,'stale':bool(row['retired_at']) or row['material_hash']!=material_basis(case) or any(r.endswith('unqualified') for r in reasons),'status':'invalidated' if row['retired_at'] else 'comparison_available' if row['disclosed_at'] else 'awaiting_submissions'}
                if row['disclosed_at'] is not None:
                    submissions,resolutions=_opinions(cursor,row)
                    cursor.execute('SELECT material FROM independent_round WHERE round_id=%s',(row['round_id'],))
                    result['frozen_material']=public(cursor.fetchone()['material'])
                    result['public_material_hash_version']=1
                    result['public_material_hash']=canonical_id('independent_public_material_v1',result['frozen_material'])
                    if resolutions:result['status']='resolution_recorded'
                    result.update(disclosed_at=row['disclosed_at'].isoformat(),participants=[_public_binding(b) for b in row['participants']],submissions=[dict(record_id=str(s['record_id']),slot=s['slot'],**s['opinion'],accepted_version=s['accepted_version']) for s in submissions],resolutions=[dict(record_id=str(r['record_id']),binding=_public_binding(r['binding']),**r['opinion'],accepted_version=r['accepted_version']) for r in resolutions],agreement=submissions[0]['opinion']['outcome']==submissions[1]['opinion']['outcome'])
                if actionable and result['round_id'] == case.get('independent_review', {}).get('round_id'):
                    action = _viewer_action(cursor, row, result, binding)
                    if action:
                        result['viewer_action'] = action
                rounds.append(result)
        result={'contract_version':1,'policy':POLICY,'case_id':case_id,'case_version':case['version'],'human_identity_eligible':binding is not None,'rounds':rounds}
        if len(json.dumps(result,ensure_ascii=False).encode('utf-8'))>budget_bytes:
            raise Capacity('Independent review exceeds the output budget')
        return result
