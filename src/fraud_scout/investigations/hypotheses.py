"""Declarative count-only screening; a trigger is not a finding of fraud."""
FEATURES=['log_lines','baseline_ratio','minimum_ratio','cell_lines_per_beneficiary','known_counterparties',
          'counterparty_concentration','known_role_fraction','year_ratio','year_missing']
GROWTH="eligibility='evaluable' AND minimum_scoring_lines::HUGEINT*2>baseline_twice*4 AND minimum_scoring_lines>=100"
