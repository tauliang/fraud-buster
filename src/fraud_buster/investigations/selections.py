"""Bounded cohort chunks; preserve complete seed coverage without huge JSON indexes."""
from fraud_buster.investigations.io import load_json,store_json


def persist_cohorts(cohorts,settings):
    outputs=[];chunk=[];family=None;selected=0
    for cohort in cohorts:
        if chunk and (cohort['family']!=family or len(chunk)>=24):
            outputs.append(store_json(dict(cohorts=chunk),settings));chunk=[]
        family=cohort['family'];chunk.append(cohort)
        selected+=sum(r.get('anomaly_score') is not None for r in cohort['seeds'])
    if chunk:outputs.append(store_json(dict(cohorts=chunk),settings))
    return outputs,selected


def selection_cohorts(scores):
    previous=None
    for artifact in scores['payload']['selection']:
        value=load_json(artifact)
        for cohort in value.get('cohorts',[value]):
            key=(cohort['family'],cohort['service_month'])
            if previous is not None and key<=previous:raise ValueError('Seed cohorts must have unique chronological scope order')
            previous=key;yield cohort
