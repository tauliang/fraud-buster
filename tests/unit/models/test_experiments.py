"""Breaks caught: leaked fit, stale versions, scope mixing and unverified inputs."""
from copy import deepcopy
import hashlib
from pathlib import Path

import pytest
from fiscal_sentry.contracts.identity import canonical_json
from fiscal_sentry.storage.artifacts import commit_artifact, verify_artifact
from fiscal_sentry.models.experiments import fit_and_score


def store(root, payload):
    data = canonical_json(payload)
    staged = root / 'staged.json'
    staged.write_bytes(data)
    result = commit_artifact(staged, root, hashlib.sha256(data).hexdigest())
    staged.unlink()
    return result


def fixture(tmp_path):
    root = tmp_path / 'artifacts'
    root.mkdir()
    lineage = store(root, {'fictional': True, 'locators': ['fixture:row:0']})
    scope = {'dataset': 'hcpcs', 'program': 'Medicaid', 'provider_role': 'billing',
             'cohort': 'fictional-counts', 'revision_ids': ['b'*64]}
    def snapshot(start, count, extreme=False):
        rows = [{'id': f'fictional-{start}-{i}', 'month': f'2024-{start:02d}-01',
                 'subgroup': 'fictional-A' if i % 2 else 'fictional-B',
                 'values': {'lines': 10000.0 if extreme else float(10+i),
                            'history': None if i == 0 else float(20+i),
                            'later_action': float(i)}, 'row_set': lineage}
                for i in range(count)]
        payload = {'contract_version': 1, 'activation': 'fixture', 'qualified': True,
                   'scope': scope, 'feature_schema': [
                       {'name': 'lines', 'kind': 'count', 'dtype': 'float64'},
                       {'name': 'history', 'kind': 'count', 'dtype': 'float64'},
                       {'name': 'later_action', 'kind': 'later_action', 'dtype': 'float64'}],
                   'rows': rows}
        artifact = store(root, payload)
        return {'snapshot_id': artifact['sha256'], 'artifact': artifact}, payload
    train, training_payload = snapshot(1, 12)
    hold, holdout_payload = snapshot(2, 4, True)
    config = {'contract_version': 1, 'activation': 'fixture', 'engine': 'isolation_forest',
              'seed': 7, 'n_estimators': 16, 'feature_order': ['lines', 'history'],
              'transform_commit': 'fixture-transform-v1', 'policy_hash': 'a'*64,
              'artifact_root': str(root), 'max_rows': 1000}
    return train, hold, config, training_payload, holdout_payload


def repin(item, payload, config):
    result = store(Path(config['artifact_root']), payload)
    item.update(snapshot_id=result['sha256'], artifact=result)


def test_holdout_does_not_fit_transforms(tmp_path):
    train, hold, config, _, payload = fixture(tmp_path)
    result = fit_and_score(train, hold, config)
    assert result['transform_fit_snapshot'] == train['snapshot_id']
    assert result['score_field'] == 'anomaly_score'
    assert result['transform']['imputation'] == [15.5, 26.0]
    assert result['transform']['mean'] == [15.5, 26.0]
    payload['rows'][0]['values']['lines'] = 1e6
    repin(hold, payload, config)
    changed = fit_and_score(train, hold, config)
    assert changed['model_artifact']['sha256'] == result['model_artifact']['sha256']
    assert changed['experiment_id'] != result['experiment_id']
    assert len(result['scores']) == 4
    verify_artifact(result['model_artifact'])


@pytest.mark.parametrize('mutation', ['empty', 'overlap', 'order', 'leak', 'scope', 'nan', 'all_missing', 'rows', 'unknown'])
def test_invalid_or_missing_input(tmp_path, mutation):
    train, hold, config, t, h = fixture(tmp_path)
    if mutation == 'empty': t['rows'] = []
    if mutation == 'overlap': h['rows'][0]['month'] = '2024-01-01'
    if mutation == 'order': h['feature_schema'].reverse()
    if mutation == 'leak': config['feature_order'].append('later_action')
    if mutation == 'scope': h['scope']['provider_role'] = 'prescribing'
    if mutation == 'nan': t['rows'][0]['values']['lines'] = 'NaN'
    if mutation == 'all_missing':
        for row in t['rows']: row['values']['lines'] = None
    if mutation == 'rows': config['max_rows'] = 2
    if mutation == 'unknown': config['mystery'] = True
    repin(train, t, config)
    repin(hold, h, config)
    with pytest.raises(ValueError): fit_and_score(train, hold, config)


def test_scope_and_provenance(tmp_path):
    train, hold, config, t, _ = fixture(tmp_path)
    result = fit_and_score(train, hold, config)
    assert result['scope'] == t['scope']
    assert result['training_snapshot'] == train['snapshot_id']
    assert result['holdout_snapshot'] == hold['snapshot_id']
    assert result['scores'][0]['row_set'] == t['rows'][0]['row_set']
    assert result['scores'][0]['explanation'][0]['feature'] in ['lines', 'history']
    assert result['fraud_probability'] is None
    assert result['publication_allowed'] is False
    assert len(result['model_lock_hash']) == 64


def test_same_seed_and_feature_config_identity(tmp_path):
    train, hold, config, _, _ = fixture(tmp_path)
    result = fit_and_score(train, hold, config)
    assert fit_and_score(train, hold, config) == result
    config['seed'] = 8
    changed = fit_and_score(train, hold, config)
    assert changed['config_hash'] != result['config_hash']
    assert changed['experiment_id'] != result['experiment_id']


def test_later_action_excluded(tmp_path):
    train, hold, config, t, _ = fixture(tmp_path)
    first = fit_and_score(train, hold, config)
    for row in t['rows']: row['values']['later_action'] = 99999.0
    repin(train, t, config)
    second = fit_and_score(train, hold, config)
    assert [x['anomaly_score'] for x in first['scores']] == [x['anomaly_score'] for x in second['scores']]
    assert second['experiment_id'] != first['experiment_id']


def test_live_unqualified_blocked(tmp_path):
    train, hold, config, t, h = fixture(tmp_path)
    config['activation'] = t['activation'] = h['activation'] = 'live'
    repin(train, t, config); repin(hold, h, config)
    result = fit_and_score(train, hold, config)
    assert result['status'] == 'blocked'
    assert result['scores'] is None
    assert result['model_artifact'] is None


def test_pyod_training_fitted_comparison(tmp_path):
    train, hold, config, _, h = fixture(tmp_path)
    config['engine'] = 'pyod_hbos'
    first = fit_and_score(train, hold, config)
    h['rows'] = h['rows'][:1]
    repin(hold, h, config)
    second = fit_and_score(train, hold, config)
    assert second['scores'][0]['anomaly_score'] == first['scores'][0]['anomaly_score']
    assert first['model_artifact']['sha256'] == second['model_artifact']['sha256']
    assert first['engine'] == 'pyod_hbos'


def test_tampered_artifact_fails(tmp_path):
    train, hold, config, _, _ = fixture(tmp_path)
    from urllib.parse import urlparse
    file = Path(urlparse(train['artifact']['uri']).path)
    file.chmod(0o644); file.write_text('{}')
    with pytest.raises(Exception): fit_and_score(train, hold, config)


def test_missing_row_set_blocks_experiment(tmp_path):
    train, hold, config, t, _ = fixture(tmp_path)
    from fiscal_sentry.storage.mounts import artifact_path
    artifact_path(t['rows'][0]['row_set']).unlink()
    with pytest.raises(ValueError, match='row-set'):
        fit_and_score(train, hold, config)


def test_report_retains_original_input_manifests(tmp_path):
    train, hold, config, _, _ = fixture(tmp_path)
    result = fit_and_score(train, hold, config)
    assert result['training_input'] == train
    assert result['holdout_input'] == hold


def test_resolved_hyperparameters_recorded(tmp_path):
    train, hold, config, _, _ = fixture(tmp_path)
    result = fit_and_score(train, hold, config)
    assert result['hyperparameters']['n_estimators'] == 16
    assert result['hyperparameters']['random_state'] == 7
    assert result['hyperparameters']['n_jobs'] == 1
    config['engine'] = 'pyod_hbos'
    result = fit_and_score(train, hold, config)
    assert result['hyperparameters']['n_bins'] == 5
    assert result['hyperparameters']['alpha'] == 0.1
