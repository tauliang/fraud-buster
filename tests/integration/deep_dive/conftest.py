from pathlib import Path
import pytest
from api_fixture import api_env, api_clean, api_publication, signing_key
from deep_fixtures.source import seed_episode
from fraud_buster.deep_dive.source import SCOPE
from independent_fixture import authority_settings


@pytest.fixture
def dive(api_env, tmp_path):
    env = api_env
    settings = env["app"].state.settings
    settings.update(authority_settings(settings, tmp_path / "authority.json"))
    settings["provider_source_roots"] = [str(tmp_path)]
    settings["deep_dive_file"] = tmp_path / "registry.json"
    env["actor"] = dict(sub="fictional-analyst", roles=["analyst"], data_scopes=[SCOPE])
    case = seed_episode(env["db"], env["actor"], settings)
    env["client"].headers["Authorization"] = "Bearer " + env["token"](data_scopes=[SCOPE])
    env["id"] = case["case_id"]
    env["path"] = "/v1/cases/" + case["case_id"] + "/deep-dive"
    return env
