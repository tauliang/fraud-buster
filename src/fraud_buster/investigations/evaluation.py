"""Frozen workload evaluation; unreviewed observations never become negatives."""
from collections import defaultdict
from fraud_buster.contracts.identity import canonical_id
from pathlib import Path
from tempfile import TemporaryDirectory
from fraud_buster.investigations.assessment import authenticated_reviews
from fraud_buster.investigations.io import config,require_inputs,load_json,store_json,engine,parquet_sql,literal
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.entity_groups import NPI_BASIS, RELATED_BASIS, feature_grouping


def promotion_gate(cases,records,budget=20):
    reasons=[];development={r.get('identity_group',r['npi']) for r in cases if r.get('split')=='development'}
    heldout={r.get('identity_group',r['npi']) for r in cases if r.get('split')=='test' and r.get('eligible') and r.get('observable')}
    if development&heldout:reasons.append('benchmark_entity_leakage')
    if len(heldout-development)<5:reasons.append('insufficient_heldout_benchmark')
    latest={}
    for row in sorted(records,key=lambda r:(r.get('reviewed_at',''),r.get('sequence',0))):
        latest[(row['channel'],row.get('stratum','top'),row['member_npi'],row['reviewer_id'])]=row
    groups=defaultdict(list)
    for row in latest.values():groups[(row['channel'],row.get('stratum','top'),row.get('identity_group',row['member_npi']))].append(row)
    strata={};supported=defaultdict(set);complete=defaultdict(int);incremental=set();disagreements=0
    for (channel,stratum,identity),rows in groups.items():
        member_reviewers = defaultdict(set)
        for row in rows:
            member_reviewers[row['member_npi']].add(row['reviewer_id'])
        dispositions={r['disposition'] for r in rows}
        # Related providers share an accounting unit, but each provider needs its own review quorum.
        reviewed=all(len(people)>=2 for people in member_reviewers.values()) and len(dispositions)==1
        concern=reviewed and dispositions=={'supported_concern'} and all(r.get('independent_corroboration') for r in rows)
        key=channel+':'+stratum;item=strata.setdefault(key,dict(selected_entities=0,reviewed_entities=0,supported_concerns=0,data_defects=0,review_seconds=0.))
        item['selected_entities']+=1;item['reviewed_entities']+=int(reviewed);item['supported_concerns']+=int(concern)
        item['data_defects']+=int(any(r.get('data_defect') for r in rows));item['review_seconds']+=sum(r.get('review_seconds',0) for r in rows)
        disagreements+=int(len(dispositions)>1)
        if stratum=='top':
            complete[channel]+=int(reviewed)
            if concern:supported[channel].add(identity)
            if concern and channel=='model' and all(r.get('selection_reason')=='model_only' for r in rows):incremental.add(identity)
    if any(complete[channel]!=budget for channel in ('baseline','model')):reasons.append('incomplete_comparable_review_budget')
    additional=incremental-supported['baseline']
    if not additional:reasons.append('no_incremental_supported_model_only_lead')
    if len(supported['model'])<len(supported['baseline']):reasons.append('model_yield_lower_than_baseline')
    for item in strata.values():item['supported_concern_yield']=item['supported_concerns']/item['reviewed_entities'] if item['reviewed_entities'] else None
    return dict(status='shadow' if reasons else 'pilot',reasons=reasons,heldout_eligible_cases=len(heldout-development),strata=strata,
                additional_model_only_concerns=sorted(additional),reviewer_disagreements=disagreements,population_precision=None,population_recall=None,
                interpretation='selected_review_yield_not_population_accuracy',comparable_budget=budget)


def frozen_review_selection(db,cfg,features):
    # Cross-family raw model scores have different reference distributions.
    columns={r[0] for r in db.execute('DESCRIBE scored').fetchall()}
    if 'anomaly_percentile' not in columns:
        raise ValueError('Comparable train-relative anomaly ranks are required')
    if db.execute('SELECT count(*) FROM scored WHERE anomaly_percentile IS NULL OR NOT isfinite(anomaly_percentile) OR anomaly_percentile<0 OR anomaly_percentile>1').fetchone()[0]:
        raise ValueError('Invalid train-relative anomaly rank')
    # Rank workload at provider grain, not repeated monthly windows.
    db.execute('''CREATE TEMP TABLE workload AS SELECT w.* EXCLUDE(n),r.billing_npi IS NOT NULL AS deterministic_concern FROM(SELECT *,row_number() OVER(PARTITION BY billing_npi ORDER BY anomaly_percentile DESC,observation_id) AS n FROM scored) w LEFT JOIN(SELECT DISTINCT billing_npi FROM deterministic) r USING(billing_npi) WHERE n=1''')
    top=db.execute('SELECT * FROM workload ORDER BY anomaly_percentile DESC,observation_id LIMIT 20').to_arrow_table().to_pylist()
    borderline=db.execute('SELECT * FROM workload ORDER BY anomaly_percentile DESC,observation_id LIMIT 10 OFFSET 20').to_arrow_table().to_pylist()
    db.execute(f"CREATE VIEW unflagged_controls AS SELECT * FROM workload WHERE observation_id NOT IN(SELECT observation_id FROM workload ORDER BY anomaly_percentile DESC,observation_id LIMIT 30) AND billing_npi NOT IN(SELECT billing_npi FROM deterministic)")
    controls=db.execute(f"SELECT * FROM unflagged_controls ORDER BY sha256({literal(str(cfg['seed']))}||observation_id),observation_id LIMIT 10").to_arrow_table().to_pylist()
    total=db.execute('SELECT count(*) FROM workload').fetchone()[0]
    control_population=db.execute('SELECT count(*) FROM unflagged_controls').fetchone()[0]
    return dict(top=top,borderline=borderline,controls=controls,provider_population=total,control_population=control_population,control_inclusion_probability=min(1.,10/max(1,control_population)),
                control_interpretation='unflagged_evaluable_not_certified_clean',budgets=dict(top=20,borderline=10,controls=10,clusters=10))


def case_observable(db,case,cfg):
    """Observability for the primary billing model, distinct from case truth."""
    if not case.get('eligible') or case.get('program')!='Medicaid' or 'billing' not in case.get('roles',[]) or case.get('known_at','9999')>cfg['as_of']:
        return False
    codes=','.join(literal(c) for c in case.get('hcpcs_codes',[])) or "''"
    families=','.join(literal(c) for c in case.get('families',[])) or "''"
    return bool(db.execute(f'''SELECT count(*) FROM features f JOIN scored s USING(observation_id,family,service_month)
        WHERE f.billing_npi=? AND f.eligibility='evaluable' AND (f.hcpcs IN ({codes}) OR f.family IN ({families}))
        AND f.service_month>? AND f.service_month<=?
        AND try_strptime(f.service_month,'%Y-%m')::DATE>=try_cast(? AS DATE)
        AND last_day(try_strptime(f.service_month,'%Y-%m'))<=try_cast(? AS DATE)''',
        [case.get('npi'),cfg['validation_end'],cfg['test_end'],case.get('conduct_start'),case.get('conduct_end')]).fetchone()[0])


def _sensitivity_summary(scores, cases, cfg):
    sensitivities = [m.get('sensitivity', {}) for a in scores['payload']['model_artifacts'] for m in load_json(a)['models']]
    holdouts = [s.get('billing_entity_holdout', {}) for s in sensitivities]
    documented = sum(r.get('status') == 'evaluated_documented_groups_with_npi_fallback' for r in holdouts)
    summary = dict(billing_npi_holdout_cohorts=sum(r.get('scored_observations', 0) > 0 for r in holdouts) - documented,
                   prepandemic_cohorts=sum(s.get('prepandemic', {}).get('scored_observations', 0) > 0 for s in sensitivities),
                   related_organization_groups='unqualified', fraud_accuracy='not_established')
    if any(spec['kind'] == 'organization' for spec in cfg['references']):
        grouped = sum(r.get('organization_group_coverage', {}).get('grouped_observations', 0) for r in holdouts)
        total = scores['coverage']['scored_observations']
        eligible = {r['npi'] for r in cases if r['eligible']}
        grouped_cases = {r['npi'] for r in cases if r['eligible'] and r.get('identity_group_basis') == RELATED_BASIS}
        summary.update(
            related_organization_groups='partially_qualified' if grouped or grouped_cases else 'unqualified',
            documented_group_policy_cohorts=documented,
            organization_group_coverage=dict(grouped_observations=grouped, ungrouped_observations=total-grouped),
            benchmark_group_coverage=dict(grouped_eligible_npis=len(grouped_cases),
                                          ungrouped_eligible_npis=len(eligible-grouped_cases)),
        )
    return summary


def evaluate_campaign(features,scores,assessments,references,reviews,protocol,settings):
    cfg=config(protocol);require_inputs(protocol,features,scores,assessments,references)
    cases=[r for a in references['payload']['case_benchmark'] for r in load_json(a)]
    with TemporaryDirectory(dir=settings['build_root']) as folder:
        with engine(settings,Path(folder)) as db:
            db.execute(f'CREATE VIEW features AS SELECT * FROM {parquet_sql(features["payload"]["feature_partitions"])}')
            rule_source=parquet_sql(features['payload']['rule_candidates'])
            if db.execute(f'SELECT count(*) FROM {rule_source}').fetchone()[0]:db.execute(f'CREATE VIEW deterministic AS SELECT * FROM {rule_source} WHERE service_month>{literal(cfg["validation_end"])} AND service_month<={literal(cfg["test_end"])}')
            else:db.execute('CREATE VIEW deterministic AS SELECT * FROM features WHERE false')
            if scores['payload']['score_partitions']:
                db.execute(f'CREATE VIEW scored AS SELECT * FROM {parquet_sql(scores["payload"]["score_partitions"])} WHERE service_month>{literal(cfg["validation_end"])} AND service_month<={literal(cfg["test_end"])}')
                selection=frozen_review_selection(db,cfg,features)
            else:
                db.execute('CREATE VIEW scored AS SELECT * FROM features WHERE false')
                selection=dict(top=[],borderline=[],controls=[],provider_population=0,control_inclusion_probability=None,budgets=dict(top=20,borderline=10,controls=10,clusters=10))
            for case in cases:case['observable']=case_observable(db,case,cfg)
            baseline=db.execute('''SELECT * EXCLUDE(n) FROM(SELECT *,row_number() OVER(PARTITION BY billing_npi ORDER BY minimum_ratio DESC NULLS LAST,observation_id,to_json(d)) AS n
                FROM deterministic d WHERE service_month>? AND service_month<=?) WHERE n=1 ORDER BY minimum_ratio DESC NULLS LAST,observation_id LIMIT 20''',[cfg['validation_end'],cfg['test_end']]).to_arrow_table().to_pylist() if db.execute('SELECT count(*) FROM deterministic').fetchone()[0] else []
            selection['baseline_top']=baseline
    selection_hash=canonical_id('frozen_review_workload',selection)
    # Isolated/unseeded controls can lack a dossier. Surface this gap explicitly;
    # never count unavailable selected evidence as a clean or completed review.
    selected_scopes={(r['billing_npi'],r['family'],r['service_month']) for key in ('top','baseline_top','borderline','controls') for r in selection[key]}
    available=set()
    for artifact in assessments['payload']['clusters']:
        cluster=load_json(artifact);cohort=cluster['scope']
        available.update((member,cohort['family'],cohort['service_month']) for member in cluster['members'] if (member,cohort['family'],cohort['service_month']) in selected_scopes)
    unavailable=[];available_count=0
    for stratum in ('top','baseline_top','borderline','controls'):
        for row in selection[stratum]:
            if (row['billing_npi'],row['family'],row['service_month']) in available:available_count+=1
            else:unavailable.append(dict(stratum=stratum,billing_npi=row['billing_npi'],family=row['family'],service_month=row['service_month'],reason='no_pinned_community_in_selected_scope'))
    records=authenticated_reviews(reviews,'campaign',cfg['as_of'],selection_hash=selection_hash)
    # Decisions outside the frozen selection cannot change the evaluation gate.
    selected={r['billing_npi'] for key in ('top','baseline_top','borderline','controls') for r in selection[key]}
    _, related_groups, _ = feature_grouping(features, protocol, cfg, settings['artifact_root'])
    selected_records = []
    for row in records:
        member = row['member_npi']
        if member in selected:
            selected_records.append(row | dict(identity_group=related_groups.get(member, member),
                                               identity_group_basis=RELATED_BASIS if member in related_groups else NPI_BASIS))
    result=promotion_gate(cases,selected_records)
    result['review_availability']=dict(available_count=available_count,unavailable_count=len(unavailable),unavailable=unavailable)
    if unavailable:
        result['status']='shadow';result['reasons'].append('selected_workload_evidence_unavailable')
    result.update(sensitivity=_sensitivity_summary(scores,cases,cfg),benchmark_observability=cases,selection_hash=selection_hash,retrospective_case_reconstruction=True,historical_detection_simulation='not_established',unseen_entity_evaluation='not_established',
                  preliminary_2024='separate_sensitivity_not_in_primary_yield',prepandemic_sensitivity='not_established',selection=selection)
    # Missing entity-heldout/sensitivity evidence prevents broad promotion even with selected review yield.
    if result['status']=='pilot':result['status']='shadow';result['reasons'].append('entity_holdout_and_prepandemic_sensitivity_not_established')
    review_artifacts=[store_json(reviews,settings)] if reviews else []
    metrics=store_json(result,settings);promotion=store_json({k:result[k] for k in ('status','reasons','heldout_eligible_cases','additional_model_only_concerns')},settings)
    return make_manifest('evaluation',protocol,dict(metrics=[metrics],promotion=[promotion]),inputs=[m['manifest_id'] for m in (features,scores,assessments,references)]+[a['sha256'] for a in review_artifacts],
                         artifacts=[metrics,promotion]+review_artifacts,reasons=result['reasons'])
