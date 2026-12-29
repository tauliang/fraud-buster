"""Source-qualified train-only anomaly ranking; scores are never fraud probabilities."""
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import batched, zip_longest
import json
import math
import pickle
import time
from uuid import uuid4

import duckdb
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import RobustScaler
from sklearn.ensemble import IsolationForest
from threadpoolctl import threadpool_limits
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.storage.artifacts import verify_artifact
from fraud_buster.storage.mounts import artifact_path
from fraud_buster.models.experiments import _model_lock
from fraud_buster.investigations.io import config,require_inputs,engine,parquet_sql,literal,store,store_json,load_json
from fraud_buster.investigations.contracts import Settings, make_manifest, validate_manifest
from fraud_buster.investigations.execution import ExecutionLimit, run_supervised
from fraud_buster.investigations.checkpoints import commit_unit, execution_policy_id, load_unit
from fraud_buster.investigations.sampling import training_query
from fraud_buster.investigations.selections import persist_cohorts
from fraud_buster.investigations.hypotheses import FEATURES
from fraud_buster.investigations.entity_groups import feature_grouping


def matrix(rows):
    return np.array([[r.get(k) if r.get(k) is not None else np.nan for k in FEATURES] for r in rows],dtype=np.float64)


@lru_cache(maxsize=131_072)
def heldout_entity(npi,seed):
    return int(canonical_id('billing_entity_holdout',dict(npi=npi,seed=seed))[:8],16)%5==0


@dataclass(frozen=True)
class HoldoutGrouping:
    artifact_id: str | None
    members: dict[str, str]
    curator_key_fingerprint: str | None

    def is_heldout(self, npi, seed):
        return heldout_entity(self.members.get(npi, npi), seed)

    def metadata(self, grouped, total):
        if self.artifact_id is None:
            return {}
        return dict(organization_group_artifact=self.artifact_id,
                    organization_curator_key_fingerprint=self.curator_key_fingerprint,
                    related_organization_groups='partially_qualified' if grouped else 'unqualified',
                    organization_group_coverage=dict(grouped_observations=grouped, ungrouped_observations=total-grouped))


def fitted_model(rows,cfg):
    imputer=SimpleImputer(strategy='median',keep_empty_features=True,add_indicator=True)
    train=imputer.fit_transform(matrix(rows));scaler=RobustScaler();train=scaler.fit_transform(train)
    if train.shape[1]>cfg['feature_limit']:raise ValueError('Transformed feature budget exceeded')
    model=IsolationForest(n_estimators=256,max_samples=256,contamination='auto',random_state=cfg['seed'],n_jobs=2).fit(train)
    return imputer,scaler,model


def training_transform_hash(imputer,scaler):
    return canonical_id('training_transform',dict(medians=[float(x) if math.isfinite(x) else None for x in imputer.statistics_],center=scaler.center_.tolist(),scale=scaler.scale_.tolist()))


def sensitivity_samples(training, cfg, grouping):
    heldout = grouping.is_heldout if grouping.members else heldout_entity
    return (
        ('billing_entity_holdout', [r for r in training if not heldout(r['billing_npi'], cfg['seed'])]),
        ('prepandemic', [r for r in training if r['service_month'] < '2020-01']),
    )


def training_provider_count(rows):
    return len({r['billing_npi'] for r in rows if r['billing_npi'] is not None})


def fit_sensitivity(training,cfg,work,index,settings,lock_hash,grouping):
    variants={};metadata={};files=[]
    for name,rows in sensitivity_samples(training, cfg, grouping):
        if training_provider_count(rows)<cfg['min_training_providers']:
            metadata[name]=dict(status='not_evaluable_training_support',training_rows=len(rows),scored_observations=0);continue
        fitted=fitted_model(rows,cfg);imputer,scaler,_=fitted
        path=work/f'{name}-{index}.pickle';path.write_bytes(pickle.dumps(fitted,protocol=5));artifact=store(path,settings['artifact_root']);files.append(artifact)
        variants[name]=fitted
        metadata[name]=dict(status='evaluated_billing_npi_groups' if name=='billing_entity_holdout' else 'evaluated',training_rows=len(rows),
            training_ids=[r['observation_id'] for r in rows],transform_hash=training_transform_hash(imputer,scaler),artifact=artifact,features=FEATURES,
            model_lock_hash=lock_hash,scored_observations=0,related_organization_groups='unqualified',
            interpretation='sensitivity_ranking_not_fraud_accuracy',sampling='subset_of_frozen_provider_year_training_sample')
    return variants,metadata,files


def load_trusted_model(model,settings):
    artifact=model['artifact'];root=Path(settings['artifact_root']).resolve()
    if model['features']!=FEATURES or Path(artifact['root']).resolve()!=root or not verify_artifact(artifact) or artifact['bytes']>64*1024**2:
        raise ValueError('Untrusted model artifact or schema')
    lock_hash,_=_model_lock()
    if model['model_lock_hash']!=lock_hash:raise ValueError('Model runtime differs')
    # Only internal immutable manifests under the configured trusted root reach this loader.
    return pickle.loads(artifact_path(artifact).read_bytes())


OBSERVATION_COLUMNS = ('observation_id', 'billing_npi', 'hcpcs', 'family', 'service_month', 'period_status')
FEATURE_COLUMNS = ','.join((*OBSERVATION_COLUMNS, 'eligibility', *FEATURES))
SCORE_SCHEMA = pa.schema(
    [(name, pa.string()) for name in OBSERVATION_COLUMNS]
    + [('anomaly_score', pa.float64()), ('anomaly_percentile', pa.float64()), ('training_member', pa.bool_()),
       ('entity_holdout_score', pa.float64()), ('prepandemic_score', pa.float64())]
)


@dataclass
class FamilyInventory:
    partitions: list = field(default_factory=list)
    eligible: int = 0
    insufficient_history: int = 0
    training_providers: int = 0


def family_inventory(db, partitions, training_end):
    """Count exact cohort support and denominators, opening one partition at a time."""
    inventory = defaultdict(FamilyInventory)
    training_filter = "eligibility='evaluable' AND service_month<=?"
    for partition in partitions:
        for family, total, eligible, training_providers in db.execute(f"""
            SELECT family, count(*), count(*) FILTER (WHERE eligibility='evaluable'),
                   count(DISTINCT billing_npi) FILTER (WHERE {training_filter})
            FROM {parquet_sql([partition])} GROUP BY family
        """, [training_end]).fetchall():
            if not family:
                raise ValueError('Feature partition has an invalid family')
            unit = inventory[family]
            unit.partitions.append(partition)
            unit.eligible += eligible
            unit.insufficient_history += total - eligible
            unit.training_providers += training_providers

    # The producer puts a whole family in one file. Imported/fixture partitions
    # can split families and repeat providers, so recompute that distinct count
    # over the exact subset for those families.
    for family, unit in inventory.items():
        if len(unit.partitions) > 1 and unit.training_providers:
            unit.training_providers = db.execute(f"""
                SELECT count(DISTINCT billing_npi) FROM {parquet_sql(unit.partitions)}
                WHERE family=? AND {training_filter}
            """, [family, training_end]).fetchone()[0]
    return inventory


def rule_inventory(db, partitions):
    inventory = defaultdict(list)
    for artifact in partitions:
        # Empty rule artifacts in older fixtures have only an observation-ID column.
        if pq.read_metadata(artifact_path(artifact)).num_rows:
            families = db.execute(f'SELECT DISTINCT family FROM {parquet_sql([artifact])}').fetchall()
            for family, in families:
                inventory[family].append(artifact)
    return inventory


def select_seeds(db, cfg, features, *, family=None, scored_family=None):
    rule_partitions = features['payload']['rule_candidates']
    columns = ','.join(OBSERVATION_COLUMNS)
    pool = "SELECT " + columns + ",anomaly_score,training_member,false AS deterministic FROM scores"
    if rule_partitions:
        # Scored rows already carry the immutable feature keys. Read feature
        # rows only to recover deterministic candidates with no model score.
        rule_source = parquet_sql(rule_partitions)
        rule_filter = f'WHERE family={literal(family)}' if family is not None else ''
        rule_only = {
            None: 'ANTI JOIN scores USING(observation_id,family,service_month)',
            True: "WHERE feature_source.eligibility IS DISTINCT FROM 'evaluable'",
            False: '',
        }[scored_family]
        pool = f"""
            WITH rules AS (
                SELECT DISTINCT observation_id,family,service_month FROM {rule_source} {rule_filter}
            )
            SELECT {columns},anomaly_score,training_member,r.observation_id IS NOT NULL AS deterministic
            FROM scores LEFT JOIN rules r USING(observation_id,family,service_month)
            UNION ALL
            SELECT {columns},NULL AS anomaly_score,NULL AS training_member,true AS deterministic
            FROM rules JOIN feature_source USING(observation_id,family,service_month) {rule_only}
        """

    budget = cfg['seed_budget']
    key = 'struct_pack(neg_score := -anomaly_score, id := observation_id)'
    seed_fields = (*OBSERVATION_COLUMNS, 'anomaly_score', 'training_member', 'deterministic')
    row = 'struct_pack(' + ','.join(f'{name} := {name}' for name in seed_fields) + ')'
    # Only the best budget rows of each channel can enter a cohort. Count the
    # full union and preserve score-descending, nulls-last, observation-ID ties.
    result = db.execute(f"""
        SELECT family,service_month,count(*),
               arg_min({row}, {key}, {budget}) FILTER (WHERE deterministic),
               arg_min({row}, {key}, {budget}) FILTER (WHERE NOT deterministic)
        FROM ({pool}) AS seed_pool GROUP BY family,service_month ORDER BY family,service_month
    """).fetchall()
    for family, month, count, deterministic, model_only in result:
        deterministic = deterministic or []
        model_only = model_only or []
        reserved = min(budget // 2, len(deterministic))
        model_count = min(budget - reserved, len(model_only))
        chosen = deterministic[:reserved] + model_only[:model_count]
        if len(chosen) < budget:
            remaining = deterministic[reserved:] + model_only[model_count:]
            remaining.sort(key=lambda r: (r['anomaly_score'] is None, -(r['anomaly_score'] or 0), r['observation_id']))
            chosen.extend(remaining[:budget - len(chosen)])
        seeds = [
            r | {'selection_reason': 'deterministic_concern' if r['deterministic'] else 'model_only'}
            for r in chosen
        ]
        yield dict(family=family, service_month=month, seeds=seeds, eligible_observations=count,
                   unselected_observations=count - len(seeds),
                   selection_policy='stable_rank_half_deterministic_then_model_only_with_backfill',
                   evaluation='temporal_continuation_unseen_entity_not_established')


def score_family(db, family, training, cfg, work, settings, feature_id, lock_hash, packages, grouping):
    imputer, scaler, model = fitted_model(training, cfg)
    transformed_training = scaler.transform(imputer.transform(matrix(training)))
    reference = np.sort(-model.score_samples(transformed_training))
    model_path = work / 'model.pickle'
    model_path.write_bytes(pickle.dumps((imputer, scaler, model), protocol=5))
    artifact = store(model_path, settings['artifact_root'])
    model_path.unlink()
    metadata = dict(
        family=family, artifact=artifact, features=FEATURES, training_rows=len(training),
        training_ids=[r['observation_id'] for r in training],
        sampling=[dict(observation_id=r['observation_id'], inclusion_probability=r['inclusion_probability']) for r in training],
        transform_hash=training_transform_hash(imputer, scaler),
        model_lock_hash=lock_hash, packages=packages, training_end=cfg['training_end'],
        rank_reference=dict(method='train_empirical_cdf_right_closed', scores=reference.tolist(),
                            interpretation='relative_anomaly_rank'),
        evaluation='temporal_continuation',
        unseen_entity_status='billing_npi_sensitivity_separate_related_groups_unqualified',
    )
    variants, sensitivity, variant_files = fit_sensitivity(training, cfg, work, 0, settings, lock_hash, grouping)
    metadata['sensitivity'] = sensitivity
    heldout = grouping.is_heldout if grouping.members else heldout_entity
    out = work / 'scores.parquet'
    scored = 0
    grouped = 0
    previous_id = None
    with db.execute("""
        SELECT * FROM feature_source WHERE eligibility='evaluable' ORDER BY observation_id
    """).to_arrow_reader(cfg['score_batch_rows']) as reader:
        with pq.ParquetWriter(out, SCORE_SCHEMA, compression='zstd') as writer:
            for batch in reader:
                rows = batch.to_pylist()
                if grouping.members:
                    grouped += sum(row['billing_npi'] in grouping.members for row in rows)
                for row in rows:
                    identity = row['observation_id']
                    if identity is None or (previous_id is not None and identity <= previous_id):
                        raise ValueError('Feature observations must have unique ordered score identities')
                    previous_id = identity
                batch_matrix = matrix(rows)
                values = scaler.transform(imputer.transform(batch_matrix))
                scores = -model.score_samples(values)
                percentiles = np.searchsorted(reference, scores, side='right') / len(reference)
                records = [
                    {key: row[key] for key in OBSERVATION_COLUMNS}
                    | dict(anomaly_score=float(score), anomaly_percentile=float(percentile),
                           training_member=row['service_month'] <= cfg['training_end'],
                           entity_holdout_score=None, prepandemic_score=None)
                    for row, score, percentile in zip(rows, scores, percentiles, strict=True)
                ]
                for name, (variant_imputer, variant_scaler, variant_model) in variants.items():
                    indices = [
                        i for i, row in enumerate(rows)
                        if row['service_month'] > cfg['training_end']
                        and (name != 'billing_entity_holdout' or heldout(row['billing_npi'], cfg['seed']))
                    ]
                    if not indices:
                        continue
                    values = variant_scaler.transform(variant_imputer.transform(batch_matrix[indices]))
                    ranked = -variant_model.score_samples(values)
                    column = 'entity_holdout_score' if name == 'billing_entity_holdout' else 'prepandemic_score'
                    for i, value in zip(indices, ranked, strict=True):
                        records[i][column] = float(value)
                    sensitivity[name]['scored_observations'] += len(indices)
                writer.write_table(pa.Table.from_pylist(records, schema=SCORE_SCHEMA))
                scored += len(records)
    for value in sensitivity.values():
        if value['scored_observations'] == 0 and value['status'].startswith('evaluated'):
            value['status'] = 'not_evaluable_future_support'
    holdout = sensitivity['billing_entity_holdout']
    if grouped:
        metadata['unseen_entity_status'] = 'sensitivity_with_documented_group_coverage'
        if holdout['status'] == 'evaluated_billing_npi_groups':
            holdout['status'] = 'evaluated_documented_groups_with_npi_fallback'
    holdout.update(grouping.metadata(grouped, scored))

    scores = store(out, settings['artifact_root'])
    out.unlink()
    descriptor = store_json(dict(models=[metadata], feature_manifest_id=feature_id, model_lock_hash=lock_hash), settings)
    return [descriptor], [artifact, *variant_files], [scores], scored


def _family_cohorts(db, family, scores, rule_parts, cfg):
    if not scores and not rule_parts:
        return iter(())
    if scores:
        db.execute(f'CREATE OR REPLACE VIEW scores AS SELECT * FROM {parquet_sql(scores)}')
    else:
        columns = ','.join(OBSERVATION_COLUMNS)
        db.execute(f"""CREATE OR REPLACE VIEW scores AS SELECT {columns},
            NULL::DOUBLE AS anomaly_score,NULL::BOOLEAN AS training_member FROM feature_source WHERE false""")
    return select_seeds(db, cfg, {'payload': {'rule_candidates': rule_parts}}, family=family,
                        scored_family=bool(scores))


def _fit_family(db, family, unit, rule_parts, training, supported, cfg, work, settings, feature_id, lock_hash, packages,
                grouping):
    metadata, models, scores, scored = [], [], [], 0
    if supported:
        metadata, models, scores, scored = score_family(db, family, training, cfg, work, settings,
                                                       feature_id, lock_hash, packages, grouping)
        if scored != unit.eligible:
            raise ValueError('Scored rows do not match family eligibility')
    selection, selected = persist_cohorts(_family_cohorts(db, family, scores, rule_parts, cfg), settings)
    return dict(
        status='complete' if scores else 'unsupported',
        artifacts=dict(model_artifacts=metadata, models=models, score_partitions=scores, selection=selection),
        counts=dict(eligible=unit.eligible, scored=scored, selected_scored=selected,
                    insufficient_history=unit.insufficient_history, unsupported=unit.eligible - scored,
                    training_providers=unit.training_providers),
    )


def _validate_family_result(result, unit, supported):
    counts, artifacts = result['counts'], result['artifacts']
    if (counts.keys() != {'eligible', 'scored', 'selected_scored', 'insufficient_history', 'unsupported', 'training_providers'}
            or artifacts.keys() != {'model_artifacts', 'models', 'score_partitions', 'selection'}):
        raise ValueError('Scoring checkpoint accounting fields differ')
    if result['status'] != ('complete' if supported else 'unsupported'):
        raise ValueError('Scoring checkpoint status differs from frozen sample support')
    if (
        counts['eligible'] != unit.eligible
        or counts['insufficient_history'] != unit.insufficient_history
        or counts['training_providers'] != unit.training_providers
        or counts['selected_scored'] > counts['scored']
    ):
        raise ValueError('Scoring checkpoint denominators differ from family inventory')
    if result['status'] == 'complete':
        valid = (counts['scored'] == unit.eligible and not counts['unsupported']
                 and len(artifacts['score_partitions']) == len(artifacts['model_artifacts']) == 1
                 and bool(artifacts['models']))
    else:
        valid = (result['status'] == 'unsupported' and not counts['scored'] and counts['unsupported'] == unit.eligible
                 and not any(artifacts[k] for k in ('score_partitions', 'model_artifacts', 'models')))
    if not valid:
        raise ValueError('Scoring checkpoint family result is incomplete')


def _validate_score_scope(db, artifact, expected_rows, cfg, grouping, holdout_supported):
    if pq.read_schema(artifact_path(artifact)) != SCORE_SCHEMA:
        raise ValueError('Scoring checkpoint score schema differs')
    columns = ','.join(OBSERVATION_COLUMNS)
    match = ' AND '.join(f'f.{name} IS NOT DISTINCT FROM s.{name}' for name in OBSERVATION_COLUMNS)
    source = parquet_sql([artifact])
    total, distinct, ranked, holdout, prepandemic = db.execute(f"""
        SELECT count(*), count(DISTINCT observation_id), count(*) FILTER (
            WHERE isfinite(anomaly_score) AND anomaly_percentile BETWEEN 0 AND 1
        ), count(entity_holdout_score), count(prepandemic_score)
        FROM {source}
    """).fetchone()
    if total != expected_rows or distinct != total or ranked != total:
        raise ValueError('Scoring checkpoint score rows or keys are incomplete')
    feature_keys = f"(SELECT {columns} FROM feature_source WHERE eligibility='evaluable') f"
    score_keys = f'(SELECT {columns} FROM {source}) s'
    # Build one hash join at a time so a cached family can be checked within
    # the same DuckDB memory/spill allocation as a fresh score.
    for left, right in ((feature_keys, score_keys), (score_keys, feature_keys)):
        if db.execute(f'SELECT 1 FROM {left} ANTI JOIN {right} ON {match} LIMIT 1').fetchone():
            raise ValueError('Scoring checkpoint score identities differ from eligible feature rows')
    grouped = 0
    if grouping.members:
        grouped, wrong = db.execute(f"""
            SELECT count(*), count(*) FILTER (WHERE (s.entity_holdout_score IS NOT NULL) <>
                (a.heldout AND s.service_month > ? AND ?))
            FROM {source} s JOIN related_holdout_assignments a USING (billing_npi)
        """, [cfg['training_end'], holdout_supported]).fetchone()
        if wrong:
            raise ValueError('Scoring checkpoint documented holdout assignment differs')
    return {'billing_entity_holdout': holdout, 'prepandemic': prepandemic}, grouped


def _validate_training_metadata(artifacts, family, training, cfg, feature_id, lock_hash, sensitivity_counts,
                                samples, grouping, grouped, total):
    descriptor = load_json(artifacts['model_artifacts'][0])
    if (not isinstance(descriptor, dict) or descriptor.get('feature_manifest_id') != feature_id
            or descriptor.get('model_lock_hash') != lock_hash or not isinstance(descriptor.get('models'), list)
            or len(descriptor['models']) != 1 or not isinstance(descriptor['models'][0], dict)):
        raise ValueError('Scoring checkpoint model descriptor differs from feature predecessor or lock')
    model = descriptor['models'][0]
    identifiers = [r['observation_id'] for r in training]
    sampling = [dict(observation_id=r['observation_id'], inclusion_probability=r['inclusion_probability'])
                for r in training]
    if (model.get('family') != family or model.get('features') != FEATURES
            or model.get('model_lock_hash') != lock_hash or model.get('training_end') != cfg['training_end']
            or model.get('training_rows') != len(training) or model.get('training_ids') != identifiers
            or model.get('sampling') != sampling or len(set(identifiers)) != len(identifiers)):
        raise ValueError('Scoring checkpoint model metadata differs from the frozen family sample')
    reference = model.get('rank_reference', {})
    scores = reference.get('scores') if isinstance(reference, dict) else None
    if (not isinstance(scores, list) or len(scores) != len(training)
            or reference.get('method') != 'train_empirical_cdf_right_closed'
            or reference.get('interpretation') != 'relative_anomaly_rank'
            or any(not isinstance(value, float) or not math.isfinite(value) for value in scores)
            or scores != sorted(scores)):
        raise ValueError('Scoring checkpoint train-only rank reference is invalid')
    binaries = [model.get('artifact')]
    sensitivity = model.get('sensitivity')
    if not isinstance(sensitivity, dict) or sensitivity.keys() != sensitivity_counts.keys():
        raise ValueError('Scoring checkpoint sensitivity metadata is incomplete')
    for name, rows in samples:
        variant = sensitivity[name]
        if (not isinstance(variant, dict) or variant.get('training_rows') != len(rows)
                or variant.get('scored_observations') != sensitivity_counts[name]):
            raise ValueError('Scoring checkpoint sensitivity denominators differ')
        if name == 'billing_entity_holdout' and any(variant.get(k) != v for k,v in grouping.metadata(grouped,total).items()):
            raise ValueError('Scoring checkpoint documented holdout coverage differs')
        if training_provider_count(rows) < cfg['min_training_providers']:
            if (variant.get('status') != 'not_evaluable_training_support'
                    or sensitivity_counts[name] != 0 or 'artifact' in variant):
                raise ValueError('Scoring checkpoint sensitivity sample is unsupported')
            continue
        status = 'evaluated_billing_npi_groups' if name == 'billing_entity_holdout' else 'evaluated'
        if name == 'billing_entity_holdout' and grouped:
            status = 'evaluated_documented_groups_with_npi_fallback'
        if sensitivity_counts[name] == 0:
            status = 'not_evaluable_future_support'
        if (variant.get('status') != status or variant.get('features') != FEATURES
                or variant.get('model_lock_hash') != lock_hash
                or variant.get('training_ids') != [r['observation_id'] for r in rows]):
            raise ValueError('Scoring checkpoint sensitivity sample differs')
        binaries.append(variant.get('artifact'))
    if binaries != artifacts['models']:
        raise ValueError('Scoring checkpoint model artifacts differ from metadata')


def _validate_cached_family(db, result, family, rule_parts, training, cfg, feature_id, lock_hash, grouping):
    artifacts = result['artifacts']
    scores = artifacts['score_partitions']
    if scores:
        samples = sensitivity_samples(training, cfg, grouping)
        supported = training_provider_count(samples[0][1]) >= cfg['min_training_providers']
        total = result['counts']['scored']
        sensitivity_counts, grouped = _validate_score_scope(db, scores[0], total, cfg, grouping, supported)
        _validate_training_metadata(artifacts, family, training, cfg, feature_id, lock_hash, sensitivity_counts,
                                    samples, grouping, grouped, total)

    selected = 0
    cohorts = _family_cohorts(db, family, scores, rule_parts, cfg)
    for chunk, artifact in zip_longest(batched(cohorts, 24), artifacts['selection']):
        if chunk is None or artifact is None or load_json(artifact) != {'cohorts': list(chunk)}:
            raise ValueError('Scoring checkpoint selection differs from the frozen family policy')
        selected += sum(seed['anomaly_score'] is not None for cohort in chunk for seed in cohort['seeds'])
    if selected != result['counts']['selected_scored']:
        raise ValueError('Scoring checkpoint selected score count differs')


def _fit_score_population(features, protocol, settings, work, *, progress=None):
    cfg = config(protocol)
    require_inputs(protocol, features)
    if features['stage'] != 'features':
        raise ValueError('Scoring requires a qualified feature stage')
    grouping = HoldoutGrouping(*feature_grouping(features, protocol, cfg, settings['artifact_root']))
    lock_hash, packages = _model_lock()
    if len(FEATURES) > cfg['feature_limit']:
        raise ValueError('Feature budget exceeded')

    feature_id = features['manifest_id']
    feature_partitions = features['payload']['feature_partitions']
    if not feature_partitions or len({a['sha256'] for a in feature_partitions}) != len(feature_partitions):
        raise ValueError('Feature partition inventory is empty or duplicated')
    key = dict(stage='scores', config_hash=protocol['config_hash'], protocol_id=protocol['manifest_id'],
               predecessor_ids=[feature_id], source_commit=cfg['transform_commit'],
               dependency_lock_hash=cfg['dependency_lock_hash'], model_lock_hash=lock_hash,
               execution_policy_hash=execution_policy_id(settings))
    inventory_summary = []
    outputs = dict(model_artifacts=[], models=[], score_partitions=[], selection=[])
    with engine(settings, work) as db, threadpool_limits(limits=1):
        if grouping.members:
            npis = sorted(grouping.members)
            db.register('related_holdout_assignments', pa.table(dict(
                billing_npi=npis, heldout=[grouping.is_heldout(npi, cfg['seed']) for npi in npis])))
        families = family_inventory(db, feature_partitions, cfg['training_end'])
        rules = rule_inventory(db, features['payload']['rule_candidates'])
        if progress is not None:
            progress.update(expected_families=len(families), completed_families=0, reused_families=0)
        last_observed = 0
        if rules.keys() - families.keys():
            raise ValueError('Rule family does not occur in the feature population')
        for family, unit in sorted(families.items()):
            unit_key = key | {'family': family}
            result = load_unit(unit_key, settings)
            rule_parts = rules.get(family, [])
            potential_support = unit.training_providers >= cfg['min_training_providers']
            if potential_support or rule_parts:
                db.execute(f"""
                    CREATE OR REPLACE VIEW feature_source AS SELECT {FEATURE_COLUMNS}
                    FROM {parquet_sql(unit.partitions)} WHERE family={literal(family)}
                """)
            training = []
            if potential_support:
                query = training_query(family, cfg)
                if result is not None:
                    query = f'SELECT observation_id,billing_npi,service_month,inclusion_probability FROM ({query})'
                training = db.execute(query).to_arrow_table().to_pylist()
            # A capped sample may have fewer providers than the exact inventory.
            supported = training_provider_count(training) >= cfg['min_training_providers']
            if result is None:
                result = _fit_family(db, family, unit, rule_parts, training, supported, cfg, work, settings,
                                     feature_id, lock_hash, packages, grouping)
                _validate_family_result(result, unit, supported)
                commit_unit(unit_key, result, settings)
            else:
                _validate_family_result(result, unit, supported)
                _validate_cached_family(db, result, family, rule_parts, training, cfg, feature_id, lock_hash, grouping)
                if progress is not None:
                    progress['reused_families'] += 1
            if progress is not None:
                progress['completed_families'] += 1
                now = time.monotonic()
                if now - last_observed > 1:
                    _write_atomic(work / 'progress.json', progress)
                    last_observed = now
            inventory_summary.append(dict(family=family, status=result['status'], **result['counts']))
            for name in outputs:
                outputs[name].extend(result['artifacts'][name])

    reasons = ['shadow_model_not_promoted']
    unsupported_families = sum(row['status'] == 'unsupported' for row in inventory_summary)
    if unsupported_families:
        reasons.append('insufficient_training_support')
    if not outputs['model_artifacts']:
        outputs['model_artifacts'].append(store_json(
            dict(models=[], feature_manifest_id=feature_id, model_lock_hash=lock_hash), settings
        ))
    counts = {name: sum(row[name] for row in inventory_summary)
              for name in ('eligible', 'scored', 'selected_scored', 'insufficient_history', 'unsupported')}
    feature_coverage = features['coverage']
    if feature_coverage['scope'] == 'all_qualified_HCPCS_billing_code_month_observations' and (
        feature_coverage['eligible_observations'] != counts['eligible']
        or feature_coverage['not_evaluable_observations'] != counts['insufficient_history']
    ):
        raise ValueError('Scoring coverage does not reconcile to feature manifest')
    accounting = store_json(dict(feature_manifest_id=feature_id, execution_policy_hash=key['execution_policy_hash'],
                                 families=inventory_summary), settings)
    payload = {name: outputs[name] for name in ('model_artifacts', 'score_partitions', 'selection')}
    return make_manifest(
        'scores', protocol, payload,
        dict(eligible_observations=counts['scored'], scored_observations=counts['scored'],
             not_evaluable_observations=counts['unsupported'] + counts['insufficient_history'],
             unselected_observations=counts['scored'] - counts['selected_scored'],
             expected_partitions=len(families), completed_partitions=len(inventory_summary),
             scope='complete_qualified_feature_population_by_family',
             metrics=dict(history_eligible_observations=counts['eligible'],
                          insufficient_history_observations=counts['insufficient_history'],
                          unsupported_observations=counts['unsupported'],
                          unsupported_families=unsupported_families)),
        inputs=[feature_id], reasons=sorted(reasons),
        artifacts=outputs['model_artifacts'] + outputs['models'] + outputs['score_partitions'] + outputs['selection'] + [accounting],
    )


def _write_atomic(path, value):
    temporary = path.with_suffix('.pending')
    temporary.write_bytes(canonical_json(value))
    temporary.replace(path)


def fit_score_population(features, protocol, settings):
    with TemporaryDirectory(prefix='investigation-scores-', dir=settings['build_root']) as folder:
        return _fit_score_population(features, protocol, settings, Path(folder))


def _score_worker(features, protocol, settings, work):
    progress = {}
    try:
        manifest = _fit_score_population(features, protocol, settings, work, progress=progress)
    except duckdb.OutOfMemoryException as error:
        reason = ('execution_sql_spill_exceeded' if 'max_temp_directory_size' in str(error)
                  else 'execution_sql_memory_exceeded')
        manifest = make_manifest('scores', protocol, None, state='blocked', reasons=[reason],
                                 inputs=[features['manifest_id']])
    except duckdb.InterruptException:
        manifest = make_manifest('scores', protocol, None, state='blocked', reasons=['execution_sql_interrupted'],
                                 inputs=[features['manifest_id']])
    _write_atomic(work / 'progress.json', progress)
    return manifest


def fit_score_population_supervised(features, protocol, settings, *, deadline=None, wall_deadline_ns=None,
                                    on_wall_expiry=None):
    """Score within the campaign deadlines and retain the attempt measurements."""
    runtime = Settings.model_validate(settings)
    protocol = validate_manifest(protocol)
    local_deadline = time.monotonic() + runtime.timeout_seconds
    deadline = local_deadline if deadline is None else min(local_deadline, deadline)
    measurements = dict(protocol_id=protocol['manifest_id'], feature_manifest_id=features['manifest_id'],
                        execution_policy_hash=execution_policy_id(settings), state='failed')
    build_root = Path(runtime.build_root)
    with TemporaryDirectory(prefix='investigation-scores-', dir=build_root) as folder:
        work = Path(folder)
        try:
            manifest = run_supervised(_score_worker, (features, protocol, settings, work), deadline=deadline,
                                      work=work, metrics=measurements, wall_deadline_ns=wall_deadline_ns,
                                      on_wall_expiry=on_wall_expiry)
            manifest = validate_manifest(manifest)
        except ExecutionLimit as error:
            manifest = make_manifest('scores', protocol, None, state='blocked', reasons=[str(error)],
                                     inputs=[features['manifest_id']])
        except ValueError as error:
            if str(error) != 'execution_worker_failed':
                raise
            manifest = make_manifest('scores', protocol, None, state='failed', reasons=[str(error)],
                                     inputs=[features['manifest_id']])
        else:
            measurements['manifest_id'] = manifest['manifest_id']
        finally:
            progress_file = work / 'progress.json'
            if progress_file.exists():
                measurements.update(json.loads(progress_file.read_bytes()))
            if 'manifest' in locals():
                measurements.update(state=manifest['state'], reasons=manifest['reasons'])
            attempt = uuid4().hex
            _write_atomic(build_root / f"scores-attempt-{protocol['manifest_id']}-{attempt}.json", measurements)
    return manifest
