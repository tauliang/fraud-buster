"""Bounded, immutable fixture experiments. No signal publication or case writes."""
from datetime import date
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import pickle
import re
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.quality.contracts import Scope
from fiscal_sentry.storage.artifacts import ArtifactManifest, commit_artifact, verify_artifact
from fiscal_sentry.storage.mounts import artifact_path


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


Version = Annotated[StrictInt, Field(ge=1, le=1)]
Hash = Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]
Name = Annotated[str, Field(min_length=1, max_length=128)]


class Feature(Strict):
    name: Name
    kind: Literal['count', 'later_action', 'review_outcome']
    dtype: Literal['float64']


class Row(Strict):
    id: Name
    month: str
    subgroup: Name
    values: dict[str, float | None]
    row_set: ArtifactManifest


class Population(Strict):
    contract_version: Version
    activation: Literal['fixture', 'live']
    qualified: bool
    scope: Scope
    feature_schema: Annotated[list[Feature], Field(min_length=1, max_length=32)]
    rows: Annotated[list[Row], Field(min_length=1, max_length=10000)]

    @model_validator(mode='after')
    def validate_population(self):
        names = [f.name for f in self.feature_schema]
        if len(set(names)) != len(names) or len({r.id for r in self.rows}) != len(self.rows):
            raise ValueError('Duplicate feature or observation identity')
        for row in self.rows:
            month = date.fromisoformat(row.month)
            if month.day != 1 or month.isoformat() != row.month:
                raise ValueError('Observations require exact first-of-month dates')
            if set(row.values) != set(names):
                raise ValueError('Feature schema mismatch')
            import math
            if any(v is not None and (not math.isfinite(v) or abs(v) > 1e12) for v in row.values.values()):
                raise ValueError('Nonfinite or unbounded feature value')
        return self


class Input(Strict):
    snapshot_id: Hash
    artifact: ArtifactManifest


class ExperimentConfig(Strict):
    contract_version: Version
    activation: Literal['fixture', 'live']
    engine: Literal['isolation_forest', 'pyod_hbos']
    seed: Annotated[StrictInt, Field(ge=0, le=2**32-1)]
    n_estimators: Annotated[StrictInt, Field(ge=1, le=256)]
    feature_order: Annotated[list[Name], Field(min_length=1, max_length=32)]
    transform_commit: Name
    policy_hash: Hash
    artifact_root: str
    max_rows: Annotated[StrictInt, Field(ge=1, le=10000)]


def read_json(manifest: dict[str, object], limit: int = 16*1024*1024):
    """Verify frozen bytes and bound decoding; this boundary never unpickles data."""
    parsed = ArtifactManifest.model_validate(manifest)
    if parsed.bytes > limit:
        raise ValueError('Artifact exceeds experiment byte limit')
    if not verify_artifact(manifest):
        raise ValueError('Input artifact is unavailable or corrupt')
    data = artifact_path(parsed.model_dump()).read_bytes()
    if len(data) != parsed.bytes or hashlib.sha256(data).hexdigest() != parsed.sha256:
        raise ValueError('Artifact changed during read')
    return json.loads(data)


def persist(root: Path, data: bytes):
    if len(data) > 16*1024*1024:
        raise ValueError('Output exceeds experiment byte limit')
    with TemporaryDirectory(prefix='.model-build-', dir=root) as scratch:
        staged = Path(scratch) / 'payload'
        staged.write_bytes(data)
        return commit_artifact(staged, root, hashlib.sha256(data).hexdigest())


def _model_lock():
    lock = Path(__file__).with_name('models.lock')
    if not lock.exists():
        lock = Path(__file__).resolve().parents[3] / 'requirements/models.lock'
    data = lock.read_bytes()
    packages = dict(re.findall(r'^([\w-]+)==([^\s]+)', data.decode(), re.M))
    for package, expected in packages.items():
        if version(package) != expected:
            raise ValueError('Model runtime does not match optional dependency lock')
    return hashlib.sha256(data).hexdigest(), packages


def fit_and_score(training: dict[str, object], holdout: dict[str, object],
                  config: dict[str, object]) -> dict[str, object]:
    cfg = ExperimentConfig.model_validate(config)
    ti, hi = Input.model_validate(training), Input.model_validate(holdout)
    if ti.snapshot_id != ti.artifact.sha256 or hi.snapshot_id != hi.artifact.sha256:
        raise ValueError('Snapshot must identify the pinned feature bytes')
    train = Population.model_validate(read_json(ti.artifact.model_dump()))
    test = Population.model_validate(read_json(hi.artifact.model_dump()))
    if train.scope != test.scope or train.feature_schema != test.feature_schema:
        raise ValueError('Scope or feature-order drift')
    if train.activation != cfg.activation or test.activation != cfg.activation:
        raise ValueError('Activation context mismatch')
    if max(r.month for r in train.rows) >= min(r.month for r in test.rows):
        raise ValueError('Training must strictly precede the holdout')
    if {r.id for r in train.rows} & {r.id for r in test.rows}:
        raise ValueError('Training and holdout observation IDs overlap')
    if len(train.rows) + len(test.rows) > cfg.max_rows:
        raise ValueError('Experiment row budget exceeded')
    schema = {f.name: f for f in train.feature_schema}
    if (len(set(cfg.feature_order)) != len(cfg.feature_order)
            or any(n not in schema or schema[n].kind != 'count' for n in cfg.feature_order)):
        raise ValueError('Only explicitly qualified count features may enter the model')
    # Live source qualification and review authority are deliberately not inferred here.
    if cfg.activation == 'live' or not train.qualified or not test.qualified:
        return {'contract_version': 1, 'status': 'blocked', 'reason': 'live_model_qualification_unavailable',
                'scores': None, 'model_artifact': None, 'publication_allowed': False,
                'fraud_probability': None}
    root = Path(cfg.artifact_root)
    if not root.is_absolute() or root.is_symlink() or not root.is_dir():
        raise ValueError('Output root must be an existing absolute nonsymlink directory')
    for row in train.rows + test.rows:
        if not verify_artifact(row.row_set.model_dump()):
            raise ValueError('Contributing row-set is unavailable or corrupt')
    lock_hash, packages = _model_lock()
    # Optional imports cannot affect the ingestion runtime when unused.
    import numpy as np
    from sklearn.impute import SimpleImputer
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits
    x = np.array([[r.values[n] if r.values[n] is not None else np.nan
                   for n in cfg.feature_order] for r in train.rows])
    y = np.array([[r.values[n] if r.values[n] is not None else np.nan
                   for n in cfg.feature_order] for r in test.rows])
    if len(x) < 4 or np.isnan(x).all(axis=0).any():
        raise ValueError('Insufficient training observations for fitted transforms')
    with threadpool_limits(limits=1):
        imputer = SimpleImputer(strategy='median')
        scaler = StandardScaler()
        fitted = scaler.fit_transform(imputer.fit_transform(x))
        transformed = scaler.transform(imputer.transform(y))
        if cfg.engine == 'isolation_forest':
            from sklearn.ensemble import IsolationForest
            model = IsolationForest(n_estimators=cfg.n_estimators, random_state=cfg.seed,
                                    contamination='auto', n_jobs=1).fit(fitted)
            scores = -model.score_samples(transformed)
        else:
            from pyod.models.hbos import HBOS
            model = HBOS(n_bins=5).fit(fitted)
            scores = model.decision_function(transformed)
    if not np.isfinite(scores).all():
        raise ValueError('Model returned nonfinite scores')
    transform = {'feature_order': cfg.feature_order, 'feature_types': ['float64']*len(cfg.feature_order),
                 'imputation': imputer.statistics_.tolist(), 'mean': scaler.mean_.tolist(),
                 'scale': scaler.scale_.tolist()}
    semantic_config = cfg.model_dump(exclude={'artifact_root'})
    config_hash = canonical_id('model_config', semantic_config)
    model_artifact = persist(root, pickle.dumps((imputer, scaler, model), protocol=5))
    identity = {'training_snapshot': ti.snapshot_id, 'holdout_snapshot': hi.snapshot_id,
                'config_hash': config_hash, 'model_lock_hash': lock_hash,
                'model_hash': model_artifact['sha256']}
    result = {'contract_version': 1, 'status': 'experimental', **identity,
              'experiment_id': canonical_id('model_experiment', identity),
              'activation': cfg.activation, 'engine': cfg.engine,
              'training_input': ti.model_dump(), 'holdout_input': hi.model_dump(),
              'scope': train.scope.model_dump(), 'config': semantic_config,
              'model_versions': packages, 'model_artifact': model_artifact,
              'hyperparameters': model.get_params(deep=False),
              'transform_fit_snapshot': ti.snapshot_id, 'transform': transform,
              'split': {'training_end': max(r.month for r in train.rows),
                        'holdout_start': min(r.month for r in test.rows)},
              'score_field': 'anomaly_score', 'publication_allowed': False, 'fraud_probability': None,
              'scores': [
                  {'id': row.id, 'month': row.month, 'subgroup': row.subgroup,
                   'anomaly_score': float(score), 'row_set': row.row_set.model_dump(),
                   'explanation': sorted([
                       {'feature': name, 'standardized_deviation': float(transformed[i, j]),
                        'imputed': row.values[name] is None}
                       for j, name in enumerate(cfg.feature_order)],
                       key=lambda e: (-abs(e['standardized_deviation']), e['feature']))}
                  for i, (row, score) in enumerate(zip(test.rows, scores, strict=True))]}
    result['report_artifact'] = persist(root, canonical_json(result))
    return result
