# Initial review of HHS Open Data

Reviewed October 2, 2026. All four datasets published in the catalog have been downloaded in full as Parquet, matched to the publisher's byte counts and SHA-256 checksums, and profiled. They contain **325,508,388 rows** across different grains, using **3.503 GB** of source data. This is a data-fitness assessment, not a finding of fraud, waste, abuse, or improper payment.

## Inventory

| Dataset | Release | Rows | File size | Integrity |
|---|---|---:|---:|---|
| Revoked Medicare Providers and Suppliers | 2026-03-02 | 7,547 | 0.20 MB | Verified |
| Medicaid Provider Enrollment Segments | 2026-07-24 | 65,970,112 | 195.95 MB | Verified |
| Medicaid Provider Spending by NDC | 2026-07-24 | 21,515,000 | 234.64 MB | Verified |
| Medicaid Provider Spending by HCPCS | 2026-02-09 | 238,015,729 | 3,072.55 MB | Verified |

The spending data covers 84 months, January 2018 through December 2024. Enrollment segments overlap that window but may start earlier. The Medicare revocation snapshot is dated February 14, 2026; its release date is March 2, 2026. These dates are not interchangeable.

## Findings that change the investigation approach

### Drug placeholders dominate raw amounts

All-zero, all-eight, and all-nine NDC strings account for **1,135,167 rows (5.28%)** and **99.8024%** of the arithmetic paid-amount sum. This independently confirms the direction and magnitude of HHS's documentation warning. The categories below are analytical quality buckets; they are not validated drug products.

| NDC quality group | Rows | Share of raw amount sum |
|---|---:|---:|
| all_eight_missing_code | 762,468 | 99.6447% |
| 11_digit_unvalidated_product | 20,351,830 | 0.1972% |
| all_nine_missing_code | 357,599 | 0.1396% |
| all_zero_placeholder | 15,100 | 0.0181% |
| other_format_unvalidated | 28,003 | 0.0004% |

Do not rank providers by the unfiltered NDC amount. First isolate placeholder and unresolved code categories, then validate remaining codes against an appropriate reference. Even after cleaning, these aggregates can include denied claims and managed-care encounters, so they are not net pharmacy reimbursement.

### Extreme values also affect the procedure file

The largest HCPCS cell is **$7,469,333,333,258.64**. Its **62 cells at or above $1 billion** account for **93.29%** of the raw amount sum. The largest NDC cell is **$7,469,443,025,996.30**.

These are observed source-field values, not validated expenditures or estimated losses. The cause has not been established. Obtain source clarification about payment fields, encounter values, sentinel handling, and aggregation before treating monetary rankings as credible. Keep extreme-value reconciliation ahead of economic outlier screening. The HCPCS and NDC populations can overlap and must not be added together.

### Missing identifiers will limit joins

- HCPCS: 7,806,309 rows (3.28%) have blank billing NPIs; 9,107,839 have blank servicing NPIs. Another 57,232 rows have nonblank billing values that fail the ten-digit format check or are all zero.
- NDC: 580,607 rows have blank billing NPIs; 14,168,195 (65.85%) have blank prescribing NPIs. There are 1,916 nonblank malformed or zero billing identifiers.
- Enrollment: 14,680,758 rows (22.25%) have blank NPIs, 690,759 have nonnumeric nonblank NPIs, and 92 have all-zero NPIs.

These are row-level coverage measures, not counts of distinct providers or proof of improper enrollment. Check digits, role-specific reference matches, and historical identity reconciliation remain to be done.

### Enrollment dates and status need interpretation

There are 18 segments with an end date before the start date and 1,960,640 with a start of 1900-01-01 or 1970-01-01. The minimum start is 0001-01-01, an additional date-validity concern. There are 18,849,576 open-ended segments. All of these should be handled explicitly in interval checks.

Status descriptions include active, encounter-only, active-do-not-pay, pending, denied, and terminated categories. Presence of an enrollment segment is not by itself evidence of payable status. The public file omits the underlying provider-state key; repeated visible segments do not necessarily represent erroneous duplicates.

### Revocation rows are not unique providers or complete history

The 7,547 rows represent 7,465 distinct enrollment IDs and 6,451 nonblank NPIs; 114 rows have blank NPIs. **1,738 rows have revocation effective dates after the spending window ends.** An undated NPI match would wrongly mix later actions with earlier activity. Some NPIs also have multiple enrollment records.

A Medicare revocation does not, on its own, establish that a Medicaid payment in these files was improper. Verify action dates, applicable enrollment and program rules, appeals, and reinstatement history. Treat boundary months and incomplete history as unresolved.

## Checks completed and checks outstanding

Completed across the full files: byte sizes and SHA-256, expected column names, row counts, spending month ranges, missing and malformed identifiers as specified above, missing or nonfinite amounts, negative and zero amounts, release suppression thresholds, beneficiaries-versus-line-count consistency, drug placeholder categories, enrollment interval diagnostics, and revocation timing summaries.

Both spending files contain all 84 expected months and no detected rows below the documented 12-line or 12-beneficiary release thresholds. The checks found no missing count fields, beneficiary counts exceeding line counts, nonfinite paid values, or invalid/out-of-window spending month strings. This establishes internal consistency for those checks only; it does not validate the underlying claims or payment values.

HCPCS has 9,212 negative and 37,405,035 zero-amount cells; NDC has 468 negative and 5,374,654 zero-amount cells. Retain source values and reconcile any model exclusions.

Not yet completed: duplicate spending-grain checks, NPI check-digit and registry validation, historical reference enrichment, authoritative state assignment, payment-field reconciliation, enrollment/claims joins, provider anomaly screening, clinical validation, or adjudication of any candidate. No individual provider has been classified as fraudulent.

## Reproduction and evidence

- `sources/manifest.json`: source URLs, versions, expected and observed hashes, file sizes, and verification timestamps.
- `sources/*.catalog.json`, `*.schema.json`, and `*.documentation.txt`: saved publisher metadata and methodology.
- `derived/profiles.json`: full-file results; `derived/*_profile.json`: results by dataset.
- `derived/ndc_quality_groups.csv`, `payment_magnitude.csv`, `*_monthly.csv`, and enrollment count tables: reviewable aggregates.
- `scripts/profile_data.py` and `queries/`: calculation definitions. Paid-value totals are computed after casting each source cell to decimal cents for reproducibility; raw double fields remain unchanged. Percentages and initial group labels are descriptive, not adjudications.

For proposed investigative work, see [the investigation plan](INVESTIGATION_PLAN.md). The first next step is source-payment reconciliation and a validated cohort, not a largest-spender list.
