"""Two server-defined fictional identities, installed by the local factory only."""
from datetime import datetime,timedelta,timezone
from uuid import uuid4
import jwt
from fastapi.responses import JSONResponse
from pydantic import BaseModel,ConfigDict


class DemoSession(BaseModel):
    model_config=ConfigDict(extra='forbid')
    persona: str


def register_demo_auth(app,settings,private_key,services):
    if settings.get('local_demo') is not True:raise ValueError('Demo sign-in requires explicit local factory')
    def envelope(**body):return {'contract_version':1,'request_id':str(uuid4()),**body}
    @app.get('/v1/demo/config')
    def config():
        from fiscal_sentry.api.connections import HttpConnections
        with HttpConnections(services).acquire() as db:
            row=db.execute("SELECT payload FROM local_receipt WHERE receipt_key='bootstrap'").fetchone()
        starting=None
        if row and row[0]['state']=='seeded':
            starting={'snapshot_id':row[0]['counts']['snapshot_id'],'proposal_id':row[0]['link']['proposal_id']}
        return envelope(enabled=True,personas=['analyst','reviewer'],fictional=True,seeded=settings.get('seed_demo',True),starting_points=starting)
    @app.post('/v1/demo/session')
    def session(body:DemoSession):
        if body.persona not in ('analyst','reviewer'):
            return JSONResponse(envelope(code='invalid_input',message='Choose a configured fictional persona'),status_code=400)
        now=datetime.now(timezone.utc);expiry=now+timedelta(minutes=10)
        # These scopes are intentionally limited to fictional data in two datasets.
        scopes=[{'dataset':dataset,'program':'Medicaid','provider_role':role,'cohort':'fictional'}
                for dataset,roles in [('hcpcs',('billing','servicing')),('ndc',('billing','prescribing'))] for role in roles]
        scopes.append({'dataset':'revoked','program':'Medicare','provider_role':'provider','cohort':'fictional'})
        token=jwt.encode({'iss':settings['oidc_issuer'],'aud':settings['oidc_audience'],
            'sub':'demo-'+body.persona,'iat':now,'exp':expiry,'roles':[body.persona],'data_scopes':scopes},
            private_key,algorithm='RS256',headers={'kid':'local-v1'})
        return JSONResponse(envelope(access_token=token,expires_at=expiry.isoformat()),headers={'Cache-Control':'no-store'})
