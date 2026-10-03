"""Scoped, append-only human link decisions with atomic reference invalidation."""
from typing import Annotated, Literal
from pydantic import Field, StrictInt, model_validator
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fiscal_sentry.api.auth import principal
from fiscal_sentry.api.catalog import NotFound
from fiscal_sentry.contracts.errors import CapabilityBlocked, Forbidden, IdempotencyConflict, IntegrityFailure, StaleVersion
from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.curation.common import npi
from fiscal_sentry.linkage.contracts import (Hash, Observation, Strict, Text, Version, read_evidence, verified_observation)
from fiscal_sentry.pipelines.invalidation import LinkGraph, plan_link_invalidation
from fiscal_sentry.quality.contracts import Scope
from fiscal_sentry.storage.artifacts import ArtifactManifest


class Proposal(Strict):
    contract_version: Version
    proposal_version: Version
    proposal_id: Hash
    view_key: Hash
    activation: Literal['fixture','live']
    basis: Literal['manual_fixture']
    scope: Scope
    observations: Annotated[list[Observation],Field(min_length=2,max_length=2)]
    policy_hash: Hash
    config_hash: Hash
    dependencies: LinkGraph
    evidence: ArtifactManifest

    @model_validator(mode='after')
    def validate_identity(self):
        scope={k:getattr(self.scope,k) for k in ('dataset','program','provider_role','cohort')}
        if self.view_key!=canonical_id('identity_view_scope',scope):raise ValueError('Identity-view scope mismatch')
        if self.observations[0].record_id==self.observations[1].record_id:raise ValueError('Link requires distinct observations')
        if any(o.scope!=self.scope or o.activation!=self.activation for o in self.observations):
            raise ValueError('Proposal observation scope/activation mismatch')
        if self.proposal_id!=canonical_id('link_proposal',self.model_dump(exclude={'proposal_id'})):
            raise ValueError('Proposal identity does not match immutable inputs')
        return self


class ProposalRef(Strict):
    proposal_id: Hash
    proposal_hash: Hash


class Decision(Strict):
    command_id: Text
    expected_view_version: Annotated[StrictInt,Field(ge=0,le=1000000)]
    choice: Literal['accept','reject']
    reason: Annotated[str,Field(min_length=1,max_length=4096)]

    @model_validator(mode='after')
    def reason_required(self):
        if not self.reason.strip():raise ValueError('A reason is required')
        return self


def _verify(proposal):
    p=Proposal.model_validate(proposal)
    if p.activation!='fixture':raise CapabilityBlocked('Live enriched linkage is not qualified')
    for observation in p.observations:verified_observation(observation.model_dump())
    if canonical_json(read_evidence(p.evidence.model_dump()))!=canonical_json(p.model_dump(exclude={'evidence','proposal_id'})):
        raise IntegrityFailure('Proposal differs from its frozen evidence')
    # Validate DAG shape even before accepting a proposal, without mutating analytics.
    plan_link_invalidation('0'*64,'0'*64,p.dependencies.model_dump())
    return p


def _scope(person,p):
    person.require_action('read');person.require_scope(p.scope.model_dump())


def register_link_proposal(connection,actor:dict[str,object],proposal:dict[str,object])->dict[str,object]:
    """Trusted scoped operator registration; intentionally no HTTP generation endpoint."""
    who=principal(actor)
    if 'administrator' not in who.roles:raise Forbidden('Operator role is required to register fixture proposals')
    p=_verify(proposal);_scope(who,p)
    payload=p.model_dump();digest=canonical_id('registered_link_proposal',payload)
    initial={'contract_version':1,'view_key':p.view_key,'version':0,'links':[],'source_identifiers_modified':False}
    initial_hash=canonical_id('identity_view',initial)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)',(int(p.view_key[:15],16),))
        cursor.execute('INSERT INTO link_proposal(proposal_id,proposal_hash,view_key,payload) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                       (p.proposal_id,digest,p.view_key,Jsonb(payload)))
        cursor.execute('SELECT proposal_hash FROM link_proposal WHERE proposal_id=%s',(p.proposal_id,))
        if cursor.fetchone()['proposal_hash']!=digest:raise IdempotencyConflict('Proposal identity conflicts with recorded inputs')
        cursor.execute('INSERT INTO identity_view_version(view_key,version,view_hash,parent_hash,payload) VALUES(%s,0,%s,NULL,%s) ON CONFLICT DO NOTHING',
                       (p.view_key,initial_hash,Jsonb(initial)))
        cursor.execute('INSERT INTO identity_view_head(view_key,version,view_hash) VALUES(%s,0,%s) ON CONFLICT DO NOTHING',(p.view_key,initial_hash))
    return {'contract_version':1,'proposal_id':p.proposal_id,'proposal_hash':digest,'view_key':p.view_key,'activation':'fixture'}


def _load(cursor,person,proposal_id):
    cursor.execute('SELECT payload,proposal_hash FROM link_proposal WHERE proposal_id=%s',(proposal_id,))
    row=cursor.fetchone()
    if row is None:raise NotFound('Link proposal is unavailable')
    p=Proposal.model_validate(row['payload']);_scope(person,p)
    if canonical_id('registered_link_proposal',p.model_dump())!=row['proposal_hash']:
        raise IntegrityFailure('Registered proposal hash differs')
    return p,row['proposal_hash']


def get_link_proposal(connection,actor:dict[str,object],proposal_id:str)->dict[str,object]:
    from pydantic import TypeAdapter
    TypeAdapter(Hash).validate_python(proposal_id)
    who=principal(actor)
    with connection.cursor(row_factory=dict_row) as cursor:
        p,digest=_load(cursor,who,proposal_id);_verify(p.model_dump())
        cursor.execute('SELECT version,view_hash FROM identity_view_head WHERE view_key=%s',(p.view_key,))
        head=cursor.fetchone()
    return {'contract_version':1,'proposal_id':p.proposal_id,'proposal_hash':digest,'proposal_version':p.proposal_version,
            'activation':p.activation,'scope':p.scope.model_dump(),'observations':[o.model_dump() for o in p.observations],
            'policy_hash':p.policy_hash,'config_hash':p.config_hash,'current_view_version':head['version'],
            'current_view_hash':head['view_hash'],'evidence_hash':p.evidence.sha256,
            'probabilistic_linkage_status':'blocked','generation_reason':'verified_enrichment_unavailable'}


def record_link_decision(connection,actor:dict[str,object],proposal:dict[str,object],decision:dict[str,object])->dict[str,object]:
    who=principal(actor)
    if 'reviewer' not in who.roles:raise Forbidden('Reviewer role is required')
    ref=ProposalRef.model_validate(proposal);command=Decision.model_validate(decision)
    body={'proposal':ref.model_dump(),'decision':command.model_dump()}
    body_hash=canonical_id('link_decision_command',body)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        p,digest=_load(cursor,who,ref.proposal_id)
        if digest!=ref.proposal_hash:raise StaleVersion('Proposal evidence/configuration changed')
        cursor.execute('SELECT version,view_hash FROM identity_view_head WHERE view_key=%s FOR UPDATE',(p.view_key,))
        head=cursor.fetchone()
        cursor.execute('SELECT body_hash,result FROM link_decision WHERE view_key=%s AND actor=%s AND command_id=%s',
                       (p.view_key,who.sub,command.command_id))
        prior=cursor.fetchone()
        if prior:
            if prior['body_hash']!=body_hash:raise IdempotencyConflict('Link decision key was already used')
            return prior['result']
        if head['version']!=command.expected_view_version:raise StaleVersion('Identity view changed; review the latest version')
        _verify(p.model_dump())
        left,right=(npi(o.npi_raw) for o in p.observations)
        if command.choice=='accept' and left[1]==right[1]=='structurally_valid' and left[0]!=right[0]:
            raise CapabilityBlocked('Contradictory usable identifiers cannot be accepted as an entity link')
        cursor.execute('SELECT payload FROM identity_view_version WHERE view_hash=%s',(head['view_hash'],))
        previous=cursor.fetchone()['payload']
        pair=canonical_id('link_observation_pair',{'record_ids':sorted(o.record_id for o in p.observations)})
        links={x['pair_id']:x for x in previous['links']}
        if pair not in links and len(links)>=1000:raise ValueError('Identity-view entry budget exceeded')
        links[pair]={'pair_id':pair,'proposal_id':p.proposal_id,'choice':command.choice,
                     'policy_hash':p.policy_hash,'config_hash':p.config_hash,'evidence':p.evidence.model_dump(),
                     'observations':[o.model_dump() for o in p.observations]}
        version=head['version']+1
        view={'contract_version':1,'view_key':p.view_key,'version':version,
              'links':[links[k] for k in sorted(links)],'source_identifiers_modified':False}
        view_hash=canonical_id('identity_view',view)
        invalidation=plan_link_invalidation(head['view_hash'],view_hash,p.dependencies.model_dump())
        identity=canonical_id('link_decision',{'view_key':p.view_key,'actor':who.sub,'command_id':command.command_id,'body_hash':body_hash})
        result={'contract_version':1,'decision_id':identity,'proposal_id':p.proposal_id,'choice':command.choice,
                'view_version':version,'view_hash':view_hash,'identity_view':view,'invalidation':invalidation,
                'source_identifiers_modified':False,'existing_cases_modified':False,'activation':'fixture'}
        cursor.execute('INSERT INTO identity_view_version(view_key,version,view_hash,parent_hash,payload) VALUES(%s,%s,%s,%s,%s)',
                       (p.view_key,version,view_hash,head['view_hash'],Jsonb(view)))
        cursor.execute('INSERT INTO link_decision(decision_id,proposal_id,view_key,view_version,actor,command_id,body_hash,choice,reason,evidence,scope,result) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                       (identity,p.proposal_id,p.view_key,version,who.sub,command.command_id,body_hash,command.choice,command.reason,
                        Jsonb(p.evidence.model_dump()),Jsonb(p.scope.model_dump()),Jsonb(result)))
        cursor.execute('INSERT INTO link_invalidation(decision_id,old_view_hash,new_view_hash,payload) VALUES(%s,%s,%s,%s)',
                       (identity,head['view_hash'],view_hash,Jsonb(invalidation)))
        cursor.execute('UPDATE identity_view_head SET version=%s,view_hash=%s WHERE view_key=%s',(version,view_hash,p.view_key))
    return result
