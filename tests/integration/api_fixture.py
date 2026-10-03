"""Real catalog and cryptographically signed synthetic identities."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from fiscal_sentry.catalog.publication import publish_snapshot
from fiscal_sentry.catalog.revisions import register_revision
from fiscal_sentry.api.app import create_app
from fiscal_sentry.api.catalog import CatalogReads
from publication_fixture import build_publication


@pytest.fixture(scope='module')
def api_publication(evidence_case,tmp_path_factory):
    return build_publication(evidence_case,tmp_path_factory.mktemp('api-publication'))


@pytest.fixture(scope='module')
def api_clean(evidence_case,tmp_path_factory):
    return build_publication(evidence_case,tmp_path_factory.mktemp('api-clean'),minimum_lines=1000)


@pytest.fixture(scope='session')
def signing_key():
    return rsa.generate_private_key(public_exponent=65537,key_size=2048)


@pytest.fixture
def api_env(db,api_publication,api_clean,signing_key,tmp_path):
    source=api_publication['context']['sources'][0]
    raw=source['artifact']
    register_revision(db,{'dataset_id':source['adapter']['dataset_id'],'artifact_hash':raw['sha256'],'artifact_uri':raw['uri'],
        'observed_bytes':raw['bytes'],'expected_bytes':raw['bytes'],'format':'parquet','release_label':'synthetic-v1',
        'schema_hash':'a'*64,'schema_version':'1','mapping_version':'1','manifest_uri':raw['uri'],
        'integrity_state':'verified','source_dates':{'release':'2018-10-01'},
        'observed_at':datetime.now(timezone.utc),'scope':{'program':'Medicaid','role':'billing','cohort':'fictional'}})
    publish_snapshot(db,api_publication,'pilot',0)
    publish_snapshot(db,api_clean,None,None)
    scope=api_publication['context']['count_input']['ledger']['scope']
    def token(**changes):
        now=datetime.now(timezone.utc)
        claims={'iss':'https://identity.example.test','aud':'fiscal-sentry','sub':'fictional-analyst',
                'iat':now,'exp':now+timedelta(minutes=10),'roles':['analyst'],
                'data_scopes':[{k:scope[k] for k in ('dataset','program','provider_role','cohort')}]}
        return jwt.encode(claims|changes,signing_key,algorithm='RS256',headers={'kid':'synthetic-key'})
    settings={'auth_mode':'oidc','bind':'127.0.0.1','oidc_issuer':'https://identity.example.test',
              'oidc_audience':'fiscal-sentry','oidc_jwks_url':'https://identity.example.test/keys',
              'oidc_key_cache_seconds':60,'artifact_root':Path(api_publication['context']['artifact_root']),
              'query_timeout_seconds':60,'query_row_limit':10000,'query_output_limit_bytes':100*1024**2}
    services={'catalog':CatalogReads(db),'connection':db,'cursor_secret':b'synthetic-cursor-secret-32-bytes!!',
              'signing_key_resolver':lambda encoded: signing_key.public_key()}
    app=create_app(settings,services)
    client=TestClient(app,raise_server_exceptions=True)
    client.headers['Authorization']='Bearer '+token()
    return {'client':client,'app':app,'db':db,'publication':api_publication,'clean':api_clean,
            'token':token,'scope':scope,'settings':settings,'services':services}
