"""Complete provider histories must fit the feature stage's bounded engine."""
from pathlib import Path

import duckdb
import pyarrow as pa

from fraud_buster.investigations.curation import qualify_population
from fraud_buster.investigations.features import build_investigation_features
from fraud_buster.investigations.io import config, digest, parquet_sql
from fraud_buster.investigations.protocol import freeze_protocol
from fraud_buster.investigations.references import qualify_references


def _npi(number):
    """Add the NPI Luhn check digit to a nine-digit provider identifier."""
    digits = str(number)
    total = 24 + sum(
        (2 * int(digit) - (9 if int(digit) > 4 else 0)) if index % 2 == 0 else int(digit)
        for index, digit in enumerate(digits)
    )
    return digits + str((-total) % 10)


def test_complete_histories_fit_bounded_feature_memory(investigation_env):
    # A repeated window/year join previously exhausted this real engine budget.
    # The 36 months include 24 actual year-over-year matches per provider.
    env = investigation_env
    provider_count = 6000
    source_rows = provider_count * 36
    protocol = env['prepare'](buckets=1)
    settings = env['settings']
    source = Path(settings['raw_root']) / 'source.parquet'
    providers = pa.table({'npi': [_npi(100000000 + i) for i in range(provider_count)]})
    with duckdb.connect(config={'threads': 1, 'memory_limit': '128MB'}) as db:
        db.register('providers', providers)
        # Bulk output keeps publisher row groups realistic and fixture setup small.
        db.execute('''COPY (
            SELECT npi AS BILLING_PROVIDER_NPI_NUM,
                '1999999984'::VARCHAR AS SERVICING_PROVIDER_NPI_NUM,
                'A0001'::VARCHAR AS HCPCS_CODE,
                strftime(DATE '2018-01-01' + i * INTERVAL 1 MONTH, '%Y-%m') AS CLAIM_FROM_MONTH,
                12::BIGINT AS TOTAL_PATIENTS,
                CASE WHEN i < 30 THEN 20 ELSE 120 END::BIGINT AS TOTAL_CLAIM_LINES,
                'NaN'::DOUBLE AS TOTAL_PAID
            FROM providers CROSS JOIN range(36) months(i)
        ) TO ? (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 65536)''', [str(source)])
    cfg = config(protocol)
    cfg['sources'][0].update(sha256=digest(source), bytes=source.stat().st_size, rows=source_rows)
    protocol = freeze_protocol(cfg, settings)
    qualified = qualify_population(protocol, settings)
    references = qualify_references(protocol, settings)
    assert qualified['state'] == 'complete', qualified
    assert qualified['coverage']['input_rows'] == source_rows
    assert qualified['coverage']['selected_rows'] == source_rows
    assert references['state'] == 'complete', references

    # Only the feature stage uses the regression budget; qualification is real.
    result = build_investigation_features(
        qualified, references, protocol, settings | {'memory_mb': 96}
    )
    assert result['state'] == 'complete', ', '.join(result['reasons'])
    assert result['coverage']['selected_rows'] == source_rows
    assert result['coverage']['completed_partitions'] == result['coverage']['expected_partitions'] == 1
    assert result['coverage']['eligible_observations'] == provider_count * 28
    assert result['coverage']['not_evaluable_observations'] == provider_count * 8

    with duckdb.connect() as db:
        db.execute(f"CREATE VIEW features AS SELECT * FROM {parquet_sql(result['payload']['feature_partitions'])}")
        assert db.execute('''SELECT count(*), count(DISTINCT observation_id), sum(original_cells),
            sum(released_lines), count(*) FILTER (WHERE year_ratio IS NOT NULL),
            count(*) FILTER (WHERE year_missing=1) FROM features''').fetchone() == (
                source_rows, source_rows, source_rows, provider_count * 1320,
                provider_count * 24, provider_count * 12,
            )
        # Eight early months lack a full baseline; September has six baseline
        # months and three scoring months. Next January has a real year match.
        sample = db.execute('''SELECT service_month, baseline_months, scoring_months,
            baseline_median, baseline_twice, minimum_ratio, year_ratio, year_missing, eligibility
            FROM features WHERE billing_npi=? AND service_month IN
            ('2018-01','2018-09','2019-01','2020-09','2020-12') ORDER BY service_month''',
            [providers['npi'][0].as_py()]).fetchall()
        assert sample == [
            ('2018-01', 0, 1, None, None, None, None, 1.0, 'not_evaluable_history'),
            ('2018-09', 6, 3, 20.0, 40, 1.0, None, 1.0, 'evaluable'),
            ('2019-01', 6, 3, 20.0, 40, 1.0, 1.0, 0.0, 'evaluable'),
            ('2020-09', 6, 3, 20.0, 40, 6.0, 6.0, 0.0, 'evaluable'),
            ('2020-12', 6, 3, 70.0, 140, 120 / 70, 6.0, 0.0, 'evaluable'),
        ]
        candidates = parquet_sql(result['payload']['rule_candidates'])
        assert db.execute(f'''SELECT service_month, count(*), min(minimum_ratio), max(minimum_ratio)
            FROM {candidates} WHERE hypothesis='persistent_growth' GROUP BY service_month
            ORDER BY service_month''').fetchall() == [
                ('2020-09', provider_count, 6.0, 6.0),
                ('2020-10', provider_count, 6.0, 6.0),
                ('2020-11', provider_count, 6.0, 6.0),
            ]
