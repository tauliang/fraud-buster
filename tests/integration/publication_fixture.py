"""Real PostgreSQL publication, rollback, immutable evidence and pinned DuckDB readers."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

import duckdb
import psycopg
from psycopg import sql
import pytest

from fraud_buster.catalog.publication import prepare_snapshot, publish_snapshot
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_json
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.detection.batch import evaluate_rule_snapshot
from fraud_buster.evidence.bundles import package_evidence
from fraud_buster.features.monthly import artifact_path
from fraud_buster.storage.artifacts import commit_artifact


def build_publication(case,root,minimum_lines=100,preview_limit=1000):
    context=deepcopy(case['context'])
    context['preview_limit']=preview_limit
    context['batch_context']['rule']=resolve_rule('R001',{'implementation_commit':'c'*40,'minimum_lines':minimum_lines})
    evaluation=evaluate_rule_snapshot(context['feature_manifest'],context['batch_context'])
    bundles=[package_evidence(c,context) for c in evaluation['candidates']]
    by_signal={b['signal_id']:b['bundle_id'] for b in bundles}
    staged=root/'analysis.duckdb'
    with duckdb.connect(str(staged)) as writer:
        writer.execute('CREATE TABLE signal_index(signal_id VARCHAR, bundle_id VARCHAR, payload_json VARCHAR)')
        writer.execute('CREATE TABLE evaluation_index(evaluation_id VARCHAR, payload_json VARCHAR)')
        for candidate in evaluation['candidates']:
            writer.execute('INSERT INTO signal_index VALUES (?,?,?)',
                [candidate['signal_id'],by_signal[candidate['signal_id']],canonical_json(candidate).decode()])
        writer.execute('INSERT INTO evaluation_index VALUES (?,?)',[evaluation['evaluation_id'],canonical_json(evaluation).decode()])
    artifact=commit_artifact(staged,Path(context['artifact_root']),hashlib.sha256(staged.read_bytes()).hexdigest())
    return prepare_snapshot(artifact,context,bundles,str(uuid4()))
