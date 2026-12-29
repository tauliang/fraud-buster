"""Aggregate-only replay on synthetic parquet partitions."""
import json

import duckdb
import pytest

from fraud_buster.curation.common import npi
from fraud_buster.playbook.holdout import holdout

IDS = [str(i) for i in range(1000000000, 1000000500) if npi(str(i))[1] == 'structurally_valid']


def inputs(db, tmp_path, *, overlap=False):
    db.execute('''CREATE TEMP TABLE m (billing_npi VARCHAR, hcpcs VARCHAR, service_month VARCHAR,
                 released_lines BIGINT, known_role_fraction DOUBLE, eligibility VARCHAR,
                 minimum_scoring_lines BIGINT, baseline_twice BIGINT)''')
    db.execute('''CREATE TEMP TABLE e (source_npi VARCHAR, target_npi VARCHAR, hcpcs VARCHAR,
                 service_month VARCHAR, released_lines BIGINT)''')
    for b, year in ((0, 2023), (0, 2024), (1, 2024), (2, 2024)):
        for index in range(10):
            month = f'{year}-{index+1:02}'
            volume = 200 if index >= 6 and b != 2 else 40
            status = 'evaluable' if index >= 8 else 'not_evaluable_history'
            db.execute("INSERT INTO m VALUES (?, 'A', ?, ?, 1, ?, ?, 80)",
                       [IDS[b], month, volume, status, volume])
            for i in range(2):
                k = 3 + i + b*8 + (0 if b == 2 else 2*(index//3))
                if overlap and b == 1 and index == 0:
                    k = 3 + i
                db.execute("INSERT INTO e VALUES (?, ?, 'A', ?, ?)", [IDS[b], IDS[k], month, volume//2])
    m, e = (str(tmp_path / f'{table}.parquet') for table in ('m', 'e'))
    db.table('m').write_parquet(m)
    db.table('e').write_parquet(e)
    return [m], [e]


def test_replay_strict_first_windows_and_independent_gap(tmp_path):
    with duckdb.connect() as db:
        features, edges = inputs(db, tmp_path)
        result = holdout(db, features, edges)
        assert db.sql("show tables").fetchall() == [("e",), ("m",)]
        assert result == holdout(db, features, edges)
        assert not any(n in json.dumps(result) for n in IDS)
        assert result['status'] == 'unavailable' and result['ranking'] == 'defer'
        assert result['reason'] == 'preliminary_2024_already_screened'
        assert result['scope']['first_flags'] == 1
        assert result['scope']['eligible_flags'] == 1
        assert result['scope']['flags_without_prior_partners'] == 1
        assert result['scope']['window_count'] == 3
        assert result['scope']['excluded_prior_billers'] == 1
        assert result['exploratory']['matched_pairs'] == 1
        assert result['exploratory']['flagged']['at_growth'] == 1
        assert result['exploratory']['controls']['at_growth'] == 0
        assert result['exploratory']['excluded'] == {'repeated_identity': 1}


def test_prior_partner_cannot_enter_a_comparison(tmp_path):
    with duckdb.connect() as db:
        result = holdout(db, *inputs(db, tmp_path, overlap=True))
        assert result['exploratory']['excluded']['development_identity'] == 1
        assert result['scope']['flags_without_prior_partners'] == 0
        assert result['exploratory']['status'] == 'unavailable'
        assert result['exploratory']['unmatched_controls'] == 1


def test_partitions_and_work_limits_fail_closed(tmp_path):
    with duckdb.connect() as db:
        m, e = inputs(db, tmp_path)
        for args in [([], []), (m, []), (m*2, e*2)]:
            with pytest.raises(ValueError, match='partition'):
                holdout(db, *args)
        for kwargs in [dict(max_windows=1), dict(max_edges=1)]:
            result = holdout(db, m, e, **kwargs)
            assert result['status'] == 'unavailable'
            assert result['reason'] == 'scope_exceeds_budget'
            assert result['exploratory'] is None
