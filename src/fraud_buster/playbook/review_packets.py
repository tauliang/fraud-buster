"""Neutral provider observations for #93, deliberately independent of graph evidence."""

from fractions import Fraction
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from psycopg.rows import dict_row

from fraud_buster.api.auth import principal
from fraud_buster.cases.provider_cases import register_provider_dossier, create_provider_case
from fraud_buster.cases.service import review_role, get_case
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.curation.common import npi
from fraud_buster.detection.growth import exact_value, month_index, month_name
from fraud_buster.evidence.provider import _original_rows
from fraud_buster.investigations.io import store
from fraud_buster.playbook.review import replay_growth, validate_plan
from fraud_buster.storage.artifacts import verify_artifact
from fraud_buster.storage.mounts import artifact_path


def binding(study, observation_id):
    return canonical_id('neutral_observation_v2', dict(sample=study['sample_id'], observation=observation_id))


def intake_order(study):
    """Blind entry order as well as each displayed packet. Queue overlaps once."""
    validate_plan(study)
    return sorted(study['observations'], key=lambda obs: binding(study, obs))


def _months(end_month):
    end = month_index(end_month)
    return [month_name(i) for i in range(end - 8, end + 1)]


def _counts(rows):
    counts = {}
    for row in rows:
        month = row['service_month']
        counts[month] = counts.get(month, 0) + row['released_lines']
    return counts


def _payload(source, scope, subject, end, token, rows, row_map):
    if (
        source['dataset_id'] != 'medicaid-provider-spending'
        or not re.fullmatch('[0-9a-f]{64}', token)
        or not scope['cohort']
        or scope
        != dict(
            dataset='hcpcs',
            program='Medicaid',
            provider_role='billing',
            cohort=scope['cohort'],
            revision_ids=[source['revision_id']],
        )
        or subject != dict(npi=subject['npi'], code=subject['code'], role='billing', program='Medicaid')
        or npi(subject['npi']) != (subject['npi'], 'structurally_valid')
        or not re.fullmatch('[A-Z0-9]{5}', subject['code'])
    ):
        raise IntegrityFailure('Review subject or evidence scope differs')
    months = _months(end)
    counts = _counts(rows)
    if set(counts) != set(months):
        raise IntegrityFailure('Complete nine-month evidence required')
    values = [counts[m] for m in months]
    calculation = dict(
        outcome='unclassified',
        baseline_months=months[:6],
        scoring_months=months[6:],
        baseline_counts=values[:6],
        scoring_counts=values[6:],
        baseline_median=exact_value(Fraction(sum(sorted(values[:6])[2:4]), 2), 6),
    )
    return dict(
        contract_version=2,
        origin='review_observation',
        subject=subject,
        review_status='unreviewed',
        scope=scope,
        required_scopes=[scope],
        window=dict(start_month=months[0], end_month=end),
        source=source,
        rows=len(rows),
        row_map=row_map,
        coverage=dict(binding=token, unit='released_lines'),
        calculation=calculation,
        rule={},
        hypothesis='Assess the nine months of released counts and record any further evidence needed.',
        limitations=['National aggregates do not establish payment, service units or wrongdoing.'],
        model_context=dict(status='withheld', reason='Independent review'),
        peer_context=dict(status='withheld', reason='Independent review'),
    )


def _build(study, obs, root):
    row = study['observations'][obs]
    subject = dict(npi=row['billing_npi'], code=row['hcpcs'], role='billing', program='Medicaid')
    end = row['service_month']
    window = dict(start_month=_months(end)[0], end_month=end)
    rows = _original_rows(study['source'], subject, window)
    evaluation = replay_growth(_counts(rows), end, study['rule'])
    if (
        evaluation['outcome'] == 'not_evaluable'
        or (evaluation['outcome'] == 'completed_with_signals') != row['flagged']
        or min(evaluation['scoring_counts']) != row['minimum_scoring_lines']
        or sum(sorted(evaluation['baseline_counts'])[2:4]) != row['baseline_twice']
    ):
        raise IntegrityFailure('Original source and selected window differ')
    with TemporaryDirectory(dir=root) as folder:
        cells = Path(folder) / 'rows.parquet'
        pq.write_table(pa.Table.from_pylist(rows), cells, compression='zstd')
        body = _payload(
            study['source'], study['scope'], subject, end, binding(study, obs), rows, store(cells, root)
        )
        manifest = Path(folder) / 'manifest.json'
        manifest.write_bytes(canonical_json(body))
        return body | dict(
            bundle_id=canonical_id('provider_bundle', body),
            dossier_id=canonical_id('provider_dossier', body),
            manifest_artifact=store(manifest, root),
        )


def verify_review_packet(bundle, *, full=True):
    """Replay the public payload exactly. Extra fields would violate blinding."""
    try:
        manifest, cells = bundle['manifest_artifact'], bundle['row_map']
        if (
            manifest['bytes'] > 1024**2
            or cells['bytes'] > 100 * 1024**2
            or not verify_artifact(cells)
            or not verify_artifact(manifest)
        ):
            return False
        body = {k: v for k, v in bundle.items() if k not in ('bundle_id', 'dossier_id', 'manifest_artifact')}
        if (
            canonical_id('provider_bundle', body) != bundle['bundle_id']
            or canonical_id('provider_dossier', body) != bundle['dossier_id']
            or canonical_json(body) != artifact_path(manifest).read_bytes()
            or not 1 <= pq.read_metadata(artifact_path(cells)).num_rows <= 1_000_000
        ):
            return False
        rows = pq.read_table(artifact_path(cells)).to_pylist()
        expected = _payload(
            body['source'],
            body['scope'],
            body['subject'],
            body['window']['end_month'],
            body['coverage']['binding'],
            rows,
            cells,
        )
        return canonical_json(expected) == canonical_json(body) and (
            not full or rows == _original_rows(body['source'], body['subject'], body['window'])
        )
    except (IntegrityFailure, KeyError, TypeError, ValueError, OSError, duckdb.Error, pa.ArrowException):
        return False


def admit_observation(connection, actor, study, observation_id, settings):
    """Operator-only. An overlap is reviewed once, regardless of selection order."""
    person = principal(actor)
    review_role(person)
    validate_plan(study)
    person.require_scope(study['scope'])
    if study['source']['root'] not in {str(Path(p)) for p in settings.get('provider_source_roots', [])}:
        raise Forbidden('Source root is outside operator configuration')
    if observation_id not in study['observations']:
        raise ValueError('Observation is outside the frozen workload')
    token = binding(study, observation_id)
    key = 'review-v2:' + token
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', (int(token[:15], 16),))
        cursor.execute(
            """SELECT c.case_id FROM review_case c JOIN case_provider_pin p USING(case_id)
             WHERE c.idempotency_key=%s AND p.pinned->'bundle'->'coverage'->>'binding'=%s""",
            (key, token),
        )
        prior = cursor.fetchone()
        if prior:
            return get_case(connection, str(prior['case_id']), actor)
        bundle = _build(study, observation_id, Path(settings['artifact_root']))
        register_provider_dossier(connection, actor, bundle, settings)
        return create_provider_case(
            connection, actor, key, dict(dossier_id=bundle['dossier_id'], title='Independent provider review')
        )
