import duckdb
import pyarrow as pa
import pytest
from fraud_buster.investigations.evaluation import frozen_review_selection


def test_review_selection_compares_train_relative_ranks_across_families():
    rows=[dict(observation_id=f'row-{i:02}',billing_npi=f'provider-{i}',family='A' if i<20 else 'B',service_month='2022-01',
        anomaly_score=float(1000-i),anomaly_percentile=i/40) for i in range(40)]
    with duckdb.connect() as db:
        db.register('scored',pa.Table.from_pylist(rows));db.register('deterministic',pa.table({'billing_npi':pa.array([],type=pa.string())}))
        selected=frozen_review_selection(db,dict(seed=77),{})
    assert selected['top'][0]['billing_npi']=='provider-39'
    assert selected['top'][-1]['billing_npi']=='provider-20'
    assert len(selected['controls'])==10


def test_review_selection_refuses_unqualified_cross_family_rank():
    with duckdb.connect() as db:
        db.register('scored',pa.table(dict(observation_id=['one'],billing_npi=['provider'],family=['A'],service_month=['2022-01'],anomaly_score=[1.])))
        db.register('deterministic',pa.table({'billing_npi':pa.array([],type=pa.string())}))
        with pytest.raises(ValueError,match='train-relative'):frozen_review_selection(db,dict(seed=77),{})
