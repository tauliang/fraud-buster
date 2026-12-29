"""Explicit synthetic attestations for protocol tests; never production identities."""
from datetime import datetime,timedelta,timezone
import json
from uuid import uuid4
from fraud_buster.cases.independent import FilePersonAuthority,start_independent_review,submit_independent_review
from fraud_buster.cases.service import get_case


def authority_settings(settings,path):
    now=datetime.now(timezone.utc)
    entries=[dict(namespace=settings['oidc_issuer'],sub=sub,person_id=pid,authority_id='synthetic-operator',revision='1',attestation_ref='synthetic-only',verified_human=True,valid_from=(now-timedelta(days=1)).isoformat(),valid_until=(now+timedelta(days=1)).isoformat()) for sub,pid in [('analyst','p1'),('fictional-analyst','p1'),('r1','p1'),('alias','p1'),('r2','p2'),('r3','p3'),('reviewer','p2')]]
    path.write_text(json.dumps(dict(contract_version=1,bindings=entries)))
    return settings|dict(person_authority=FilePersonAuthority(path))


def qualified(connection,case,actor,settings):
    ack=start_independent_review(connection,case['case_id'],actor,dict(command_id=str(uuid4()),expected_version=case['version'],reviewers=['r1','r2']),settings=settings)
    for sub in ['r1','r2']:
        case=get_case(connection,case['case_id'],actor)
        submit_independent_review(connection,case['case_id'],ack['round_id'],actor|dict(sub=sub,roles=['reviewer']),dict(command_id=str(uuid4()),expected_version=case['version'],outcome='explained',rationale='Synthetic protocol fixture only',evidence_refs=[case['provider_refs'][0]['bundle_id']]),settings=settings)
    return get_case(connection,case['case_id'],actor)
