"""Freeze a private, equal-capacity experiment before asking anyone to review it.

Only operator-selected, verified investigation artifacts enter the sampling frame.
This module has no HTTP endpoint. Selection metadata never enters case JSON.
"""

from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow as pa

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.curation.common import npi
from fraud_buster.detection.growth import evaluate_growth, month_index, month_name
from fraud_buster.detection.registry import validate_rule
from fraud_buster.investigations.entity_groups import feature_grouping
from fraud_buster.investigations.evaluation import case_observable
from fraud_buster.investigations.references import interval_context
from fraud_buster.investigations.hypotheses import GROWTH
from fraud_buster.investigations.io import config, engine, literal, load_json, parquet_sql, require_inputs
from fraud_buster.investigations.lineage import require_predecessors
from fraud_buster.operations.screening_intake import EXPECTED_COUNT


BUDGETS = dict(baseline=20, model=20, borderline=10, controls=10)


def _batch_rule(rule):
    record = validate_rule(rule)
    if (
        record['rule_id'] != 'R001'
        or record['config']['ratio_multiplier'] != '4'
        or record['config']['minimum_lines'] != 100
    ):
        raise ValueError('No matching batch predicate for this configuration')


def replay_growth(counts, end_month, rule):
    """Run the configured evaluator and the production SQL predicate on one calendar."""
    _batch_rule(rule)
    result = evaluate_growth(counts, end_month, rule)
    end = month_index(end_month)
    series = [counts.get(month_name(i)) for i in range(end - 8, end + 1)]
    with duckdb.connect(config={'threads': 1}) as db:
        eligible, passes = db.execute(
            f"""
            WITH history AS (SELECT list_sort(x[1:6]) AS b, x[7:9] AS s
                              FROM (SELECT ?::BIGINT[] AS x)),
            measures AS (SELECT b[3]::HUGEINT+b[4] AS baseline_twice,
              list_min(s) AS minimum_scoring_lines,
              CASE WHEN list_count(b)=6 AND list_count(s)=3 AND list_median(b)>0
                   THEN 'evaluable' ELSE 'not_evaluable_history' END AS eligibility FROM history)
            SELECT eligibility='evaluable', {GROWTH} FROM measures""",
            [series],
        ).fetchone()
    expected = (
        'not_evaluable'
        if not eligible
        else 'completed_with_signals'
        if passes
        else 'completed_without_signals'
    )
    if expected != result['outcome']:
        raise IntegrityFailure('Configured growth and batch screen disagree')
    return result


def choose_vintage(versions, decision_cutoff):
    """Prefer the last archived release and processing vintage available at cutoff.

    If none exists, label the earliest available reconstruction retrospective.
    A record's as_of is when its *complete* scoring inputs became available.
    """

    def parsed(value):
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError('Expected ISO date')
        return value

    parsed(decision_cutoff)
    releases = {(parsed(row['release_date']), parsed(row['as_of'])): row for row in versions}
    if not releases or len(releases) != len(versions):
        raise ValueError('Missing or ambiguous archive vintage')
    prior = [k for k in releases if max(k) <= decision_cutoff]
    selected = max(prior) if prior else min(releases, key=lambda k: (max(k), k))
    return dict(mode='point_in_time' if prior else 'retrospective', vintage=releases[selected])


def _mapping(db, table, records):
    db.register(table, pa.table({k: pa.array(v, type=pa.string()) for k, v in records.items()}))


def select_workload(db, excluded, related, seed):
    """Read candidates once. Keep both ranks private and bound the Python result."""
    _mapping(db, 'ownership', dict(member=list(related), entity=list(related.values())))
    omitted = {related.get(k, k) for k in excluded}
    _mapping(db, 'excluded', dict(entity=sorted(omitted)))
    db.execute("""CREATE TEMP TABLE eligible_work AS
        SELECT c.observation_id,c.billing_npi,c.hcpcs,c.service_month,c.family,c.baseline_twice,
               c.minimum_scoring_lines,c.minimum_ratio,c.anomaly_percentile,c.flagged,
               coalesce(o.entity, c.billing_npi) AS identity_group,
               bool_or(flagged) OVER (PARTITION BY c.billing_npi)
                 OR c.billing_npi IN (SELECT billing_npi FROM deterministic) AS any_flag
        FROM candidates c LEFT JOIN ownership o ON o.member=c.billing_npi
        WHERE coalesce(o.entity,c.billing_npi) NOT IN (SELECT entity FROM excluded)""")
    if db.execute("""SELECT count(*) FROM eligible_work WHERE anomaly_percentile IS NOT NULL
                  AND (NOT isfinite(anomaly_percentile) OR anomaly_percentile NOT BETWEEN 0 AND 1)""").fetchone()[
        0
    ]:
        raise ValueError('Invalid model ranks')
    # Select independently. Overlap of providers is different from overlap of observations.
    db.execute("""CREATE TEMP TABLE baseline AS SELECT * FROM eligible_work WHERE flagged
        QUALIFY row_number() OVER (PARTITION BY billing_npi ORDER BY minimum_ratio DESC,observation_id)=1
        ORDER BY minimum_ratio DESC, observation_id LIMIT 20""")
    db.execute("""CREATE TEMP TABLE ranked AS
        WITH best AS (SELECT * FROM eligible_work WHERE anomaly_percentile IS NOT NULL
             QUALIFY row_number() OVER (PARTITION BY billing_npi ORDER BY anomaly_percentile DESC,observation_id)=1),
        strata AS (SELECT *,row_number() OVER (PARTITION BY hcpcs, baseline_twice>=200
                   ORDER BY anomaly_percentile DESC, observation_id) AS turn FROM best)
        SELECT *,row_number() OVER (ORDER BY turn, anomaly_percentile DESC, observation_id) AS position
        FROM strata""")
    # Reserve borderline and control slots for distinct providers outside both top arms.
    db.execute("""CREATE TEMP TABLE borderline AS SELECT * FROM ranked WHERE position>20
        AND billing_npi NOT IN (SELECT billing_npi FROM baseline) ORDER BY position LIMIT 10""")
    db.execute("""CREATE TEMP TABLE unflagged AS SELECT * FROM ranked WHERE position>20 AND NOT any_flag
        AND billing_npi NOT IN (SELECT billing_npi FROM borderline)""")
    groups, observations = {}, {}
    for key, query in (
        ('baseline', 'baseline ORDER BY minimum_ratio DESC, observation_id'),
        ('model', 'ranked WHERE position<=20 ORDER BY position'),
        ('borderline', 'borderline ORDER BY position'),
        ('controls', f'unflagged ORDER BY sha256({literal(seed)}||observation_id), observation_id LIMIT 10'),
    ):
        rows = (
            db.execute(f"""SELECT observation_id,billing_npi,hcpcs,service_month,family,identity_group,
            baseline_twice,minimum_scoring_lines,minimum_ratio,anomaly_percentile,flagged,any_flag
            FROM {query}""")
            .to_arrow_table()
            .to_pylist()
        )
        groups[key] = []
        for item in rows:
            # DuckDB HUGEINT values arrive as exact decimal objects.
            item['baseline_twice'] = int(item['baseline_twice'])
            obs = item['observation_id']
            if obs in observations and item != observations[obs]:
                raise IntegrityFailure('Observation maps to conflicting evidence')
            observations[obs] = item
            groups[key].append(obs)

    def intersect(field):
        return sorted(
            set.intersection(*({observations[o][field] for o in groups[k]} for k in ('baseline', 'model')))
        )

    return dict(
        groups=groups,
        observations=observations,
        overlap=intersect('observation_id'),
        overlapping_providers=intersect('billing_npi'),
        overlapping_entities=intersect('identity_group'),
        excluded_providers=sorted(excluded),
        seed=seed,
        budgets=BUDGETS.copy(),
        control_population=db.execute('SELECT count(*) FROM unflagged').fetchone()[0],
        shortfall={k: n - len(groups[k]) for k, n in BUDGETS.items()},
        selection_rules=dict(
            version=1,
            baseline='greatest minimum R001 ratio per provider',
            model='peak train-relative percentile per provider, round robin by HCPCS and baseline median <100 or >=100',
            ties='descending percentile within each turn, then ascending observation ID',
            borderline='next ten ranked providers outside both top groups',
            controls='seeded SHA256 sample from remaining scored providers without any test-period deterministic flag',
            related='documented organization with billing NPI fallback',
        ),
    )


def _exclusions(receipt, synthetic):
    if synthetic and receipt is None:
        return []
    if not receipt or receipt.get('state') != 'complete' or receipt.get('importer') != 'screening_intake_v1':
        raise ValueError('The existing 24-case intake receipt is required')
    basis = receipt['selection_basis']
    if (
        len(basis['records']) != EXPECTED_COUNT
        or canonical_id('screening_selection_v1', basis) != receipt['selection_id']
    ):
        raise IntegrityFailure('Showcase receipt integrity differs')
    identities = {canonical_id('screening_record_v1', r['record']) for r in basis['records']}
    if len(identities) != EXPECTED_COUNT:
        raise IntegrityFailure('Duplicate showcase record')
    names = {row['record']['npi'] for row in basis['records']}
    if any(npi(name) != (name, 'structurally_valid') for name in names):
        raise IntegrityFailure('Invalid showcase provider')
    return sorted(names)


def freeze_archive(versions, *, decision_cutoff, **controls):
    """Resolve a frozen input set before reading any candidate ranks or labels."""
    index = [
        dict(release_date=v['release_date'], as_of=config(v['protocol'])['as_of'], inputs=v) for v in versions
    ]
    chosen = choose_vintage(index, decision_cutoff)['vintage']
    return freeze_workload(**chosen['inputs'], decision_cutoff=decision_cutoff, **controls)


def reference_evidence(observations, interval_facts, cutoff):
    # The same exact-NPI historical interval gate as the investigation pipeline.
    # Later disclosures, third-party claims and current snapshots cannot qualify.
    facts = [
        r
        for item in interval_facts
        for r in load_json(item)
        if r.get('authoritative')
        and r.get('kind') == 'exclusion'
        and r.get('match_basis') == 'exact_npi'
        and r.get('history_coverage') == 'qualified_historical_intervals'
        and r['known_at'] <= cutoff
    ]
    corroboration = {}
    for obs, item in observations.items():
        context = interval_context(facts, item['billing_npi'], 'billing', item['service_month'], cutoff)
        if context['status'] == 'known_overlap':
            corroboration[obs] = {
                r['fact_id']: r['known_at'] for r in facts if r['fact_id'] in context['fact_ids']
            }
    return corroboration


def freeze_workload(
    *,
    protocol,
    qualified,
    references,
    features,
    scores,
    settings,
    rule,
    release_date,
    decision_cutoff,
    max_seconds,
    cohort,
    synthetic=False,
    showcase_receipt=None,
):
    """Pin the exact campaign and workload without depending on the graph stage."""
    _batch_rule(rule)
    if type(max_seconds) is not int or max_seconds < 1 or type(synthetic) is not bool:
        raise ValueError('Prespecify a positive active-time limit for each method')
    excluded = _exclusions(showcase_receipt, synthetic)
    cfg = config(protocol)
    if rule['implementation_commit'] != cfg['transform_commit']:
        raise ValueError('Rule version does not match this campaign')
    stages = dict(qualified=qualified, references=references, features=features, scores=scores)
    require_inputs(protocol, *stages.values())
    for name, stage in stages.items():
        if stage['stage'] != name:
            raise ValueError('Incorrect investigation stage')
        require_predecessors(stage, stages, protocol)
    source = next(item for item in cfg['sources'] if item['key'] == 'hcpcs')
    dataset = 'medicaid-provider-spending'
    revision = canonical_id('dataset_revision', dict(dataset_id=dataset, artifact_hash=source['sha256']))
    path = Path(settings['raw_root']) / source['filename']
    native = dict(
        root=str(path.parent),
        uri=path.as_uri(),
        sha256=source['sha256'],
        bytes=source['bytes'],
        dataset_id=dataset,
        revision_id=revision,
    )
    stamp = choose_vintage([dict(release_date=release_date, as_of=cfg['as_of'])], decision_cutoff)
    if release_date < cfg['test_end'] + '-01' or cfg['test_end'] >= '2024-01':
        raise ValueError('Test period must precede publication and exclude preliminary data')
    _, related, _ = feature_grouping(features, protocol, cfg, settings['artifact_root'])
    with TemporaryDirectory(dir=settings['build_root']) as folder, engine(settings, folder) as db:
        rows = parquet_sql(features['payload']['feature_partitions'])
        period = (
            f'service_month>{literal(cfg["validation_end"])} AND service_month<={literal(cfg["test_end"])}'
        )
        db.execute(f"""CREATE VIEW test_features AS SELECT *, {GROWTH} AS flagged FROM {rows}
                       WHERE eligibility='evaluable' AND {period}""")
        # A dated exclusion can be detected even in a month without nine months
        # of history. Count every deterministic lead before choosing controls.
        triggers = features['payload']['rule_candidates']
        if len(triggers) != len(features['payload']['feature_partitions']):
            raise IntegrityFailure('Missing deterministic candidate partition')
        db.execute(f"""CREATE TEMP TABLE deterministic AS
                       SELECT DISTINCT billing_npi FROM {parquet_sql(triggers)} WHERE {period}""")
        parts = scores['payload']['score_partitions']
        if parts:
            if not synthetic and not scores['payload']['model_artifacts']:
                raise IntegrityFailure('Scoring artifacts are unavailable')
            db.execute(f"""CREATE VIEW ranked_scores AS SELECT * FROM {parquet_sql(parts)} WHERE {period}""")
            db.execute("""CREATE VIEW candidates AS SELECT f.*, s.anomaly_percentile, s.training_member
                FROM test_features f LEFT JOIN ranked_scores s
                USING(observation_id, billing_npi, hcpcs, family, service_month)""")
            n, leaked = db.execute("""SELECT count(anomaly_percentile),
                bool_or(training_member IS DISTINCT FROM false) FILTER (WHERE anomaly_percentile IS NOT NULL)
                FROM candidates""").fetchone()
            if n != db.execute('SELECT count(*) FROM ranked_scores').fetchone()[0] or leaked:
                raise IntegrityFailure('Score population mismatch or training leakage')
        else:
            db.execute(
                'CREATE VIEW candidates AS SELECT *, NULL::DOUBLE AS anomaly_percentile FROM test_features'
            )
        sample = select_workload(db, excluded, related, cfg['seed'])
        # Outcome documents are a separate evaluation input. They never enter ranks.
        db.execute('CREATE VIEW features AS SELECT * FROM test_features')
        db.execute('CREATE VIEW scored AS SELECT * FROM candidates WHERE anomaly_percentile IS NOT NULL')
        cases = []
        for artifact in references['payload']['case_benchmark']:
            for case in load_json(artifact):
                if case['known_at'] <= min(decision_cutoff, cfg['as_of']):
                    keys = ('npi', 'case_key', 'known_at', 'eligible', 'split', 'identity_group')
                    cases.append(
                        {k: case[k] for k in keys if k in case}
                        | dict(observable=case_observable(db, case, cfg))
                    )
    corroboration = reference_evidence(
        sample['observations'], references['payload']['interval_facts'], min(decision_cutoff, cfg['as_of'])
    )
    plan = dict(
        contract_version=1,
        synthetic=synthetic,
        source=native,
        scope=dict(
            dataset='hcpcs',
            program='Medicaid',
            provider_role='billing',
            cohort=cohort,
            revision_ids=[revision],
        ),
        release_date=release_date,
        decision_cutoff=decision_cutoff,
        mode=stamp['mode'],
        campaign_as_of=cfg['as_of'],
        rule=rule,
        score_version=scores['manifest_id'],
        protocol_id=protocol['manifest_id'],
        feature_version=features['manifest_id'],
        reference_version=references['manifest_id'],
        exclusion_version=showcase_receipt['selection_id'] if showcase_receipt else None,
        service_period=[month_name(month_index(cfg['validation_end']) + 1), cfg['test_end']],
        max_seconds_per_method=max_seconds,
        benchmarks=cases,
        corroboration=corroboration,
        **sample,
    )
    return plan | {'sample_id': canonical_id('review_comparison_v1', plan)}


def validate_plan(study):
    data = {k: v for k, v in study.items() if k != 'sample_id'}
    namespace = 'threshold_study_v1' if study.get('kind') == 'threshold_study_v1' else 'review_comparison_v1'
    if study['sample_id'] != canonical_id(namespace, data):
        raise IntegrityFailure('Frozen study has changed')
