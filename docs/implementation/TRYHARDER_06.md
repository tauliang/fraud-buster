# Iteration 6: Descriptive similarity

Added per-family/month HDBSCAN using frozen training preprocessing, five-member minimum clusters, five neighbors and EOM. Inputs are sorted deterministically; public group IDs hash exact member observation IDs and scope. Noise, membership strength and repeated provider identities remain explicit. No relationship edges or fraud labels are inferred. Cohorts over the configured limit block instead of being silently sampled; unsupported training transforms remain unavailable.

Behavioral RED: an empty implementation omitted all 32 observations and failed the budget and stability checks. GREEN: five unit/integration tests, 92% module coverage. Tests cover retained noise, reordered inputs, repeated identities, frozen model loading, exact 400-observation selected scope, and budget blocking. Integration tests have a distinct filename to avoid pytest's duplicate-module collection rule.

These synthetic correctness tests establish no clinical or fraud-detection validity. Real-data similarity groups have not yet been generated or reviewed.
