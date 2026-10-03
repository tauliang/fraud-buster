"""Operator-lowerable export bounds and incremental JSON serialization."""
import hashlib
import json
from fiscal_sentry.contracts.errors import FiscalSentryError

MAX_EXPORT_BYTES=100*1024**2

class Capacity(FiscalSentryError):
    code='capacity_exceeded'
    http_status=429


def export_budget(value):
    if type(value) is not int or not 1<=value<=MAX_EXPORT_BYTES: raise ValueError('Invalid export budget')
    return value


def write_json(path,package,budget):
    digest=hashlib.sha256();size=0
    encoder=json.JSONEncoder(ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':'))
    with path.open('wb') as output:
        for chunk in encoder.iterencode(package):
            raw=chunk.encode('utf-8')
            if size+len(raw)>budget: raise Capacity('Export exceeds the pilot output limit')
            output.write(raw);digest.update(raw);size+=len(raw)
    return digest.hexdigest()
