from pathlib import Path
from threading import Event
import pytest
from fiscal_sentry.operations.benchmark import benchmark_pilot

def test_five_readers_overlap_real_build_and_failure_is_named(api_publication,tmp_path):
    from publication_fixture import build_publication
    from fiscal_sentry.features.monthly import artifact_path
    from fiscal_sentry.storage.artifacts import verify_artifact
    import duckdb
    feature=api_publication['context']['feature_manifest']['outputs'][0]
    artifact={k:feature[k] for k in ('contract_version','root','uri','sha256','bytes','state')}
    def build(started,finished):
        started.set()
        result=build_publication({'context':api_publication['context']},tmp_path)
        return {'completion':result}
    def lookup():
        assert verify_artifact(artifact)
        with duckdb.connect(':memory:') as db:
            assert db.execute('SELECT count(*) FROM read_parquet(?)',[str(artifact_path(artifact))]).fetchone()[0]>0
    result=benchmark_pilot(build,lookup,{'users':5,'reads_per_user':2,'timeout_seconds':30,'basis_id':'synthetic-test-basis'})
    assert result['users']==5 and result['requests']==10 and result['state']=='measured'
    assert result['all_reads_overlap_build'] and result['published_completion_verified']
    def broken(started,finished):started.set();raise OSError('private detail')
    result=benchmark_pilot(broken,lookup,{'users':5,'reads_per_user':1,'timeout_seconds':30,'basis_id':'synthetic-test-basis'})
    assert result['state']=='failed' and result['error_code'] is not None and result['p95_seconds'] is None

def test_benchmark_limits_reject_invalid_values():
    with pytest.raises(ValueError):benchmark_pilot(None,None,{'users':6,'reads_per_user':1,'timeout_seconds':2,'basis_id':'x'})

def test_five_authenticated_api_users_read_pinned_snapshot_during_build(api_env,tmp_path):
    import socket, threading, time, urllib.request, urllib.parse, json, uvicorn
    import psycopg
    from psycopg import sql
    from fiscal_sentry.api.app import create_app
    from fiscal_sentry.api.catalog import CatalogReads
    from publication_fixture import build_publication
    e=api_env;schema=e['db'].execute('SELECT current_schema()').fetchone()[0]
    def connect():
        db=psycopg.connect(e['db'].info.dsn,autocommit=True)
        db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
        return db
    services={k:v for k,v in e['services'].items() if k!='connection'}
    services.update(connection_factory=connect,catalog=CatalogReads(None))
    server=uvicorn.Server(uvicorn.Config(create_app(e['settings'],services),log_level='error'))
    sock=socket.socket();sock.bind(('127.0.0.1',0))
    port=sock.getsockname()[1]
    thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
    deadline=time.monotonic()+5
    while not server.started and time.monotonic()<deadline:time.sleep(.01)
    assert server.started
    snapshot=e['publication']['snapshot_id'];token=e['token']()
    url='http://127.0.0.1:'+str(port)+'/v1/signals?'+urllib.parse.urlencode({'snapshot':snapshot})
    def lookup():
        req=urllib.request.Request(url,headers={'Authorization':'Bearer '+token})
        with urllib.request.urlopen(req,timeout=5) as response:
            assert response.status==200 and json.load(response)['snapshot_id']==snapshot
    def build(started,cancel):
        started.set()
        return {'completion':build_publication({'context':e['publication']['context']},tmp_path)}
    try:
        result=benchmark_pilot(build,lookup,{'users':5,'reads_per_user':2,'timeout_seconds':30,'basis_id':'fictional-http-build'})
        assert result['state']=='measured' and result['requests']==10 and result['all_reads_overlap_build']
        assert result['p95_seconds']>0
        (tmp_path/'benchmark.json').write_text(__import__('json').dumps(result))
    finally:
        server.should_exit=True;thread.join(timeout=5);sock.close()
