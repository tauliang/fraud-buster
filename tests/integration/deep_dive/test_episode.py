import pytest
from fraud_buster.deep_dive.routes import origin
from fraud_buster.api.catalog import NotFound


def test_authenticated_exhibit(dive):
    client = dive["client"]
    response = client.get(dive["path"])
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    source = response.json()["source"]
    assert source["classification"] == "synthetic"
    assert source["after"] == {"released_lines": 2439, "identified_lines": 0}
    assert source["months"][6]["over_prior_month"] == 569/147
    assert "npi" not in response.text and "row_group" not in response.text
    assert client.get(dive["path"], headers={"Authorization":"Bearer "+dive["token"]()}).status_code == 403
    with pytest.raises(NotFound):
        origin({"provider_refs":[]})


def test_cannot_mix_sources(dive):
    response = dive["client"].post(dive["path"].removesuffix("deep-dive")+"events", json={
        "type":"attach_signal", "parameters":{"signal_id":"a"*64}, "reason":"Attach a signal",
        "expected_version":1,"command_id":"isolation-test"})
    assert response.status_code == 409
