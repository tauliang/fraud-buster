"""Descriptive density membership; no inferred provider relationships."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from sklearn.cluster import HDBSCAN
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.investigations.cohort_io import family_sources
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.io import config,require_inputs,load_json,store_json,engine,literal
from fraud_buster.investigations.model_runner import load_trusted_model,matrix
from fraud_buster.investigations.selections import selection_cohorts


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
    cfg = config(protocol)
    require_inputs(protocol, scores, features)
    by_family = {}
    for artifact in scores['payload']['model_artifacts']:
        for model in load_json(artifact)['models']:
            by_family[model['family']] = {key: model[key] for key in ('family', 'artifact', 'features', 'model_lock_hash')}
    outputs = []
    reasons = set()
    parameters = dict(min_cluster_size=5, min_samples=5, method='eom')
    partitions = features['payload']['feature_partitions']
    if not partitions:
        raise ValueError('Parquet population is empty')
    with TemporaryDirectory(dir=settings['build_root']) as folder:
        with engine(settings,Path(folder)) as db:
            sources = family_sources(db, partitions)
            current_family = None
            imputer = scaler = None
            for selection in selection_cohorts(scores):
                scope = {key: selection[key] for key in ('family', 'service_month')}
                family = scope['family']
                if family != current_family:
                    current_family = family
                    imputer = scaler = None
                seeds = selection['seeds']
                model = by_family.get(family)
                if len(seeds) > cfg['max_similarity_rows']:
                    return make_manifest('similarity', protocol, None, state='blocked', reasons=['blocked_similarity_budget'])
                if seeds and model is None:
                    reasons.add('similarity_training_transform_unavailable')
                    continue

                memberships = []
                if seeds:
                    if imputer is None:
                        source = sources.get(family)
                        if source is None:
                            raise ValueError('Similarity cohort coverage differs')
                        db.execute(f'CREATE OR REPLACE TEMP VIEW features AS SELECT * FROM {source}')
                    expected_ids = sorted({row['observation_id'] for row in seeds})
                    ids = ','.join(literal(observation_id) for observation_id in expected_ids)
                    rows = db.execute(f'''SELECT * FROM features WHERE family=? AND service_month=?
                        AND observation_id IN ({ids}) ORDER BY observation_id''',
                        [scope['family'], scope['service_month']]).to_arrow_table().to_pylist()
                    if len(expected_ids) != len(seeds) or [row['observation_id'] for row in rows] != expected_ids:
                        raise ValueError('Similarity cohort coverage differs')
                    if imputer is None:
                        imputer, scaler = load_trusted_model(model, settings)[:2]
                    values = scaler.transform(imputer.transform(matrix(rows)))
                    memberships = similarity_rows(rows, values, scope, cfg)

                model_hash = model['artifact']['sha256'] if model is not None else None
                outputs.append(store_json(dict(scope=scope, memberships=memberships, model_hash=model_hash, parameters=parameters), settings))
    return make_manifest('similarity', protocol, dict(memberships=outputs), inputs=[scores['manifest_id'], features['manifest_id']],
                         reasons=sorted(reasons), artifacts=outputs)
