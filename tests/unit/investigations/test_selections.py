import pytest
from fraud_buster.investigations.selections import persist_cohorts,selection_cohorts


def test_scope_chunks_are_bounded_and_streamed(tmp_path):
    settings=dict(build_root=str(tmp_path/'scratch'),artifact_root=str(tmp_path/'objects'))
    from pathlib import Path
    for path in settings.values():Path(path).mkdir()
    cohorts=[dict(family='A',service_month=f'{2018+i//12}-{i%12+1:02}',seeds=[dict(anomaly_score=1.)]) for i in range(25)]
    outputs,count=persist_cohorts(iter(cohorts),settings)
    assert len(outputs)==2 and count==25
    assert list(selection_cohorts(dict(payload=dict(selection=outputs))))==cohorts
    with pytest.raises(ValueError):list(selection_cohorts(dict(payload=dict(selection=outputs+outputs))))
