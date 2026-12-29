"""Observed role co-occurrence SQL with original source-grain provenance."""
from fraud_buster.investigations.curation import _valid_npi


def edge_query():
    return f'''WITH observed AS(SELECT billing_npi AS source_npi,servicing_npi AS target_npi,'billing' AS source_role,
        'servicing' AS target_role,hcpcs,family,service_month,sum(released_lines)::BIGINT AS released_lines,
        count(*)::BIGINT AS original_cells,'observed_role_cooccurrence' AS edge_type
        FROM source_cells WHERE coalesce({_valid_npi('servicing_npi')},false)
        GROUP BY 1,2,3,4,5,6,7)
        SELECT *,count(DISTINCT target_npi) OVER(PARTITION BY source_npi,family,service_month) AS source_global_degree,
        count(DISTINCT source_npi) OVER(PARTITION BY target_npi,family,service_month) AS target_global_degree,
        sum(released_lines) OVER(PARTITION BY source_npi,family,service_month) AS source_global_strength,
        sum(released_lines) OVER(PARTITION BY target_npi,family,service_month) AS target_global_strength FROM observed'''
