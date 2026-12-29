"""Read-only, aggregate replay for the 2018–23 release and its preliminary extension."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.detection.growth import month_index, month_name
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.investigations.contracts import validate_manifest
from fraud_buster.investigations.hypotheses import GROWTH
from fraud_buster.playbook import drafts, review_metrics
from fraud_buster.playbook.holdout import holdout

FEATURE_ID = '582b562e7d04101fd74cde3126b106045d3890ef7dd67c00d3fdcf24dd576772'
PROTOCOL = 'e9af82f52eef7ba7a3b6e2d4fce5a6a533734f943c4fa02dd5c6ad33834f65ae'
PARTITIONS = 256
TRAINING = dict(seed=77, training_end='2020-12', max_training_rows=20000)
EXPECTED = {
    'growth': dict(windows=73466, episodes=37694, billers=16324, ambiguous=6828),
    'peers': dict(complete=87, above_four=0, incomplete=98),
    'turnover': dict(eligible=6264, before_growth=42, at_growth=16, both=1),
    'preliminary_windows': 7378,
}


def require(condition, message):
    if not condition:
        raise IntegrityFailure(message)


def checked_files(root, parts, count):
    """Use the local operator root, never a path supplied by the manifest."""
    require(len(parts) == len({a['sha256'] for a in parts}) == count, 'Partition count differs')
    paths = []
    store = root / 'artifact_root' / 'objects' / 'sha256'
    for part in parts:
        digest = part['sha256']
        path = store / digest[:2] / digest
        require(
            path.resolve().is_relative_to(store.resolve())
            and not path.is_symlink()
            and part['state'] == 'complete'
            and path.stat().st_size == part['bytes'],
            'Invalid artifact',
        )
        with path.open('rb') as file:
            require(hashlib.file_digest(file, 'sha256').hexdigest() == digest, 'Artifact digest differs')
        paths.append(str(path))
    return paths


def synthetic_inputs(root):
    """Small invented fixture with two overlapping windows, one complete peer and one gap."""
    monthly, edges, flags = [], [], []
    for biller, counts in [
        ('1234567893', [40] * 6 + [200] * 4),
        ('1999999984', [40] * 6 + [160] * 3),
        ('1003000126', [40]),
    ]:
        for i, lines in enumerate(counts):
            month = month_name(month_index('2021-09') + i)
            row = dict(
                billing_npi=biller,
                hcpcs='T1021',
                family='code:T1021',
                service_month=month,
                observation_id=f'{biller}/{month}',
                released_lines=lines,
                known_role_fraction=1.0,
                baseline_twice=80,
                eligibility='evaluable' if i >= 8 else 'not_evaluable_history',
                minimum_scoring_lines=lines,
                original_cells=2,
                counterparty_concentration=0.5,
            )
            monthly.append(row)
            if i >= 8 and lines > 160:
                flags.append(row | dict(hypothesis='persistent_growth', period_status='primary_2018_2023'))
            for partner in ('a', 'b') if i < 6 else ('c', 'd'):
                edges.append(
                    dict(
                        source_npi=biller,
                        target_npi=partner,
                        hcpcs='T1021',
                        service_month=month,
                        released_lines=lines // 2,
                    )
                )
    paths = {}
    for key, rows in [('features', monthly), ('edges', edges), ('candidates', flags)]:
        path = root / (key + '.parquet')
        pq.write_table(pa.Table.from_pylist(rows), path)
        paths[key] = [str(path)]
    return paths


def _episodes(db, candidates):
    db.read_parquet(candidates).create_view('all_flags')
    db.execute("""CREATE TEMP TABLE growth AS
        SELECT *, strptime(service_month,'%Y-%m')::date AS end_date
        FROM all_flags WHERE period_status='primary_2018_2023' AND hypothesis='persistent_growth'""")
    total, unique, valid, ambiguous = db.execute(f"""
        SELECT count(*), count(DISTINCT (billing_npi,hcpcs,end_date)),
               count(*) FILTER (WHERE {GROWTH} AND end_date BETWEEN '2018-09-01' AND '2023-12-01'),
               count(*) FILTER (WHERE known_role_fraction=0 AND original_cells=1
                                 AND counterparty_concentration=1) FROM growth""").fetchone()
    require(total == unique == valid and total > 0, 'Invalid growth population')
    db.execute("""CREATE TEMP TABLE episodes AS WITH runs AS (
        SELECT billing_npi,hcpcs,end_date,12*year(end_date)+month(end_date)-
           row_number() OVER (PARTITION BY billing_npi,hcpcs ORDER BY end_date) AS streak
        FROM growth)
        SELECT billing_npi,hcpcs,min(end_date) AS first_end,max(end_date) AS last_end,count(*) AS n
        FROM runs GROUP BY billing_npi,hcpcs,streak""")
    n, ids, reconciled = db.execute(
        """
        SELECT count(*),count(DISTINCT billing_npi),
               sum(n)=? AND bool_and(date_diff('month',first_end,last_end)=n-1) FROM episodes""",
        [total],
    ).fetchone()
    require(reconciled, 'Episode reconciliation failed')
    preliminary = db.sql("""SELECT count(*) FROM all_flags
        WHERE period_status='preliminary_2024' AND hypothesis='persistent_growth'""").fetchone()[0]
    return dict(windows=total, episodes=n, billers=ids, ambiguous=ambiguous), preliminary


def _comparison(db):
    # Threshold evaluation and blinded review run in the base API image.
    from fraud_buster.playbook.ranks import compare_ranks, paired_cohort

    # The known example is the unique flagged T1021 biller in this month.
    subject = db.sql("""SELECT billing_npi FROM growth WHERE hcpcs='T1021'
                        AND service_month='2022-05'""").fetchall()
    require(len(subject) == 1, 'Cannot identify the peer anchor uniquely')
    seen, complete, above = db.execute(
        """
        SELECT count(DISTINCT billing_npi),count(*) FILTER (WHERE eligibility='evaluable'
               AND service_month='2022-05'),count(*) FILTER (WHERE eligibility='evaluable'
               AND service_month='2022-05' AND minimum_scoring_lines*2>baseline_twice*4)
        FROM feature_source WHERE hcpcs='T1021' AND service_month BETWEEN '2021-09' AND '2022-05'
        AND billing_npi<>?""",
        [subject[0][0]],
    ).fetchone()
    training, heldout = paired_cohort(db, 'T1021', TRAINING, '2023-12')
    return (
        dict(complete=complete, above_four=above, incomplete=seen - complete),
        compare_ranks(training, heldout, seed=TRAINING['seed']),
    )


def _block_counts(db):
    # Each code has a single partition containing its complete timeline.
    db.execute("""CREATE OR REPLACE TEMP TABLE history AS
        SELECT p.billing_npi,p.hcpcs,p.first_end,m.service_month,m.released_lines,
               m.known_role_fraction, date_diff('month',strptime(m.service_month,'%Y-%m'),p.first_end) AS ago
        FROM episodes p JOIN feature_source m USING (billing_npi,hcpcs)
        WHERE m.service_month BETWEEN strftime(p.first_end - INTERVAL 8 MONTH,'%Y-%m')
                                  AND strftime(p.first_end,'%Y-%m')""")
    n, complete = db.sql("""SELECT count(*), bool_and(months=9 AND records=9)
        FROM (SELECT billing_npi,hcpcs,first_end,count(DISTINCT service_month) AS months,
              count(*) AS records FROM history GROUP BY ALL)""").fetchone()
    require(not n or complete, 'Missing or duplicated episode months')
    db.execute("""CREATE OR REPLACE TEMP TABLE observed AS WITH covered AS (
            SELECT billing_npi,hcpcs,first_end FROM history GROUP BY ALL
            HAVING count(known_role_fraction)=9 AND min(known_role_fraction)=1)
        SELECT h.billing_npi,h.hcpcs,h.first_end,h.service_month,h.ago,
               h.released_lines AS total,e.target_npi,e.released_lines AS lines
        FROM history h JOIN covered USING (billing_npi,hcpcs,first_end)
        LEFT JOIN observed_links e ON e.source_npi=h.billing_npi AND e.hcpcs=h.hcpcs
                                  AND e.service_month=h.service_month""")
    require(
        not db.sql("""SELECT 1 FROM observed GROUP BY billing_npi,hcpcs,first_end,service_month
        HAVING sum(lines) IS DISTINCT FROM max(total) OR count(DISTINCT target_npi)<>count(*)
        LIMIT 1""").fetchone(),
        'Missing or duplicated known lines',
    )
    counts = db.sql("""WITH partners AS (
        SELECT billing_npi,hcpcs,first_end,target_npi,bool_or(ago>=6) AS early,
               bool_or(ago BETWEEN 3 AND 5) AS middle,bool_or(ago<3) AS late
        FROM observed GROUP BY ALL
    ), eligible AS (
        SELECT billing_npi,hcpcs,first_end,NOT bool_or(early AND middle) AS prior,
               NOT bool_or(middle AND late) AS recent FROM partners GROUP BY ALL
        HAVING NOT bool_or(billing_npi=target_npi)
             AND least(sum(early),sum(middle),sum(late))>=2
    ) SELECT count(*),count(*) FILTER(prior),count(*) FILTER(recent),
             count(*) FILTER(prior AND recent) FROM eligible""").fetchone()
    return n, counts


def measure(db, *, features, edges, candidates):
    growth, preliminary = _episodes(db, candidates)
    totals = [0, 0, 0, 0]
    matched = 0
    peers = ranks = None
    for feat, edge in zip(features, edges, strict=True):
        db.read_parquet(feat).create_view('feature_source', replace=True)
        db.read_parquet(edge).create_view('observed_links', replace=True)
        if db.sql("SELECT 1 FROM feature_source WHERE hcpcs='T1021' LIMIT 1").fetchone():
            require(peers is None, 'Code split across partitions')
            peers, ranks = _comparison(db)
        n, counts = _block_counts(db)
        matched += n
        totals = [x + y for x, y in zip(totals, counts, strict=True)]
    require(matched == growth['episodes'] and peers is not None, 'Incomplete episode population')
    turnover = dict(zip(('eligible', 'before_growth', 'at_growth', 'both'), totals, strict=True))
    return dict(
        growth=growth, preliminary_windows=preliminary, peers=peers, turnover=turnover, rank_replay=ranks
    )


def verify_expected(result):
    require(all(result.get(k) == v for k, v in EXPECTED.items()), 'Aggregate snapshot mismatch')


def replay(root):
    def load(stage):
        path = root / 'build_root' / f'{stage}-{PROTOCOL}.json'
        return validate_manifest(json.loads(path.read_bytes()))

    protocol = load('protocol')
    manifest = load('features')
    require(
        protocol['stage'] == 'protocol'
        and protocol['state'] == 'complete'
        and protocol['manifest_id'] == PROTOCOL
        and protocol['config_hash'] == manifest['config_hash'],
        'Incorrect campaign protocol',
    )
    cfg = protocol['payload']['config']
    require(all(cfg[k] == v for k, v in TRAINING.items()), 'Different training parameters')
    (source,) = (s for s in cfg['sources'] if s['key'] == 'hcpcs')
    rule = resolve_rule('R001', dict(implementation_commit=cfg['transform_commit']))
    require(
        manifest['manifest_id'] == FEATURE_ID
        and manifest['stage'] == 'features'
        and manifest['state'] == 'complete',
        'Incorrect feature release',
    )
    parts = manifest['payload']
    roles = dict(features='feature_partitions', edges='edge_partitions', candidates='rule_candidates')
    paths = {k: checked_files(root, parts[name], PARTITIONS) for k, name in roles.items()}
    hashes = {
        name: hashlib.sha256(b''.join(bytes.fromhex(a['sha256']) for a in parts[name])).hexdigest()
        for name in roles.values()
    }
    # The national identity comparison must not compete with retained
    # materializations from the episode pass. Keep any spill outside Git.
    with TemporaryDirectory(prefix='fs-replay-') as spill:
        settings = dict(
            memory_limit='2GB',
            threads=2,
            preserve_insertion_order=False,
            temp_directory=spill,
            max_temp_directory_size='20GB',
        )
        with duckdb.connect(config=settings) as db:
            result = measure(db, **paths)
            verify_expected(result)
        with duckdb.connect(config=settings) as db:
            comparison = holdout(db, paths['features'], paths['edges'])
    return dict(
        mode='retrospective',
        manifest=FEATURE_ID,
        protocol=PROTOCOL,
        source_sha256=source['sha256'],
        transform_commit=cfg['transform_commit'],
        rule=dict(
            id=rule['rule_id'],
            rule_hash=rule['rule_hash'],
            config_hash=rule['config_hash'],
            minimum_lines=rule['config']['minimum_lines'],
            ratio_multiplier=rule['config']['ratio_multiplier'],
        ),
        partition_hashes=hashes,
        verified_partitions=sum(map(len, paths.values())),
        preliminary_comparison=comparison,
        **result,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--synthetic', action='store_true')
    mode.add_argument('--root', type=Path, help='Local campaign directory with build_root and artifact_root')
    args = parser.parse_args(argv)
    if args.synthetic:
        with TemporaryDirectory() as tmp, duckdb.connect() as db:
            result = dict(mode='synthetic', **measure(db, **synthetic_inputs(Path(tmp))))
    else:
        result = replay(args.root.resolve(strict=True))
    # This command never reads private case data or grants authority to promote.
    study = dict(groups={key: [] for key in review_metrics.BUDGETS}, observations={})
    review = review_metrics.summarize(study, {}, [], 0, blocks=['no_review_records_supplied'])
    draft = drafts.summarize([])
    result.update(
        review_status=review['status'],
        draft_status=draft['status'],
        draft_enabled=draft['enabled'],
        training=TRAINING,
    )
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
