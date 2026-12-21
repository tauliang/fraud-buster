from deep_fixtures.client import post
from deep_fixtures.sampled import DRAW, LINE, sampled


def test_fixed_sample_and_clinical_checks(dive):
    post(dive,"sample", DRAW,status=400)
    result = sampled(dive)["clinical"]
    assert result["sample"]["eligible"] == 27
    row = result["outcomes"][0]
    assert row["care"] == "supported" and row["units"] == "contradicted"
    assert "minutes" not in row and "patient_key" not in str(result)
    post(dive,"sample", DRAW,status=400)
    post(dive,"assess",dict(line_id=LINE),status=400)
    post(dive,"assess",dict(line_id="absent"),status=400)
    checked = post(dive,"assess",dict(line_id="ln_000000000003"))["clinical"]
    assert checked["outcomes"][-1]["outcome"] == "missing"
    assert checked["summary"]["unique"]["examined"] == 2
    assert checked["sample"] == result["sample"]
