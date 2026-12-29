"""Exercise the recording harness entirely in process, with no live listener."""

import pytest
from fastapi.testclient import TestClient
from tests.integration.browser import deep_demo


@pytest.mark.parametrize("mode", ["exception","historical","invalid"])
def test_recording_access_and_reset(api_env, tmp_path, monkeypatch, mode):
    monkeypatch.delenv("DEEP_SCENARIO", raising=False)
    monkeypatch.delenv("FRAUD_BUSTER_DEMO_BUNDLE", raising=False)
    if mode == "invalid":
        monkeypatch.setenv("FRAUD_BUSTER_DEMO_BUNDLE", str(tmp_path / "missing"))
        with pytest.raises(pytest.fail.Exception, match="Historical registration failed"):
            deep_demo.test_recording_server(api_env, tmp_path, monkeypatch)
        return
    if mode == "historical":
        # Exercise only the route restrictions here. Actual verification is a separate protected run.
        monkeypatch.setenv("FRAUD_BUSTER_DEMO_BUNDLE", str(tmp_path / "stub"))
        monkeypatch.setattr(deep_demo, "_historical", lambda *_: {"case_id":"redacted"})
    def check(server):
        app = api_env["app"]
        host = "http://127.0.0.1:8082"
        other = TestClient(app,base_url=host,client=("192.0.2.1", 1))
        client = TestClient(app,base_url=host,client=("127.0.0.1", 1))
        for verb, path in (("GET","/__test__/deep"),("POST","/__test__/shutdown")):
            assert other.request(verb,path).status_code == 403
            assert client.request(verb,path,headers={"Origin":"https://test.invalid"}).status_code == 403
        session = client.get("/__test__/deep")
        assert session.headers["cache-control"] == "no-store"
        assert session.json()["classification"] == ("synthetic" if mode=="exception" else mode)
        assert client.get("/v1/cases").status_code == 401
        if mode == "historical":
            assert client.get("/v1/exports/forbidden").status_code == 403
            assert client.get("/docs").status_code == 404
        else:
            path = "/v1/cases/"+session.json()["case_id"]+"/deep-dive"
            authorized = client.get(path,headers={"Authorization":"Bearer "+session.json()["analyst"]})
            assert authorized.json()["source"]["classification"]=="synthetic"
        assert client.post("/__test__/shutdown").json()["stopped"] and server.should_exit
    monkeypatch.setattr(deep_demo.uvicorn.Server,"run",check)
    deep_demo.test_recording_server(api_env, tmp_path, monkeypatch)


def test_untrusted_recording_inputs_do_not_reach_registration(tmp_path, monkeypatch):
    from deep_fixtures.demo import seed_demo
    with pytest.raises(ValueError,match="Unknown"):
        seed_demo({},tmp_path,"unrecognized")
    path = tmp_path / "bundle"
    path.write_text("{}")
    path.chmod(0o600)
    monkeypatch.setenv("HHS_DATA_ROOT",str(tmp_path/"unmounted"))
    monkeypatch.setenv("FRAUD_BUSTER_DEMO_ARTIFACT_ROOT",str(tmp_path))
    with pytest.raises(FileNotFoundError):
        deep_demo._historical({}, path)


def test_transfer_rechecks_current_assignment_on_read_and_download(dive):
    from deep_fixtures.client import auth, post, read
    post(dive, "recommend", dict(question_id="both", action="seek_records",
                                 owner="Review lead", rationale="Awaiting evidence"))
    original = post(dive, "export", {})
    export = original["reports"]["exports"][0]
    client, path = dive["client"], dive["path"]
    url = path + "/exports/" + export["digest"] + "/record"
    assert client.get(url).status_code == 200
    change = dict(command_id="transfer", type="assign", expected_version=original["version"],
                  reason="New case owner", parameters={"assignee": "r2"})
    assert client.post(path.replace("deep-dive","events"),json=change).status_code == 200
    assert client.get(path).status_code == client.get(url).status_code == 403
    assert read(dive,auth(dive,"r2"))["editable"]
    assert client.get(url,headers=auth(dive,"r2")).status_code == 200
    assert client.get(url,headers=auth(dive,"r2",role="administrator")).status_code == 403
