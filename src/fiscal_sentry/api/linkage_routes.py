"""Authenticated reads/review commands; proposal generation stays operator-only."""
from fastapi import Request
from fiscal_sentry.api.catalog import public
from fiscal_sentry.linkage.contracts import Hash, Strict
from fiscal_sentry.linkage.review import Decision, get_link_proposal, record_link_decision

class ReviewBody(Strict):
    proposal_hash: Hash
    decision: Decision


def register_linkage(app,auth):
    @app.get('/v1/link-proposals/{proposal_id}')
    def read(proposal_id:str,request:Request):
        result=get_link_proposal(request.state.connection,auth(request).model_dump(),proposal_id)
        return public(result)|{'request_id':request.state.request_id}

    @app.post('/v1/link-proposals/{proposal_id}/decisions')
    async def decide(proposal_id:str,request:Request):
        who=auth(request).model_dump();body=ReviewBody.model_validate(await request.json())
        result=record_link_decision(request.state.connection,who,
             {'proposal_id':proposal_id,'proposal_hash':body.proposal_hash},body.decision.model_dump())
        return public(result)|{'request_id':request.state.request_id}
