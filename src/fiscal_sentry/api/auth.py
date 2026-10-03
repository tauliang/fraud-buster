"""Verified identities; application scopes never come from request bodies."""
import ipaddress
from urllib.parse import urlsplit
import jwt
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from fiscal_sentry.contracts.errors import FiscalSentryError, Forbidden


class Unauthenticated(FiscalSentryError):
    code='unauthenticated'; http_status=401


class DataScope(BaseModel):
    model_config=ConfigDict(strict=True)
    dataset: str=Field(min_length=1)
    program: str=Field(min_length=1)
    provider_role: str=Field(min_length=1)
    cohort: str=Field(min_length=1)


class Principal(BaseModel):
    model_config=ConfigDict(strict=True)
    sub: str=Field(min_length=1,max_length=256)
    roles: list[str]=Field(min_length=1)
    data_scopes: list[DataScope]

    def require_scope(self,scope):
        wanted={k:scope[k] for k in ('dataset','program','provider_role','cohort')}
        if not any(s.model_dump()==wanted for s in self.data_scopes):
            raise Forbidden('Identity has no access to this data scope')

    def require_action(self,action):
        allowed={'read':{'analyst','reviewer','administrator'},'query':{'analyst','reviewer'},
                 'analysis':{'administrator'}}
        if not set(self.roles)&allowed[action]: raise Forbidden('Identity has no permission for this action')


def principal(values):
    try:
        result=Principal.model_validate(values)
        if any(role not in {'analyst','reviewer','administrator'} for role in result.roles): raise ValueError
        return result
    except (ValueError,TypeError): raise Unauthenticated('Identity claims are invalid') from None


def loopback(host):
    try: return host=='localhost' or ipaddress.ip_address(host).is_loopback
    except ValueError: return False


class Authenticator:
    def __init__(self,settings,services):
        self.mode=settings.get('auth_mode'); self.settings=settings
        if self.mode=='local':
            if not loopback(settings.get('bind','')): raise ValueError('Local identity requires loopback binding')
            self.local=principal(services.get('development_principal'))
        elif self.mode=='oidc':
            for key in ('oidc_issuer','oidc_jwks_url'):
                parsed=urlsplit(settings.get(key,''))
                if parsed.scheme!='https' or not parsed.hostname: raise ValueError('OIDC endpoints require HTTPS')
            if not settings.get('oidc_audience'): raise ValueError('OIDC audience is required')
            ttl=settings.get('oidc_key_cache_seconds',300)
            if type(ttl) is not int or not 1<=ttl<=3600: raise ValueError('Invalid key cache lifetime')
            self.keys=jwt.PyJWKClient(settings['oidc_jwks_url'],cache_keys=False,lifespan=ttl,timeout=5)
            self.resolve=services.get('signing_key_resolver') or (lambda token:self.keys.get_signing_key_from_jwt(token).key)
        else: raise ValueError('Authentication mode must be explicit')

    def __call__(self,request):
        if self.mode=='local':
            if request.client is None or not loopback(request.client.host): raise Unauthenticated('Local identity requires a loopback client')
            return self.local
        header=request.headers.get('Authorization','')
        if not header.startswith('Bearer '): raise Unauthenticated('A bearer token is required')
        encoded=header[7:]
        if not encoded or len(encoded)>16384: raise Unauthenticated('Bearer token is invalid')
        try:
            claims=jwt.decode(encoded,self.resolve(encoded),algorithms=['RS256'],
                issuer=self.settings['oidc_issuer'],audience=self.settings['oidc_audience'],
                options={'require':['iss','aud','exp','sub','iat']})
            return principal(claims)
        except (jwt.PyJWTError,ValueError,TypeError,OSError):
            raise Unauthenticated('Bearer token could not be verified') from None
