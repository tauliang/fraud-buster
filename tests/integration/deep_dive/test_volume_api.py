import pytest
from deep_fixtures.client import publish, read, receive
from deep_fixtures.payments import claims
from deep_fixtures.volume import growth


@pytest.mark.parametrize("scenario", ["exception","split"])
def test_attribution_requires_matched_growth_and_payment_versions(dive,scenario):
    publish(dive, dict(source_type="claims",payload=claims(scenario)),
            dict(source_type="growth",payload=growth(scenario)))
    assert read(dive)["volume"] is None
    assert receive(dive,"claims")["volume"] is None
    result = receive(dive,"growth")["volume"]
    assert len(result["months"]) == 9
    assert bool(result["duplicates"]) == (scenario=="exception")
    if scenario=="split":
        assert all(m["explanation"]=="line_splitting_supported" for m in result["months"][6:])
    assert "protected-" not in str(result)
