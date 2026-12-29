"""Deterministic two-stage provider/year sampling, independent of future rows."""
from fraud_buster.investigations.io import literal


def training_query(family,cfg):
    return f'''WITH strata AS(SELECT *,count(*) OVER(PARTITION BY billing_npi,substr(service_month,1,4)) AS stratum_n,
        row_number() OVER(PARTITION BY billing_npi,substr(service_month,1,4) ORDER BY sha256('within:{cfg['seed']}:'||observation_id),observation_id) AS within_rank
        FROM feature_source WHERE family={literal(family)} AND eligibility='evaluable' AND service_month<={literal(cfg['training_end'])}),
        firsts AS(SELECT *,count(*) OVER() AS strata_n FROM strata WHERE within_rank=1)
        SELECT *,1.0/stratum_n*least(1.0,{cfg['max_training_rows']}::DOUBLE/strata_n) AS inclusion_probability
        FROM firsts ORDER BY sha256('across:{cfg['seed']}:'||observation_id),observation_id LIMIT {cfg['max_training_rows']}'''
