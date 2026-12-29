select billing_npi, program, hcpcs, service_month as month,
       sum(released_lines)::bigint as lines, count(*)::bigint as cell_count
from {{ ref('hcpcs_qualified') }}
group by billing_npi, program, hcpcs, service_month
