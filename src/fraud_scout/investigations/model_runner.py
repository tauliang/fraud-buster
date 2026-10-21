"""Source-qualified train-only anomaly ranking; scores are never fraud probabilities."""
import pickle,math
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import RobustScaler
from sklearn.ensemble import IsolationForest
from fraud_scout.contracts.identity import canonical_id
from fraud_scout.storage.artifacts import verify_artifact
from fraud_scout.storage.mounts import artifact_path
from fraud_scout.models.experiments import _model_lock
from fraud_scout.investigations.io import config,require_inputs,engine,parquet_sql,literal,store,store_json,load_json
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.investigations.sampling import training_query
from fraud_scout.investigations.selections import persist_cohorts
from fraud_scout.investigations.hypotheses import FEATURES


def matrix(rows):
    return np.array([[r.get(k) if r.get(k) is not None else np.nan for k in FEATURES] for r in rows],dtype=np.float64)


def heldout_entity(npi,seed):
    return int(canonical_id('billing_entity_holdout',dict(npi=npi,seed=seed))[:8],16)%5==0


def fitted_model(rows,cfg):
    imputer=SimpleImputer(strategy='median',keep_empty_features=True,add_indicator=True)
    train=imputer.fit_transform(matrix(rows));scaler=RobustScaler();train=scaler.fit_transform(train)
    if train.shape[1]>cfg['feature_limit']:raise ValueError('Transformed feature budget exceeded')
    model=IsolationForest(n_estimators=256,max_samples=256,contamination='auto',random_state=cfg['seed'],n_jobs=2).fit(train)
    return imputer,scaler,model


def training_transform_hash(imputer,scaler):
    return canonical_id('training_transform',dict(medians=[float(x) if math.isfinite(x) else None for x in imputer.statistics_],center=scaler.center_.tolist(),scale=scaler.scale_.tolist()))


def fit_sensitivity(training,cfg,work,index,settings,lock_hash):
    variants={};metadata={};files=[]
    for name,rows in (('billing_entity_holdout',[r for r in training if not heldout_entity(r['billing_npi'],cfg['seed'])]),
                      ('prepandemic',[r for r in training if r['service_month']<'2020-01'])):
        if len({r['billing_npi'] for r in rows})<cfg['min_training_providers']:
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


def select_seeds(db,cfg,features):
    rule_source=parquet_sql(features['payload']['rule_candidates'])
    if db.execute(f'SELECT count(*) FROM {rule_source}').fetchone()[0]:db.execute(f'CREATE VIEW rules AS SELECT DISTINCT observation_id,family,service_month FROM {rule_source}')
    else:db.execute('CREATE VIEW rules AS SELECT observation_id,family,service_month FROM feature_source WHERE false')
    db.execute("""CREATE VIEW seed_pool AS SELECT f.observation_id,f.billing_npi,f.hcpcs,f.family,f.service_month,f.period_status,
        s.anomaly_score,s.training_member,r.observation_id IS NOT NULL AS deterministic FROM feature_source f
        LEFT JOIN scores s USING(observation_id,family,service_month) LEFT JOIN rules r USING(observation_id,family,service_month)
        WHERE s.observation_id IS NOT NULL OR r.observation_id IS NOT NULL""")
    groups=db.execute('SELECT DISTINCT family,service_month FROM scores UNION SELECT DISTINCT family,service_month FROM rules ORDER BY 1,2').fetchall()
    for family,month in groups:
        budget=cfg['seed_budget']
        scope=f"family={literal(family)} AND service_month={literal(month)}"
        db.execute(f"CREATE OR REPLACE TEMP TABLE ranked_scope AS SELECT s.* FROM seed_pool s WHERE {scope}")
        count=db.execute('SELECT count(*) FROM ranked_scope').fetchone()[0]
        chosen=db.execute(f"SELECT * FROM ranked_scope WHERE deterministic ORDER BY anomaly_score DESC,observation_id LIMIT {budget//2}").to_arrow_table().to_pylist()
        chosen.extend(db.execute(f"SELECT * FROM ranked_scope WHERE NOT deterministic ORDER BY anomaly_score DESC,observation_id LIMIT {budget-len(chosen)}").to_arrow_table().to_pylist())
        ids={r['observation_id'] for r in chosen}
        if len(chosen)<budget:
            excluded=','.join(literal(x) for x in sorted(ids)) or "''"
            chosen.extend(db.execute(f"SELECT * FROM ranked_scope WHERE observation_id NOT IN ({excluded}) ORDER BY anomaly_score DESC,observation_id LIMIT {budget-len(chosen)}").to_arrow_table().to_pylist())
        seeds=[r|{'selection_reason':'deterministic_concern' if r['deterministic'] else 'model_only'} for r in chosen]
        yield dict(family=family,service_month=month,seeds=seeds,eligible_observations=count,unselected_observations=count-len(seeds),
                           selection_policy='stable_rank_half_deterministic_then_model_only_with_backfill',evaluation='temporal_continuation_unseen_entity_not_established')


def fit_score_population(features,protocol,settings):
    cfg=config(protocol);require_inputs(protocol,features)
    lock_hash,packages=_model_lock()
    if len(FEATURES)>cfg['feature_limit']:raise ValueError('Feature budget exceeded')
    metadata_artifacts=[];model_files=[];outputs=[];reasons=[];not_evaluable=0;scored=0
    with TemporaryDirectory(dir=settings['build_root']) as folder:
        work=Path(folder)
        with engine(settings,work) as db:
            db.execute(f'CREATE VIEW feature_source AS SELECT * FROM {parquet_sql(features["payload"]["feature_partitions"])}')
            families=[r[0] for r in db.execute('SELECT DISTINCT family FROM feature_source ORDER BY 1').fetchall()]
            not_evaluable=db.execute("SELECT count(*) FROM feature_source WHERE eligibility!='evaluable'").fetchone()[0]
            for index,family in enumerate(families):
                training=db.execute(training_query(family,cfg)).to_arrow_table().to_pylist()
                if len({r['billing_npi'] for r in training})<cfg['min_training_providers']:
                    reasons.append('insufficient_training_support')
                    not_evaluable+=db.execute("SELECT count(*) FROM feature_source WHERE family=? AND eligibility='evaluable'",[family]).fetchone()[0];continue
                imputer,scaler,model=fitted_model(training,cfg)
                path=work/f'model-{index}.pickle';path.write_bytes(pickle.dumps((imputer,scaler,model),protocol=5));artifact=store(path,settings['artifact_root'])
                metadata=dict(family=family,artifact=artifact,features=FEATURES,training_rows=len(training),training_ids=[r['observation_id'] for r in training],
                    sampling=[dict(observation_id=r['observation_id'],inclusion_probability=r['inclusion_probability']) for r in training],
                    transform_hash=training_transform_hash(imputer,scaler),
                    model_lock_hash=lock_hash,packages=packages,training_end=cfg['training_end'],evaluation='temporal_continuation',unseen_entity_status='billing_npi_sensitivity_separate_related_groups_unqualified')
                variants,sensitivity,variant_files=fit_sensitivity(training,cfg,work,index,settings,lock_hash)
                metadata['sensitivity']=sensitivity;model_files.extend([artifact]+variant_files)
                reader=db.execute(f"SELECT * FROM feature_source WHERE family={literal(family)} AND eligibility='evaluable' ORDER BY observation_id").to_arrow_reader(cfg['score_batch_rows'])
                out=work/f'scores-{index}.parquet';writer=None
                try:
                    for batch in reader:
                        rows=batch.to_pylist();values=scaler.transform(imputer.transform(matrix(rows)));scores=-model.score_samples(values)
                        records=[{k:r[k] for k in ('observation_id','billing_npi','hcpcs','family','service_month','period_status')}|
                                 dict(anomaly_score=float(score),training_member=r['service_month']<=cfg['training_end']) for r,score in zip(rows,scores)]
                        for r in records:r.update(entity_holdout_score=None,prepandemic_score=None)
                        for name,(vi,vs,vm) in variants.items():
                            indices=[i for i,r in enumerate(rows) if r['service_month']>cfg['training_end'] and (name!='billing_entity_holdout' or heldout_entity(r['billing_npi'],cfg['seed']))]
                            if not indices:continue
                            ranked=-vm.score_samples(vs.transform(vi.transform(matrix([rows[i] for i in indices]))))
                            column='entity_holdout_score' if name=='billing_entity_holdout' else 'prepandemic_score'
                            for i,value in zip(indices,ranked):records[i][column]=float(value)
                            sensitivity[name]['scored_observations']+=len(indices)
                        schema=pa.schema([(k,pa.string()) for k in ('observation_id','billing_npi','hcpcs','family','service_month','period_status')]+
                            [('anomaly_score',pa.float64()),('training_member',pa.bool_()),('entity_holdout_score',pa.float64()),('prepandemic_score',pa.float64())])
                        table=pa.Table.from_pylist(records,schema=schema)
                        if writer is None:writer=pq.ParquetWriter(out,table.schema,compression='zstd')
                        writer.write_table(table);scored+=len(records)
                finally:
                    if writer:writer.close()
                for value in sensitivity.values():
                    if value['scored_observations']==0 and value['status'].startswith('evaluated'):value['status']='not_evaluable_future_support'
                outputs.append(store(out,settings['artifact_root']))
                metadata_artifacts.append(store_json(dict(models=[metadata],feature_manifest_id=features['manifest_id'],model_lock_hash=lock_hash),settings))
            if outputs:
                db.execute(f'CREATE VIEW scores AS SELECT * FROM {parquet_sql(outputs)}')
            else:
                db.execute("CREATE VIEW scores AS SELECT observation_id,family,service_month,NULL::DOUBLE AS anomaly_score,NULL::BOOLEAN AS training_member FROM feature_source WHERE false")

            selection,selected=persist_cohorts(select_seeds(db,cfg,features),settings)
    if not metadata_artifacts:metadata_artifacts=[store_json(dict(models=[],feature_manifest_id=features['manifest_id'],model_lock_hash=lock_hash),settings)]
    payload=dict(model_artifacts=metadata_artifacts,score_partitions=outputs,selection=selection)
    return make_manifest('scores',protocol,payload,dict(eligible_observations=scored,scored_observations=scored,not_evaluable_observations=not_evaluable,
                         unselected_observations=scored-selected,scope='complete_qualified_feature_population_by_family'),inputs=[features['manifest_id']],
                         reasons=sorted(set(reasons+['shadow_model_not_promoted'])),artifacts=metadata_artifacts+model_files+outputs+payload['selection'])
