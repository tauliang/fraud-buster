"""Descriptive density membership; no inferred provider relationships."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from sklearn.cluster import HDBSCAN
from fraud_scout.contracts.identity import canonical_id
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.investigations.io import config,require_inputs,load_json,store_json,engine,parquet_sql,literal
from fraud_scout.investigations.model_runner import load_trusted_model,matrix
from fraud_scout.investigations.selections import selection_cohorts


def similarity_rows(rows,values,scope,cfg):
    if len(rows)>cfg['max_similarity_rows']:raise ValueError('blocked_similarity_budget')
    order=sorted(range(len(rows)),key=lambda i:rows[i]['observation_id']);rows=[rows[i] for i in order];values=values[order]
    if len(rows)>=5:
        model=HDBSCAN(min_cluster_size=5,min_samples=5,metric='euclidean',cluster_selection_method='eom').fit(values)
        labels=model.labels_;strength=model.probabilities_
    else:labels=np.full(len(rows),-1);strength=np.zeros(len(rows))
    groups={int(label):canonical_id('similarity_group',{'scope':scope,'members':sorted(rows[i]['observation_id'] for i,l in enumerate(labels) if l==label)})
            for label in set(labels) if label>=0}
    identities=Counter(r['billing_npi'] for r in rows)
    return [dict(observation_id=r['observation_id'],similarity_group_id=groups.get(int(label)),noise=bool(label<0),membership_strength=float(p),
                 duplicate_identity=identities[r['billing_npi']]>1,interpretation='descriptive_similarity_only',scope=scope)
            for r,label,p in zip(rows,labels,strength)]


def cluster_similarity(scores,features,protocol,settings):
    cfg=config(protocol);require_inputs(protocol,scores,features)
    by_family={}
    for artifact in scores['payload']['model_artifacts']:
        for m in load_json(artifact)['models']:by_family[m['family']]={k:m[k] for k in ('family','artifact','features','model_lock_hash')}
    outputs=[];reasons=[]
    with TemporaryDirectory(dir=settings['build_root']) as folder:
        with engine(settings,Path(folder)) as db:
            db.execute(f'CREATE VIEW features AS SELECT * FROM {parquet_sql(features["payload"]["feature_partitions"])}')
            for selection in selection_cohorts(scores):
                scope={k:selection[k] for k in ('family','service_month')}
                if len(selection['seeds'])>cfg['max_similarity_rows']:
                    return make_manifest('similarity',protocol,None,state='blocked',reasons=['blocked_similarity_budget'])
                if selection['family'] not in by_family:reasons.append('similarity_training_transform_unavailable');continue
                ids=','.join(literal(r['observation_id']) for r in selection['seeds']) or "''"
                rows=db.execute(f'SELECT * FROM features WHERE observation_id IN ({ids}) ORDER BY observation_id').to_arrow_table().to_pylist()
                if len(rows)!=len(selection['seeds']):raise ValueError('Similarity cohort coverage differs')
                imputer,scaler,_=load_trusted_model(by_family[selection['family']],settings)
                values=scaler.transform(imputer.transform(matrix(rows)))
                result=similarity_rows(rows,values,scope,cfg)
                outputs.append(store_json(dict(scope=scope,memberships=result,model_hash=by_family[selection['family']]['artifact']['sha256'],parameters=dict(min_cluster_size=5,min_samples=5,method='eom')),settings))
    return make_manifest('similarity',protocol,dict(memberships=outputs),inputs=[scores['manifest_id'],features['manifest_id']],
                         reasons=sorted(set(reasons)),artifacts=outputs)
