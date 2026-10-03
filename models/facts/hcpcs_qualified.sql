select source_row_id, source_revision_id, row_group, row_in_group,
       billing_npi, servicing_npi, program, hcpcs, service_month, released_lines
from read_parquet({{ var('qualified_path') }})
