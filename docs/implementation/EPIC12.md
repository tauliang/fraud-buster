# Epic 12 verification

`feat/epic12` starts from merged Epic 11 on main at `5b7eb54a2a4a0cac9f367e6eadc41df1c9b8c479`.

## Story 12.1 / #35

`interpret_reference` applies reviewed exact code/description pairs and action strings to original logical rows with canonical physical locators. Enrollment and action date interpretations are separately explicit. A versioned interpretation policy records reviewer/evidence, fixture restriction, history completeness and row budget. The checked-in HHS policy has no reviewed semantic mappings and remains blocked. Synthetic mappings cannot qualify a live cohort.

`match_month` emits one sealed role/NPI/month record regardless of reference multiplicity. Duplicate visible segments retain all distinct physical locators. Half-open intervals preserve inclusive end conversion, open ends only by policy, sentinel/reversed/overflow failures and monthly boundary ambiguity. Contradictory statuses require an actual intersecting interval in the same known reference state/program; missing activity state remains unresolved, and unknown reference state does not create a same-state contradiction. No public match stays unknown; 2026 actions for 2020 activity remain later context. Extract, release and observation dates remain separate, including knowledge observed after the activity month.

Acceptance T01/T02: fictional Medicaid billing subject `1234567893`, February 2020, three same-state enrollment rows produces multiplier 1 with all three locators; February 15 Medicare action produces boundary ambiguity/cross-program context; 2026 action produces no contemporaneous match and one later exhibit. Exact unmapped descriptions are uninterpretable; February 29 converts to March 1; 9999-12-31 conversion overflows visibly; sentinel dates remain unknown. Scope and reference policy hashes are preserved, and malformed metadata, locators, revision/policy reuse and row-budget overflow are rejected.

Focused plus predecessor normalization: 76 passed, reference module branch-aware coverage 97.69% (adapters 97%, temporal 98%). Full Python: 601 passed at 92.22% branch-aware coverage. Initial missing interface and later behavioral RED assertions were observed before GREEN verification.

## Rulings I made

1. Reuse the clean dedicated checkout from updated main after Epic 11 merged. Cost: concurrent branch work needs a separate checkout.
2. Use exact reviewed synthetic mappings for acceptance and keep live HHS interpretation blocked. Cost: live semantic activation needs actual reviewed methodology; no strings are guessed.
