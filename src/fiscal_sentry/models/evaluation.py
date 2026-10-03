"""Fixed-budget holdout evaluation with immutable review and promotion basis."""
import math
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StrictInt, model_validator

from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.detection.registry import validate_rule
from fiscal_sentry.models.experiments import (Hash, Input, Name, Population, Strict, Version,
                                            persist, read_json)
from fiscal_sentry.quality.contracts import Scope
from fiscal_sentry.storage.artifacts import ArtifactManifest, verify_artifact


class Reference(Strict):
    artifact: ArtifactManifest


class Observation(Strict):
    id: Name
    subgroup: Name
    row_set: ArtifactManifest


class Scenario(Strict):
    name: Name
    threshold: float
    candidates: list[Name]


class Selection(Strict):
    contract_version: Version
    activation: Literal['fixture']
    method: Literal['rule', 'model']
    holdout_snapshot: Hash
    scope: Scope
    protocol_hash: Hash
    budget: Annotated[StrictInt, Field(ge=1, le=10000)]
    experiment_id: Hash | None
    experiment_artifact: ArtifactManifest | None
    baseline_rule: dict[str, object] | None
    baseline_artifact: ArtifactManifest | None
    population: Annotated[list[Observation], Field(min_length=1, max_length=10000)]
    candidates: list[Name]
    sensitivity: Annotated[list[Scenario], Field(max_length=32)]

    @model_validator(mode='after')
    def validate_selection(self):
        ids = [x.id for x in self.population]
        if len(ids) != len(set(ids)) or len(self.candidates) != self.budget:
            raise ValueError('Population must be distinct and base selection must exhaust its fixed budget')
        for candidates in [self.candidates] + [x.candidates for x in self.sensitivity]:
            if len(candidates) > self.budget or len(candidates) != len(set(candidates)) or not set(candidates) <= set(ids):
                raise ValueError('Invalid candidate membership')
        if any(not math.isfinite(x.threshold) for x in self.sensitivity):
            raise ValueError('Nonfinite sensitivity threshold')
        if len({x.name for x in self.sensitivity}) != len(self.sensitivity):
            raise ValueError('Duplicate sensitivity scenario')
        if self.method == 'model' and (self.experiment_id is None or self.experiment_artifact is None):
            raise ValueError('Missing model experiment provenance')
        if self.method == 'rule':
            if self.baseline_rule is None or self.baseline_artifact is None:
                raise ValueError('Missing baseline rule/configuration provenance')
            validate_rule(self.baseline_rule)
        elif self.baseline_rule is not None or self.baseline_artifact is not None:
            raise ValueError('Model selection cannot carry baseline rule provenance')
        return self


class Outcome(Strict):
    id: Name
    disposition: Literal['actionable', 'data_defect', 'other', 'unreviewed']
    minutes: Annotated[float, Field(ge=0, le=1e6, allow_inf_nan=False)]
    analyst: Name
    program_reviewer: Name


class ReviewPolicy(Strict):
    max_minutes_per_candidate: Annotated[float, Field(gt=0, le=1e6, allow_inf_nan=False)]
    max_data_defect_fraction: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
    sensitivity_reviewed: bool
    new_capability_justification: Name | None


class ManualDecision(Strict):
    actor: Name
    authority: Literal['model_promotion_reviewer']
    decision: Literal['defer', 'recommend']
    basis_hash: Hash
    rationale: Annotated[str, Field(min_length=1, max_length=4096)]


class Reviews(Strict):
    contract_version: Version
    activation: Literal['fixture']
    holdout_snapshot: Hash
    protocol_hash: Hash
    scope: Scope
    credible: bool
    independent: bool
    outcomes: Annotated[list[Outcome], Field(max_length=10000)]
    policy: ReviewPolicy
    manual_decision: ManualDecision | None

    @model_validator(mode='after')
    def distinct_reviews(self):
        if len({x.id for x in self.outcomes}) != len(self.outcomes):
            raise ValueError('Duplicate review outcome')
        return self


def _frozen_experiment(result):
    if not isinstance(result, dict) or 'report_artifact' not in result:
        raise ValueError('Missing completed experiment report')
    report = read_json(result['report_artifact'])
    supplied = {k: v for k, v in result.items() if k != 'report_artifact'}
    if canonical_json(report) != canonical_json(supplied):
        raise ValueError('Experiment does not match frozen report')
    _validate_experiment(report)
    return report


def _validate_experiment(report):
    if (not isinstance(report, dict) or report.get('status') != 'experimental'
            or report.get('activation') != 'fixture' or report.get('publication_allowed') is not False
            or report.get('score_field') != 'anomaly_score' or not isinstance(report.get('scores'), list)):
        raise ValueError('Only complete fixture holdout experiments can be selected')
    required = ['training_snapshot', 'holdout_snapshot', 'config_hash', 'model_lock_hash',
                'model_hash', 'experiment_id', 'model_artifact', 'holdout_input', 'training_input', 'scope']
    if any(k not in report for k in required):
        raise ValueError('Incomplete experiment provenance')
    identity = {k: report[k] for k in required[:5]}
    if report['experiment_id'] != canonical_id('model_experiment', identity):
        raise ValueError('Experiment identity mismatch')
    if not verify_artifact(report['model_artifact']) or report['model_hash'] != report['model_artifact']['sha256']:
        raise ValueError('Model artifact unavailable or corrupt')
    training = Input.model_validate(report['training_input'])
    trained = Population.model_validate(read_json(training.artifact.model_dump()))
    if (training.snapshot_id != training.artifact.sha256 or training.snapshot_id != report['training_snapshot']
            or report.get('transform_fit_snapshot') != training.snapshot_id):
        raise ValueError('Training provenance mismatch')
    for row in trained.rows:
        if not verify_artifact(row.row_set.model_dump()):
            raise ValueError('Training lineage unavailable')
    holdout = Input.model_validate(report['holdout_input']).model_dump()
    population = Population.model_validate(read_json(holdout['artifact']))
    if (holdout['snapshot_id'] != holdout['artifact']['sha256']
            or holdout['snapshot_id'] != report['holdout_snapshot']
            or population.scope.model_dump() != report['scope']):
        raise ValueError('Holdout provenance mismatch')
    if (trained.scope != population.scope or trained.feature_schema != population.feature_schema
            or not trained.qualified or not population.qualified
            or trained.activation != 'fixture' or population.activation != 'fixture'
            or max(r.month for r in trained.rows) >= min(r.month for r in population.rows)):
        raise ValueError('Invalid chronological qualification')
    scores = report['scores']
    if len(scores) != len(population.rows):
        raise ValueError('Incomplete scoring population')
    for score, row in zip(scores, population.rows, strict=True):
        if (not isinstance(score, dict) or score.get('id') != row.id
                or score.get('subgroup') != row.subgroup or score.get('row_set') != row.row_set.model_dump()
                or type(score.get('anomaly_score')) not in (int, float)
                or not math.isfinite(score['anomaly_score']) or not score.get('explanation')):
            raise ValueError('Invalid scored observation or explanation')
        if not verify_artifact(row.row_set.model_dump()):
            raise ValueError('Score lineage unavailable')


def _rank(report, budget, threshold=None):
    rows = sorted(report['scores'], key=lambda x: (-x['anomaly_score'], x['id']))
    return [x['id'] for x in rows if threshold is None or x['anomaly_score'] >= threshold][:budget]


def select_candidates(result: dict[str, object], budget: int, protocol_hash: str,
                      thresholds: list[float]) -> dict[str, object]:
    """Freeze deterministic selection; explicit thresholds are fixture scenarios, not policy defaults."""
    report = _frozen_experiment(result)
    if (type(budget) is not int or not 1 <= budget <= len(report['scores'])
            or not isinstance(thresholds, list) or len(thresholds) > 32
            or any(type(t) is not float or not math.isfinite(t) for t in thresholds)
            or len(set(thresholds)) != len(thresholds)):
        raise ValueError('Invalid candidate budget or sensitivity thresholds')
    payload = Selection.model_validate({
        'contract_version': 1, 'activation': 'fixture', 'method': 'model',
        'holdout_snapshot': report['holdout_snapshot'], 'scope': report['scope'],
        'protocol_hash': protocol_hash, 'budget': budget, 'experiment_id': report['experiment_id'],
        'experiment_artifact': result['report_artifact'],
        'baseline_rule': None, 'baseline_artifact': None,
        'population': [{'id': r['id'], 'subgroup': r['subgroup'], 'row_set': r['row_set']}
                       for r in report['scores']], 'candidates': _rank(report, budget),
        'sensitivity': [{'name': f'threshold-{i}', 'threshold': t, 'candidates': _rank(report, budget, t)}
                        for i, t in enumerate(thresholds)]}).model_dump()
    root = Path(result['report_artifact']['root'])
    return {'artifact': persist(root, canonical_json(payload))}


def _selection(reference, method):
    ref = Reference.model_validate(reference)
    selection = Selection.model_validate(read_json(ref.artifact.model_dump()))
    if selection.method != method:
        raise ValueError('Wrong comparison method')
    for row in selection.population:
        if not verify_artifact(row.row_set.model_dump()):
            raise ValueError('Selection lineage unavailable')
    if method == 'rule':
        baseline = read_json(selection.baseline_artifact.model_dump())
        if canonical_json(baseline) != canonical_json(selection.model_dump(exclude={'baseline_artifact'})):
            raise ValueError('Selection does not match pinned baseline evaluation')
    if method == 'model':
        report = read_json(selection.experiment_artifact.model_dump())
        _validate_experiment(report)
        expected_population = [Observation.model_validate({k: r[k] for k in ['id', 'subgroup', 'row_set']})
                               for r in report['scores']]
        if (selection.experiment_id != report['experiment_id'] or selection.holdout_snapshot != report['holdout_snapshot']
                or selection.scope.model_dump() != report['scope'] or selection.population != expected_population
                or selection.candidates != _rank(report, selection.budget)
                or any(x.candidates != _rank(report, selection.budget, x.threshold) for x in selection.sensitivity)):
            raise ValueError('Selection does not match experiment')
    return selection, ref.artifact


def _metrics(selection, candidates, outcomes):
    if not candidates:
        return {'reviewed': 0, 'actionable_yield': None, 'data_defect_fraction': None,
                'minutes_per_candidate': None, 'subgroup_coverage': {
                    group: 0.0 for group in sorted({x.subgroup for x in selection.population})}}
    records = [outcomes[id] for id in candidates]
    return {'reviewed': len(records),
            'actionable_yield': sum(x.disposition == 'actionable' for x in records)/len(records),
            'data_defect_fraction': sum(x.disposition == 'data_defect' for x in records)/len(records),
            'minutes_per_candidate': sum(x.minutes for x in records)/len(records),
            'subgroup_coverage': {
                group: sum(x.id in candidates for x in selection.population if x.subgroup == group)
                       /sum(x.subgroup == group for x in selection.population)
                for group in sorted({x.subgroup for x in selection.population})}}


def compare_experiment(rule_results: dict[str, object], model_results: dict[str, object],
                       reviews: dict[str, object]) -> dict[str, object]:
    rule, rr = _selection(rule_results, 'rule')
    model, mr = _selection(model_results, 'model')
    rv = Reference.model_validate(reviews).artifact
    review = Reviews.model_validate(read_json(rv.model_dump()))
    if (rule.holdout_snapshot != model.holdout_snapshot or rule.scope != model.scope
            or rule.protocol_hash != model.protocol_hash or rule.budget != model.budget
            or rule.population != model.population or review.holdout_snapshot != model.holdout_snapshot
            or review.scope != model.scope or review.protocol_hash != model.protocol_hash):
        raise ValueError('Comparisons require identical scope, holdout population, budget and review protocol')
    outcomes = {x.id: x for x in review.outcomes}
    population = {x.id for x in model.population}
    if not set(outcomes) <= population:
        raise ValueError('Review outside holdout population')
    required = set(rule.candidates + model.candidates)
    for scenario in rule.sensitivity + model.sensitivity:
        required.update(scenario.candidates)
    reasons = []
    if not review.credible or not review.independent:
        reasons.append('credible_independent_reviews_unavailable')
    if not required <= set(outcomes) or any(outcomes[id].disposition == 'unreviewed' for id in required & set(outcomes)):
        reasons.append('incomplete_holdout_reviews')
    if any(outcomes[id].analyst == outcomes[id].program_reviewer for id in required & set(outcomes)):
        reasons.append('independent_program_review_unavailable')
    metrics = sensitivity = None
    recommended = False
    if not reasons:
        metrics = {'rule': _metrics(rule, rule.candidates, outcomes),
                   'model': _metrics(model, model.candidates, outcomes)}
        sensitivity = {method: [{'name': s.name, 'threshold': s.threshold,
                                'metrics': _metrics(selection, s.candidates, outcomes)}
                               for s in selection.sensitivity]
                       for method, selection in [('rule', rule), ('model', model)]}
        if not model.sensitivity or not rule.sensitivity or not review.policy.sensitivity_reviewed:
            reasons.append('sensitivity_analysis_not_reviewed')
        if (metrics['model']['minutes_per_candidate'] > review.policy.max_minutes_per_candidate
                or metrics['model']['data_defect_fraction'] > review.policy.max_data_defect_fraction):
            reasons.append('review_burden_exceeds_reviewed_policy')
        if (metrics['model']['actionable_yield'] <= metrics['rule']['actionable_yield']
                and not review.policy.new_capability_justification):
            reasons.append('no_improvement_or_justified_new_capability')
        if metrics['model']['data_defect_fraction'] > metrics['model']['actionable_yield']:
            reasons.append('data_defects_exceed_actionable_yield')
        recommended = not reasons
    basis = {'rule_selection_hash': rr.sha256, 'model_selection_hash': mr.sha256,
             'reviews_hash': rv.sha256, 'experiment_id': model.experiment_id}
    # A decision pins analytical inputs and review policy, excluding its own self-reference.
    decision_basis = canonical_id('model_promotion_basis', {
        'rule_selection_hash': rr.sha256, 'model_selection_hash': mr.sha256,
        'review_protocol': review.model_dump(exclude={'manual_decision'})})
    if review.manual_decision is not None and review.manual_decision.basis_hash != decision_basis:
        raise ValueError('Manual decision is stale against review basis')
    result = {'contract_version': 1, 'status': 'experimental', **basis,
              'report_id': canonical_id('model_comparison', basis), 'scope': model.scope.model_dump(),
              'holdout_snapshot': model.holdout_snapshot, 'candidate_budget': model.budget,
              'metrics': metrics, 'sensitivity': sensitivity, 'reasons': reasons,
              'promotion_recommended': recommended, 'promotion_allowed': False,
              'promotion_basis_hash': decision_basis,
              'manual_decision': review.manual_decision.model_dump() if review.manual_decision else None,
              'fraud_probability': None, 'case_labels_changed': False,
              'inputs': {'rule_results': rr.model_dump(), 'model_results': mr.model_dump(), 'reviews': rv.model_dump()}}
    result['report_artifact'] = persist(Path(mr.root), canonical_json(result))
    return result
