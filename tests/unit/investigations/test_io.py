import pytest
from fraud_buster.investigations.protocol import freeze_protocol
from fraud_buster.investigations.io import store_json,load_json,require_inputs,config,parquet_sql
from tests.unit.investigations.test_protocol import inputs


def test_frozen_json_and_stage_inputs_are_verified(tmp_path):
    cfg,settings=inputs(tmp_path);p=freeze_protocol(cfg,settings)
    a=store_json({'answer':42},settings)
    assert load_json(a)=={'answer':42}
    assert 'read_parquet' in parquet_sql([a])
    require_inputs(p,p)
    with pytest.raises(ValueError):require_inputs(p,freeze_protocol(cfg|{'seed':78},settings))
    with pytest.raises(ValueError):parquet_sql([])
    with pytest.raises(ValueError):config(p|{'state':'failed'})
    with pytest.raises(ValueError):load_json(a|{'sha256':'0'*64})


def test_engine_rejects_process_memory_budget(tmp_path,monkeypatch):
    from fraud_buster.investigations import io
    _,settings=inputs(tmp_path)
    monkeypatch.setattr(io,'process_rss',lambda:9*1024**3,raising=False)
    with pytest.raises(ValueError,match='memory'):
        with io.engine(settings,tmp_path):pass
