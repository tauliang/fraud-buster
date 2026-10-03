"""Signed immutable pagination, bound to snapshot, filters and sort version."""
import base64
import hashlib
import hmac
import json
from fiscal_sentry.contracts.identity import canonical_json


def encode(secret,payload):
    raw=canonical_json(payload)
    signature=hmac.new(secret,raw,hashlib.sha256).digest()
    return base64.urlsafe_b64encode(raw+signature).decode().rstrip('=')


def decode(secret,token,binding):
    try:
        if not isinstance(token,str) or len(token)>4096: raise ValueError
        raw=base64.b64decode(token+'='*(-len(token)%4),altchars=b'-_',validate=True)
        body,signature=raw[:-32],raw[-32:]
        if not hmac.compare_digest(hmac.new(secret,body,hashlib.sha256).digest(),signature): raise ValueError
        data=json.loads(body)
        if set(data)!=set(binding)|{'last'} or any(data[k]!=v for k,v in binding.items()): raise ValueError
        if type(data['last']) is not int or data['last']<1: raise ValueError
        return data['last']
    except (ValueError,TypeError,KeyError): raise ValueError('Cursor is invalid or does not match this request') from None
