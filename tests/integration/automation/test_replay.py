"""Synthetic selection and idempotent native packet replay with optional real release."""
import json
import os
from pathlib import Path
import pytest
from fraud_buster.automation import replay
from fraud_buster.deep_dive import source
from fraud_buster.contracts.errors import IntegrityFailure
from tests.integration.deep_fixtures.source import write_source


def test_selection(tmp_path):
    raw=tmp_path/'raw'
    raw.mkdir()
    write_source(raw,related=True)
    rule=replay.resolve_rule('R001',dict(implementation_commit='1'*40))
    path=raw/'medicaid-provider-spending.parquet'
    biller,counts=replay.select(path,rule)
    assert list(counts.values())==source.COUNTS
    with pytest.raises(IntegrityFailure):
        replay.rebuild(raw,tmp_path)


def test_simulated_episode(api_env,tmp_path):
    from tests.integration.deep_fixtures.source import seed_episode
    raw=tmp_path/'sim'
    raw.mkdir()
    env=api_env
    actor=dict(sub='fictional-analyst',roles=['analyst'],data_scopes=[source.SCOPE])
    settings=env['settings']|dict(provider_source_roots=[raw])
    case=seed_episode(env['db'],actor,settings,related=True)
    for _ in range(2):
        data=replay.prepare_episode(env['db'],case,actor,None,settings)
    assert data['classification']=='synthetic' and data['effective_packets']==1
    assert data['requests_sent']==0 and data['status']=='open'


@pytest.mark.skipif(not os.environ.get('FRAUD_BUSTER_APPROVED_REPLAY'),reason='Approved local publisher mount only')
def test_publisher(api_env,tmp_path):
    operator=dict(sub='fictional-analyst',roles=['analyst'],data_scopes=[source.SCOPE])
    raw=Path(os.environ['FRAUD_BUSTER_APPROVED_REPLAY']).resolve(strict=True)
    receipt=replay.run(api_env['db'],operator,raw,tmp_path)
    assert receipt['comparison']==json.loads(Path('docs/intelligence/REPLAY.json').read_text())
    assert receipt['status']=='open' and receipt['effective_packets']==1
    assert receipt['requests_sent']==0
    print(json.dumps(receipt,sort_keys=True))
