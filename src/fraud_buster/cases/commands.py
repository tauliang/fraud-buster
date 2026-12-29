"""Serialized, idempotent commands with approvals tied to material evidence."""
from copy import deepcopy
from fraud_buster.cases.records import material_records, verify_supplements, apply_record_command
from fraud_buster.cases.assessments import material_assessments, record_provider_assessment
from uuid import UUID
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fraud_buster.api.auth import principal
from fraud_buster.contracts.errors import Forbidden, StaleVersion, IdempotencyConflict, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.cases.service import get_case, review_role, pin_signal, insert_signal, event
from fraud_buster.cases.transitions import normalize, target
from fraud_buster.evidence.verify import verify_bundle
from fraud_buster.cases.cluster_cases import verify_cluster_refs
from fraud_buster.cases.independent import material_basis, invalidate_round, standalone, require_qualification, resolve_person, identity_namespace, _round
from fraud_buster.cases.provider_cases import pin_provider,insert_provider,verify_provider_refs


def basis(case, conclusion, evidence_refs):
    payload={'signals':case['signals'],'material_assertions':case['notes'],'requested_conclusion':conclusion,'evidence_refs':sorted(evidence_refs)}
    if case.get('cluster_refs'):payload.update(cluster_refs=case['cluster_refs'],cluster_assessments=case.get('cluster_assessments',[]))
    if case.get('provider_refs'):payload.update(provider_refs=case['provider_refs'])
    if case.get('oig_refs'):payload.update(oig_refs=case['oig_refs'])
    if case.get('oig_receipt'):payload.update(oig_receipt=case['oig_receipt'])
    payload.update(material_records(case))
    payload.update(material_assessments(case))
    return canonical_id('case_readiness',payload)


def apply_command(connection, case_id:str, actor:dict[str,object], command:dict[str,object], *, settings=None)->dict[str,object]:
    person=principal(actor);body=normalize(command);kind=body['type'];params=body['parameters']
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cursor:
        case=deepcopy(get_case(connection,case_id,actor,lock=True))
        administrator='administrator' in person.roles and kind in {'assign','unassign','set_priority'}
        if not administrator:
            review_role(person)
        material_before=material_basis(case)
        # Protected IDs cannot collide with generic events or reveal a private receipt.
        try:private_id=str(UUID(body['command_id']))
        except ValueError:private_id=None
        if private_id:
            cursor.execute('SELECT actor,namespace,round_id FROM independent_command WHERE case_id=%s AND command_id=%s',(case_id,private_id))
            private=cursor.fetchone()
            if private:
                _round(cursor,case,person,str(private['round_id']))
                if private['actor']!=person.sub or (settings and private['namespace']!=identity_namespace(settings)):
                    raise Forbidden('Command belongs to another identity')
                raise IdempotencyConflict('Command ID was already used')
        # Retry identity belongs to the originating actor, not a later assignee.
        cursor.execute('SELECT actor,body_hash,result FROM review_event WHERE case_id=%s AND command_id=%s',(case_id,body['command_id']))
        prior=cursor.fetchone()
        if prior:
            if prior['actor']!=person.sub:
                raise Forbidden('Command belongs to another identity')
            if prior['body_hash']!=canonical_id('case_command',body):
                raise IdempotencyConflict('Command ID was already used')
            return prior['result']
        if kind=='claim' and case['assignee']:
            raise IdempotencyConflict('Case already has an assignee')
        if kind not in {'approve_readiness','record_cluster_assessment','claim'} and case['assignee']!=person.sub and not administrator:
            raise Forbidden('Only the assigned reviewer can edit this case')
        if kind=='approve_readiness' and 'reviewer' not in person.roles:
            raise Forbidden('Reviewer role is required')
        if case['version']!=body['expected_version']:
            raise StaleVersion('Case version has changed')
        if kind in {'close','request_external_readiness','approve_readiness'}:
            from fraud_buster.automation.reassessment import require_current
            require_current(cursor,case)
            if case.get('oig_receipt'):
                from fraud_buster.oig import adjudication
                adjudication.require_current(cursor,case,person,settings)
        from fraud_buster.automation.routing import check_access, check_assignment, handoff
        if kind in {'assign','claim'}:
            check_assignment(cursor,settings,case,params.get('assignee',person.sub))
        if not administrator and kind in {'assign','claim','request_external_readiness','approve_readiness'}:
            binding = check_access(cursor,settings,case,person,reviewer=kind=='approve_readiness')
            if kind=='approve_readiness' and binding and case['readiness']:
                submitter = resolve_person(settings,case['readiness']['submitter'])
                if submitter['person_id']==binding['person_id']:
                    raise Forbidden('Readiness requires a distinct verified person')
        allowed={s['bundle_id'] for s in case['signals']}|{s['bundle_id'] for s in case.get('cluster_refs',[])}|{s['bundle_id'] for s in case.get('provider_refs',[])}
        allowed|={s['bundle_id'] for s in case.get('oig_refs',[])}
        allowed|={s['supplement_id'] for s in case.get('supplements',[])}
        if not set(body['evidence_refs'])<=allowed:
            raise ValueError('Evidence is not attached to this case')
        if kind in {'request_external_readiness','approve_readiness'} and (any(not verify_bundle(item['bundle']) for item in case['signals']) or not verify_cluster_refs(case) or not verify_provider_refs(case) or not verify_supplements(case)):
            raise IntegrityFailure('Readiness evidence is unavailable')
        qualification=None
        if standalone(case) and kind in {'request_external_readiness','approve_readiness'}:
            qualification=require_qualification(connection,case,actor,settings)
            submitter=resolve_person(settings,person.sub)
            if kind=='approve_readiness' and case['readiness']:
                cursor.execute('SELECT binding FROM independent_readiness_binding WHERE case_id=%s AND request_version=%s',(case_id,case['readiness'].get('request_version',0)))
                bound=cursor.fetchone()
                live_submitter=resolve_person(settings,case['readiness']['submitter'])
                if not bound or bound['binding']!=live_submitter:
                    raise Forbidden('Readiness submitter authority changed')
                if live_submitter['person_id']==submitter['person_id']:
                    raise Forbidden('A distinct verified person must approve readiness')
                if case['readiness'].get('independent_review')!=qualification:
                    raise IdempotencyConflict('Independent review round has changed')
        from fraud_buster.deep_dive.source import is_episode
        episode = any(is_episode(p['bundle']) for p in case.get('provider_refs', []))
        if episode and kind in {'close','request_external_readiness','approve_readiness'}:
            from fraud_buster.deep_dive.questions import guard_close
            guard_close(case, params.get('disposition'))
            from fraud_buster.deep_dive.workspace import operate
            if kind != 'approve_readiness' and not operate(connection,case_id,person,settings,closing=True):
                raise IdempotencyConflict('Current verification is required')
        if (episode or case.get('oig_refs')) and kind in {'attach_provider', 'attach_signal'}:
            raise IdempotencyConflict('The verified episode must remain a standalone case')
        if kind in {'request_external_readiness','approve_readiness'}:
            from fraud_buster.automation.preparation import guard_handoff
            guard_handoff(connection,case,actor,settings)
        state=target(case['state'],kind);record_material=False
        if kind in {'create_evidence_request','update_evidence_request','attach_supplement'}:
            record_material=apply_record_command(case,person,kind,params,settings)
        elif kind=='record_provider_assessment':
            if not verify_provider_refs(case) or not verify_supplements(case):
                raise IntegrityFailure('Assessment evidence is unavailable')
            record_provider_assessment(case,person,params)
            record_material=True
        elif kind=='record_cluster_assessment':
            if person.sub!=case['assignee'] and 'reviewer' not in person.roles:
                raise Forbidden('Independent reviewer role is required')
            from fraud_buster.cases.cluster_cases import record_member_review
            record_member_review(case,person,params)
        elif kind=='add_note':
            correction=params['corrects_sequence']
            if correction is not None and correction>case['last_event_sequence']:
                raise ValueError('Correction event is unavailable')
            case['notes'].append({'note':params['note'],'corrects_sequence':correction,'actor':person.sub,'sequence':case['version']+1})
        elif kind=='assign': case['assignee']=params['assignee']
        elif kind=='claim': case['assignee']=person.sub
        elif kind=='unassign': case['assignee']=''
        elif kind=='set_priority': case['priority']=params['priority']
        elif kind=='attach_signal':
            if params['signal_id'] in {s['signal_id'] for s in case['signals']}:
                raise IdempotencyConflict('Signal is already attached')
            item=pin_signal(connection,params['signal_id'],person)
            insert_signal(cursor,case_id,item,person.sub);case['signals'].append(item)
        elif kind=='attach_provider':
            if params['dossier_id'] in {s['dossier_id'] for s in case.get('provider_refs',[])}:
                raise IdempotencyConflict('Provider dossier is already attached')
            item=pin_provider(connection,params['dossier_id'],person)
            if is_episode(item['bundle']):
                raise IdempotencyConflict('Open the existing investigation for this episode')
            insert_provider(cursor,case_id,item,person.sub);case.setdefault('provider_refs',[]).append(item);case['provider_refs_version']=1
        elif kind=='close':
            if case['state']=='in_review' and not body['evidence_refs']:
                raise ValueError('Closing review requires supporting evidence')
            if params['disposition']=='duplicate':
                if not params['duplicate_case_id'] or UUID(params['duplicate_case_id'])==UUID(case['case_id']):
                    raise ValueError('Duplicate case reference is required')
                get_case(connection,params['duplicate_case_id'],actor)
            elif params['duplicate_case_id'] is not None:
                raise ValueError('Duplicate reference requires duplicate disposition')
            from fraud_buster.automation.preparation import guard_handoff
            guard_handoff(connection,case,actor,settings,decision=params)
            case['disposition']=params['disposition']
        elif kind=='request_external_readiness':
            case['approval_basis_hash']=basis(case,params['conclusion'],body['evidence_refs'])
            case['readiness']={'submitter':person.sub,'conclusion':params['conclusion'],'basis_hash':case['approval_basis_hash'],'evidence_refs':body['evidence_refs']}
            if qualification:
                case['readiness'].update(independent_review=qualification,request_version=case['version']+1)
                cursor.execute('INSERT INTO independent_readiness_binding(case_id,request_version,round_id,binding) VALUES(%s,%s,%s,%s)',(case_id,case['version']+1,qualification['round_id'],Jsonb(submitter)))
        elif kind=='approve_readiness':
            readiness=case['readiness']
            if readiness is None:
                raise IdempotencyConflict('Readiness was not requested')
            if readiness['submitter']==person.sub:
                raise Forbidden('Submitter cannot approve their own readiness request')
            if params['basis_hash']!=case['approval_basis_hash'] or basis(case,readiness['conclusion'],readiness['evidence_refs'])!=params['basis_hash']:
                raise IdempotencyConflict('Readiness evidence basis has changed')
        if material_before!=material_basis(case) or kind in {'return_to_review','reopen','close'}:
            invalidate_round(cursor,case)
        if record_material or kind in {'record_cluster_assessment','add_note','attach_signal','attach_provider','return_to_review','reopen','close'}:
            case['readiness']=None;case['approval_basis_hash']=None
            cursor.execute('UPDATE review_approval SET valid=false WHERE case_id=%s AND valid',(case_id,))
            if case['state']=='ready_for_external_review' and (record_material or kind in {'add_note','attach_signal','attach_provider'}): state='in_review'
        if kind=='reopen': case['disposition']=None
        before=case['version'];case['version']+=1;case['state']=state
        # Persist a digest-addressed command without duplicating uploaded bytes in audit.
        audit_params={k:v for k,v in params.items() if k!='content_base64'} if kind=='attach_supplement' else None
        result=event(cursor,case,person.sub,body,before,event_parameters=audit_params)
        if kind in {'assign','claim','unassign'}:
            handoff(cursor,settings,case,person.sub,body['reason'])
        if kind=='approve_readiness':
            cursor.execute('''INSERT INTO review_approval(approval_id,case_id,reviewer,submitter,case_version,basis_hash)
                VALUES(%s,%s,%s,%s,%s,%s)''',(result['event_id'],case_id,person.sub,case['readiness']['submitter'],result['version'],params['basis_hash']))
        return result
