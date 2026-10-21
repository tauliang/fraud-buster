"""Frozen workload evaluation; unreviewed observations never become negatives."""
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from fraud_scout.investigations.assessment import authenticated_reviews
from fraud_scout.investigations.io import config,require_inputs,load_json,store_json,engine,parquet_sql,literal
from fraud_scout.investigations.contracts import make_manifest


def promotion_gate(cases,records,budget=20):
    reasons=[];development={r.get('identity_group',r['npi']) for r in cases if r.get('split')=='development'}
    heldout={r.get('identity_group',r['npi']) for r in cases if r.get('split')=='test' and r.get('eligible') and r.get('observable')}
    if development&heldout:reasons.append('benchmark_entity_leakage')
    if len(heldout-development)<5:reasons.append('insufficient_heldout_benchmark')
    groups=defaultdict(list)
    for row in records:groups[(row['channel'],row.get('stratum','top'),row.get('identity_group',row['member_npi']))].append(row)
    strata={};supported=defaultdict(set);complete=defaultdict(int);incremental=set();disagreements=0
    for (channel,stratum,identity),rows in groups.items():
        people={r['reviewer_id'] for r in rows};dispositions={r['disposition'] for r in rows}
        reviewed=len(people)>=2 and len(dispositions)==1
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


def frozen_review_selection(db,cfg):
    # Rank workload at provider grain, not repeated monthly windows.
    db.execute('''CREATE TEMP TABLE workload AS SELECT * EXCLUDE(n) FROM(SELECT *,row_number() OVER(PARTITION BY billing_npi ORDER BY anomaly_score DESC,observation_id) AS n FROM scored) WHERE n=1''')
    top=db.execute('SELECT * FROM workload ORDER BY anomaly_score DESC,observation_id LIMIT 20').to_arrow_table().to_pylist()
    borderline=db.execute('SELECT * FROM workload ORDER BY anomaly_score DESC,observation_id LIMIT 10 OFFSET 20').to_arrow_table().to_pylist()
    controls=db.execute(f"SELECT * FROM workload WHERE observation_id NOT IN(SELECT observation_id FROM workload ORDER BY anomaly_score DESC,observation_id LIMIT 30) ORDER BY sha256({literal(str(cfg['seed']))}||observation_id),observation_id LIMIT 10").to_arrow_table().to_pylist()
    total=db.execute('SELECT count(*) FROM workload').fetchone()[0]
    return dict(top=top,borderline=borderline,controls=controls,provider_population=total,control_inclusion_probability=min(1.,10/max(1,total-30)),
                control_interpretation='unflagged_evaluable_not_certified_clean',budgets=dict(top=20,borderline=10,controls=10,clusters=10))


def evaluate_campaign(features,scores,assessments,references,reviews,protocol,settings):
    cfg=config(protocol);require_inputs(protocol,features,scores,assessments,references)
    cases=[r for a in references['payload']['case_benchmark'] for r in load_json(a)]
    with TemporaryDirectory(dir=settings['build_root']) as folder:
        with engine(settings,Path(folder)) as db:
            db.execute(f'CREATE VIEW features AS SELECT * FROM {parquet_sql(features["payload"]["feature_partitions"])}')
            for case in cases:
                case['observable']=bool(db.execute('SELECT count(*) FROM features WHERE billing_npi=? AND service_month BETWEEN ? AND ?',
                                                  [case.get('npi'),str(case.get('conduct_start',''))[:7],str(case.get('conduct_end',''))[:7]]).fetchone()[0])
            if scores['payload']['score_partitions']:
                db.execute(f'CREATE VIEW scored AS SELECT * FROM {parquet_sql(scores["payload"]["score_partitions"])} WHERE service_month>{literal(cfg["validation_end"])} AND service_month<={literal(cfg["test_end"])}')
                selection=frozen_review_selection(db,cfg)
            else:selection=dict(top=[],borderline=[],controls=[],provider_population=0,control_inclusion_probability=None,budgets=dict(top=20,borderline=10,controls=10,clusters=10))
    records=authenticated_reviews(reviews,'campaign',cfg['as_of'])
    # Decisions outside the frozen selection cannot change the evaluation gate.
    selected={r['billing_npi'] for key in ('top','borderline','controls') for r in selection[key]}
    records=[r for r in records if r['member_npi'] in selected]
    result=promotion_gate(cases,records)
    result.update(retrospective_case_reconstruction=True,historical_detection_simulation='not_established',unseen_entity_evaluation='not_established',
                  preliminary_2024='separate_sensitivity_not_in_primary_yield',prepandemic_sensitivity='not_established',selection=selection)
    # Missing entity-heldout/sensitivity evidence prevents broad promotion even with selected review yield.
    if result['status']=='pilot':result['status']='shadow';result['reasons'].append('entity_holdout_and_prepandemic_sensitivity_not_established')
    review_artifacts=[store_json(reviews,settings)] if reviews else []
    metrics=store_json(result,settings);promotion=store_json({k:result[k] for k in ('status','reasons','heldout_eligible_cases','additional_model_only_concerns')},settings)
    return make_manifest('evaluation',protocol,dict(metrics=[metrics],promotion=[promotion]),inputs=[m['manifest_id'] for m in (features,scores,assessments,references)]+[a['sha256'] for a in review_artifacts],
                         artifacts=[metrics,promotion]+review_artifacts,reasons=result['reasons'])
