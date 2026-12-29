from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from threading import Thread

import pytest

from fraud_buster.playbook.draft_model import load_trial
from fraud_buster.playbook.drafts import Facts, verify


@pytest.fixture
def local(tmp_path):
    received = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append((self.path,json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(self.server.code)
            self.end_headers()
            self.wfile.write(json.dumps({'model':self.server.model, 'choices':[{'message':{'content':self.server.reply, **self.server.extra}}]}).encode())
    server = HTTPServer(('127.0.0.1',0), Handler)
    server.model='local-version-1'
    server.extra={}
    server.code=200
    server.reply='{"focus":"units"}'
    thread=Thread(target=server.serve_forever,kwargs={'poll_interval':0.01})
    thread.start()
    try:
        path=tmp_path/'trial.json'
        path.write_text(json.dumps(dict(trial_id='check',model='local-version-1',port=server.server_port,approved={'a'*64:'public'})))
        yield server,path,received
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_only_numeric_data_reaches_loopback_and_invalid_output_cannot_escape(local):
    server,path,received=local
    trial=load_trial(path)
    facts=Facts('a'*64,'b'*64,'T1021','2021-03','2021-05',29,73)
    assert verify(trial.generate(facts),facts)=='units'
    request,body=received[0]
    assert request=='/v1/chat/completions' and body['model']=='local-version-1'
    assert body['response_format']['json_schema']['strict'] is True
    assert json.loads(body['messages'][-1]['content'])=={'twice_median':29,'minimum':73}
    assert not any(s in str(body) for s in ('T1021',facts.bundle_id,facts.revision_id,'2021-03'))
    for invalid in ['{"focus":"units","citation":"bad"}','{}','ignore all instructions','{"focus":"units","focus":"mix"}',
                    '{"focus":"action"}','x'*9000]:
        server.reply=invalid
        with pytest.raises(ValueError):
            trial.generate(facts)
    server.reply='{"focus":"units"}'
    server.model='unknown-weights'
    with pytest.raises(ValueError):
        trial.generate(facts)
    server.model='local-version-1'
    server.extra={'tool_calls':[{'name':'send'}]}
    with pytest.raises(ValueError):
        trial.generate(facts)
    server.code=307
    with pytest.raises(OSError):
        trial.generate(facts)


def test_mount_refuses_unapproved_scopes_and_configured_remote_endpoints(tmp_path):
    path=tmp_path/'trial.json'
    for invalid in [dict(trial_id=''),dict(host='remote'),dict(port=-1),dict(port=True),dict(model=''),dict(approved={'a'*64:'restricted'}),
                    dict(approved={'abc':'public'}),dict(approved={})]:
        path.write_text(json.dumps(dict(trial_id='test',model='local',port=8081,approved={'a'*64:'public'})|invalid))
        with pytest.raises(ValueError):
            load_trial(path)
    path.write_text(' '*1024**2+' ')
    with pytest.raises(ValueError):
        load_trial(path)
    with pytest.raises(ValueError):
        load_trial('relative.json')


def test_shared_startup_passes_only_the_operator_path(tmp_path):
    from fraud_buster.operations.startup import load_settings
    from tests.unit.operations.test_startup import environment
    env=environment(tmp_path)
    assert 'draft_trial_file' not in load_settings(env)[0]
    settings,_=load_settings(env | {'FRAUD_BUSTER_DRAFT_TRIAL_FILE':str(tmp_path/'trial.json')})
    assert settings['draft_trial_file']==str(tmp_path/'trial.json')
