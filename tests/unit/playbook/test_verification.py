"""Independent counts for the operator's aggregate verification entry point."""

import hashlib
import json
from pathlib import Path

import duckdb
import pytest
from fraud_buster.contracts.errors import IntegrityFailure


def test_synthetic_replay_cannot_enable_ranking_or_drafts(capsys):
    from fraud_buster.playbook.verify import main

    assert main(['--synthetic']) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['mode'] == 'synthetic'
    assert report['turnover'] == {'eligible': 1, 'before_growth': 0, 'at_growth': 1, 'both': 0}
    assert report['growth']['windows'] == 2 and report['growth']['episodes'] == 1
    assert report['peers'] == {'complete': 1, 'above_four': 0, 'incomplete': 1}
    assert report['rank_replay']['missing_scores'] > 0
    assert report['review_status'] == 'shadow'
    assert report['draft_status'] == 'unavailable'
    assert not report['draft_enabled']
    assert '1234567893' not in json.dumps(report)


def test_operator_replay_rejects_wrong_inputs(tmp_path):
    from fraud_buster.playbook.verify import replay, checked_files

    with pytest.raises((ValueError, IntegrityFailure, FileNotFoundError)):
        replay(tmp_path)
    obj = b'verification fixture'
    h = hashlib.sha256(obj).hexdigest()
    p = tmp_path / 'artifact_root' / 'objects' / 'sha256' / h[:2] / h
    p.parent.mkdir(parents=True)
    p.write_bytes(obj)
    part = dict(sha256=h, bytes=len(obj), state='complete')
    assert checked_files(tmp_path, [part], 1) == [str(p)]
    for invalid in ([part, part], [part | dict(bytes=0)], [part | dict(state='blocked')], []):
        with pytest.raises(IntegrityFailure):
            checked_files(tmp_path, invalid, 1)
    p.write_bytes(b'X' * len(obj))
    with pytest.raises(IntegrityFailure):
        checked_files(tmp_path, [part], 1)


def test_reconciliation_and_missing_month_fail_closed(tmp_path):
    from fraud_buster.playbook.verify import verify_expected, measure, synthetic_inputs

    with pytest.raises(IntegrityFailure):
        verify_expected({'growth': {'windows': 73466}})
    inputs = synthetic_inputs(tmp_path)
    with duckdb.connect() as db:
        f = inputs['features'][0]
        other = str(tmp_path / 'missing.parquet')
        db.read_parquet(f).filter("service_month <> '2021-09'").write_parquet(other)
        with pytest.raises(IntegrityFailure):
            measure(db, **(inputs | dict(features=[other])))
    with duckdb.connect() as db:
        edge = inputs['edges'][0]
        other = str(tmp_path / 'damaged.parquet')
        db.read_parquet(edge).filter("service_month <> '2021-10'").write_parquet(other)
        with pytest.raises(IntegrityFailure):
            measure(db, **(inputs | dict(edges=[other])))


def test_release_checks_bind_protocol_rules_and_all_three_partition_sets(tmp_path, monkeypatch):
    from fraud_buster.playbook import verify

    # Model the operator's storage layout with one small synthetic object per set.
    inputs = verify.synthetic_inputs(tmp_path)
    parts = {}
    for key, role in (
        ('features', 'feature_partitions'),
        ('edges', 'edge_partitions'),
        ('candidates', 'rule_candidates'),
    ):
        data = Path(inputs[key][0]).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        path = tmp_path / 'artifact_root' / 'objects' / 'sha256' / sha[:2] / sha
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        parts[role] = [dict(sha256=sha, bytes=len(data), state='complete')]
    cfg = dict(**verify.TRAINING, transform_commit='a' * 40, sources=[dict(key='hcpcs', sha256='b' * 64)])
    protocol = dict(
        stage='protocol',
        manifest_id=verify.PROTOCOL,
        state='complete',
        config_hash='c' * 64,
        payload={'config': cfg},
    )
    manifest = dict(
        stage='features', manifest_id=verify.FEATURE_ID, state='complete', config_hash='c' * 64, payload=parts
    )
    build = tmp_path / 'build_root'
    build.mkdir()
    dest = build / f'protocol-{verify.PROTOCOL}.json'
    dest.write_text(json.dumps(protocol))
    (build / f'features-{verify.PROTOCOL}.json').write_text(json.dumps(manifest))
    # The campaign suite covers canonical manifest hashes. Exercise the
    # remaining cross-manifest and physical object checks independently here.
    monkeypatch.setattr(verify, 'validate_manifest', lambda m: m)
    monkeypatch.setattr(verify, 'PARTITIONS', 1)
    monkeypatch.setattr(verify, 'EXPECTED', dict(preliminary_windows=0))
    monkeypatch.setattr(verify, 'holdout', lambda *_: dict(status='unavailable'))
    report = verify.replay(tmp_path)
    assert report['source_sha256'] == 'b' * 64 and report['rule']['id'] == 'R001'
    assert report['rule']['minimum_lines'] == 100 and report['rule']['ratio_multiplier'] == '4'
    assert set(report['partition_hashes']) == set(parts)
    assert report['verified_partitions'] == 3 and report['growth']['windows'] == 2
    for altered in (
        dict(config_hash='d' * 64),
        dict(manifest_id='e' * 64),
        dict(payload={'config': cfg | {'seed': 5}}),
    ):
        dest.write_text(json.dumps(protocol | altered))
        with pytest.raises(IntegrityFailure):
            verify.replay(tmp_path)
