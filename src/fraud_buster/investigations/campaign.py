"""Restartable external-data campaigns with one frozen execution allocation."""
import fcntl
from functools import partial
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from threadpoolctl import threadpool_limits

from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.investigations.assessment import assess_clusters, authenticated_reviews
from fraud_buster.investigations.communities import discover_communities
from fraud_buster.investigations.contracts import Settings, make_manifest, validate_manifest
from fraud_buster.investigations.curation import _verified, qualify_population
from fraud_buster.investigations.discovery import discovery_summary
from fraud_buster.investigations.evaluation import evaluate_campaign
from fraud_buster.investigations.evidence import package_clusters
from fraud_buster.investigations.execution import ExecutionLimit, run_supervised, verify_execution
from fraud_buster.investigations.execution_budget import ExecutionBudget, elapsed_measurements
from fraud_buster.investigations.features import build_investigation_features
from fraud_buster.investigations.io import load_json, require_inputs, store_json
from fraud_buster.investigations.model_runner import fit_score_population_supervised as fit_score_population
from fraud_buster.investigations.protocol import freeze_protocol
from fraud_buster.investigations.references import qualify_references
from fraud_buster.investigations.similarity import cluster_similarity


PARENTS = dict(
    qualified=[], references=[], features=['qualified', 'references'], scores=['features'],
    similarity=['scores', 'features'], communities=['features', 'scores', 'references'],
    assessments=['communities', 'similarity', 'features', 'references'],
    evaluation=['features', 'scores', 'assessments', 'references'],
    packages=['assessments', 'evaluation', 'qualified', 'references', 'features', 'scores', 'similarity', 'communities'],
)
_REVIEW_STAGES = {'assessments', 'evaluation', 'packages'}


def require_predecessors(value, by, protocol):
    name = value['stage']
    expected = {by[key]['manifest_id'] for key in PARENTS[name]}
    if name in ('qualified', 'references'):
        expected = {protocol['manifest_id']}
    if not expected <= set(value['input_ids']):
        raise ValueError('Checkpoint predecessor identity differs')


def checkpoint(path, value, admit=None):
    temporary = path.with_suffix('.tmp')
    try:
        temporary.write_bytes(canonical_json(value))
        if admit is not None:
            admit()
        temporary.replace(path)
        if admit is not None:
            try:
                admit()
            except ExecutionLimit:
                path.unlink()
                raise
    finally:
        temporary.unlink(missing_ok=True)


def finish_campaign(stages, protocol, settings, elapsed, timing=None):
    by = {manifest['stage']: manifest for manifest in stages}
    clusters = [load_json(artifact) for artifact in by['assessments']['payload']['clusters']]
    graphs = [load_json(artifact) for artifact in by['communities']['payload']['graphs']]
    cases = [row for artifact in by['references']['payload']['case_benchmark'] for row in load_json(artifact)]
    discovery = discovery_summary(clusters, {graph['graph_id']: graph for graph in graphs}, cases, protocol['as_of'])
    promotion = [load_json(artifact) for artifact in by['evaluation']['payload']['promotion']]
    evidence = [store_json(manifest, settings) for manifest in stages]
    measurements = elapsed_measurements(*timing) if timing else {'campaign_elapsed_seconds': elapsed}
    findings = discovery | dict(
        assessed_communities=len(clusters), population=by['qualified']['coverage'],
        score_coverage=by['scores']['coverage'], feature_coverage=by['features']['coverage'], model_promotion=promotion,
        data_requests=['Independent authenticated member reviews', 'Verified exact-NPI public-case benchmark with conduct intervals',
                       'Qualified clinical service-family mapping', 'Historical exclusion, reinstatement and waiver coverage'],
        interpretation='potential_concerns_only_no_automatic_referral',
        elapsed_seconds=measurements['campaign_elapsed_seconds'],
    )
    if timing:
        findings['allocation_wall_elapsed_seconds'] = measurements['allocation_wall_elapsed_seconds']
    report = store_json(findings, settings)
    coverage = _with_measurements(by['qualified']['coverage'], measurements)
    return make_manifest('campaign', protocol, dict(stage_manifests=evidence, findings=[report]), coverage,
                         inputs=[manifest['manifest_id'] for manifest in stages], artifacts=evidence + [report],
                         reasons=[] if discovery['identification_goal_achieved'] else ['identification_goal_unmet'])


def _with_measurements(coverage, measurements):
    return coverage | {'metrics': coverage.get('metrics', {}) | measurements}


def _worker(function, args):
    with threadpool_limits(limits=1):
        return function(*args)


def _supervise(function, args, root, deadline, settings=None, *, wall_deadline_ns=None, on_wall_expiry=None):
    with TemporaryDirectory(prefix='investigation-campaign-stage-', dir=root) as folder:
        work = Path(folder)
        if settings is not None:
            args = (*args, settings | {'build_root': str(work)})
        metrics = {}
        error_code = None
        try:
            return run_supervised(_worker, (function, args), deadline=deadline, work=work, metrics=metrics,
                                  wall_deadline_ns=wall_deadline_ns, on_wall_expiry=on_wall_expiry)
        except (ValueError, OSError) as error:
            error_code = str(error) if isinstance(error, ExecutionLimit) else type(error).__name__
            raise
        finally:
            report = dict(function=getattr(function, '__name__', type(function).__name__),
                          metrics=metrics, error_code=error_code)
            try:
                checkpoint(Path(root) / f'worker-attempt-{uuid4().hex}.json', report)
            except OSError:
                pass


def _read_campaign(path, protocol):
    campaign = validate_manifest(json.loads(path.read_bytes()))
    if campaign['stage'] != 'campaign' or campaign['state'] != 'complete' or campaign['config_hash'] != protocol['config_hash']:
        raise ValueError('Incompatible campaign checkpoint')
    retained = [load_json(artifact) for artifact in campaign['payload']['stage_manifests']]
    if ([manifest['stage'] for manifest in retained] != list(PARENTS)
            or set(campaign['input_ids']) != {manifest['manifest_id'] for manifest in retained}):
        raise ValueError('Campaign checkpoint lineage differs')
    by = {}
    for manifest in retained:
        manifest = validate_manifest(manifest)
        if manifest['config_hash'] != protocol['config_hash'] or manifest['state'] != 'complete':
            raise ValueError('Incompatible campaign stage')
        require_predecessors(manifest, by, protocol)
        by[manifest['stage']] = manifest
    return campaign, by


def _verified_cached_campaign(path, protocol, settings):
    result, by = _read_campaign(path, protocol)
    _verified(protocol['payload']['config'], settings)
    require_inputs(protocol, result, *by.values())
    return result


def _review_envelope(value):
    return isinstance(value, dict) and set(value) == {'token'} and isinstance(value['token'], str)


def _reviewed_base(path, protocol, reviews):
    """Authorize only signed records for the base's frozen scopes and workload."""
    communities = reviews.get('communities') or {}
    evaluation = reviews.get('evaluation')
    if not isinstance(communities, dict):
        return {}
    as_of = protocol['as_of']
    records = {}
    for scope, envelope in communities.items():
        if not _review_envelope(envelope):
            return {}
        records[scope] = authenticated_reviews(envelope, scope, as_of)
        if not records[scope]:
            return {}
    if evaluation and (not _review_envelope(evaluation) or not authenticated_reviews(evaluation, 'campaign', as_of)):
        return {}
    if not records and not evaluation:
        return {}
    _, by = _read_campaign(path, protocol)
    for artifact in by['assessments']['payload']['clusters']:
        cluster = load_json(artifact)
        scope = cluster['community_id']
        if scope in records and any(row.get('member_npi') in cluster['members'] for row in records[scope]):
            del records[scope]
        if not records:
            break
    if records:
        return {}
    if evaluation:
        metrics = load_json(by['evaluation']['payload']['metrics'][0])
        bound = authenticated_reviews(evaluation, 'campaign', as_of, selection_hash=metrics['selection_hash'])
        selected = {row['billing_npi'] for key in ('top', 'baseline_top', 'borderline', 'controls')
                    for row in metrics['selection'][key]}
        if not any(row.get('member_npi') in selected for row in bound):
            return {}
    return {name: value for name, value in by.items() if name not in _REVIEW_STAGES}


def _verified_stage(path, retained, name, protocol, settings):
    value = retained if retained is not None else validate_manifest(json.loads(path.read_bytes()))
    if value['stage'] != name:
        raise ValueError('Checkpoint stage differs')
    if name == 'qualified':
        _verified(protocol['payload']['config'], settings)
    require_inputs(protocol, value)
    return value


def _stage_specifications(by, reviews):
    yield 'qualified', qualify_population, ()
    yield 'references', qualify_references, ()
    yield 'features', build_investigation_features, (by['qualified'], by['references'])
    yield 'scores', fit_score_population, (by['features'],)
    yield 'similarity', cluster_similarity, (by['scores'], by['features'])
    yield 'communities', discover_communities, (by['features'], by['scores'], by['references'])
    yield 'assessments', assess_clusters, (by['communities'], by['similarity'], by['features'],
                                          by['references'], reviews.get('communities'))
    yield 'evaluation', evaluate_campaign, (by['features'], by['scores'], by['assessments'],
                                            by['references'], reviews.get('evaluation'))
    yield 'packages', package_clusters, (by['assessments'], by['evaluation'],
                                          [by[key] for key in PARENTS['packages'][2:]])


def run_investigation(config, settings, resume_run_id=None, reviews=None):
    started = time.monotonic()
    verify_execution(config)
    runtime = Settings.model_validate(settings)
    protocol = freeze_protocol(config, settings)
    root = Path(runtime.build_root)
    protocol_id = protocol['manifest_id']
    reviews = reviews or {}
    run_id = (canonical_id('campaign_review_run', dict(protocol_id=protocol_id, review_hash=canonical_id('review_input', reviews)))
              if reviews else protocol_id)
    prior_path = root / f'campaign-{run_id}.json'
    lock = os.open(root / 'investigation-campaign.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    active = 'qualified'
    budget = None
    stages = []
    by = {}
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return make_manifest('campaign', protocol, None, state='blocked', reasons=['another_campaign_is_active'])

        # Existing immutable results can be verified after the computation allocation closes.
        if prior_path.exists():
            cached = _supervise(_verified_cached_campaign, (prior_path, protocol, settings), root,
                                time.monotonic() + runtime.timeout_seconds)
            if resume_run_id in (None, run_id, cached['manifest_id']):
                return cached
        if resume_run_id is not None and resume_run_id != run_id:
            return make_manifest('campaign', protocol, None, state='blocked', reasons=['resume_protocol_mismatch'])

        base_path = root / f'campaign-{protocol_id}.json'
        base = {}
        if reviews and base_path.exists():
            base = _supervise(_reviewed_base, (base_path, protocol, reviews), root, time.monotonic() + runtime.timeout_seconds)
        budget = ExecutionBudget.open(settings, protocol_id, run_id if base else protocol_id, started)
        budget.check()
        wall_limit = dict(wall_deadline_ns=budget.wall_deadline_ns, on_wall_expiry=budget.observe_wall)
        protocol_path = root / f'protocol-{protocol_id}.json'
        if not protocol_path.exists():
            checkpoint(protocol_path, protocol, budget.check)

        for name, function, args in _stage_specifications(by, reviews):
            active = name
            deadline = budget.check()
            stage_key = run_id if name in _REVIEW_STAGES else protocol_id
            path = root / f'{name}-{stage_key}.json'
            retained = base.get(name)
            cached_stage = retained is not None or path.exists()
            if cached_stage:
                value = _supervise(_verified_stage, (path, retained, name, protocol, settings), root, deadline, **wall_limit)
            elif name == 'communities' and protocol['payload']['config']['version'] == 2:
                # Persistent scope receipts belong in the run root, outside stage scratch.
                value = _supervise(function, (*args, protocol, settings), root, deadline, **wall_limit)
            elif name == 'scores':
                value = function(*args, protocol, settings, deadline=deadline, **wall_limit)
            else:
                value = _supervise(function, (*args, protocol), root, deadline, settings, **wall_limit)
            stages.append(value)
            # Diagnostic attempts are never consumed as completed stage checkpoints.
            checkpoint(root / f'attempt-{run_id}-{name}-{uuid4().hex}.json', value)
            budget.check()
            if value['state'] != 'complete':
                return make_manifest('campaign', protocol, None, _with_measurements(value['coverage'], budget.measurements()),
                                     state=value['state'], inputs=[stage['manifest_id'] for stage in stages],
                                     reasons=[f"{name}_{value['state']}", *value['reasons']])
            require_predecessors(value, by, protocol)
            by[name] = value
            if not cached_stage:
                checkpoint(path, value, budget.check)

        active = 'finalization'
        deadline = budget.check()
        finalizer = partial(finish_campaign, elapsed=0., timing=(budget.attempt_started, budget.started_wall_ns))
        result = _supervise(finalizer, (stages, protocol), root, deadline, settings, **wall_limit)
        checkpoint(prior_path, result, budget.check)
        return result
    except ExecutionLimit as error:
        coverage = stages[-1]['coverage'] if stages else {}
        measurements = budget.measurements() if budget else {'campaign_elapsed_seconds': time.monotonic() - started}
        return make_manifest('campaign', protocol, None, _with_measurements(coverage, measurements), state='blocked',
                             inputs=[stage['manifest_id'] for stage in stages],
                             reasons=[f'{active}_blocked', str(error)])
    except (ValueError, OSError):
        return make_manifest('campaign', protocol, None, state='failed',
                             reasons=['checkpoint_integrity_failure' if prior_path.exists() else f'{active}_failed'])
    finally:
        os.close(lock)
