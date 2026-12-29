# Which episodes disappear?

Start with the [verified replay](THRESHOLDS.md). The comparison uses the same source, rule and eligible observations. It never persists a new live threshold.

```sh
python -m fraud_buster.playbook.comparison --root "$FS_CAMPAIGN_ROOT"
```

For interactive review set `FRAUD_BUSTER_THRESHOLD_ROOT` to that read-only campaign directory on the API server before startup. Without it the comparison stays disabled. The first permitted request verifies the archive and builds all three comparisons. Each process keeps that snapshot until restart. Use a separate analysis instance or pre-load `services["threshold_comparison"] = load_reports(root)` at startup for large archives.

Sign in with read access to the hcpcs / Medicaid / billing / threshold-evaluation scope. Select **Runs → Compare thresholds**, choose 5×, 6× or 8× and select **Run comparison**. Use exact service codes and inclusive start and end months. Every filter, including [servicing ID history](ATTRIBUTION_UI.md), refers to the original episode's first window end. A split belongs to its parent even when later pieces cross a year. Unknown history stays separate. Counts include the full selected runs. Distinct billers are recomputed across the selection and cannot be summed across groups.

**Inspect episodes** shows original and surviving end months and evidence references, 20 parents at a time. **Download aggregate JSON** rechecks access and omits episode, observation and provider identifiers. The read-only endpoint `GET /v1/threshold-comparison` accepts cutoff, code, start, end, coverage and category. Supplying a positive page requests protected details. Both paths require the same scope and at least 11 distinct original billers in the selected cohort. This additional disclosure limit applies to the cohort, not to each outcome count. Published cells retain source suppression. Keep the analysis scope away from first-pass reviewers.

## Verified release

For January 2018 through December 2023, the replay starts with 73,466 windows, 37,694 episodes and 16,324 distinct billers. It excludes 7,378 preliminary windows. The release date is February 9, 2026. The output includes the source digest and both configuration hashes.

| Cutoff | Lost | Retained | Shorter among retained | Split parents | Surviving pieces of splits | Resulting episodes |
|---|---:|---:|---:|---:|---:|---:|
| 5× | 13,612 | 23,997 | 7,558 | 85 | 170 | 24,167 |
| 6× | 21,167 | 16,474 | 7,668 | 53 | 106 | 16,580 |
| 8× | 28,628 | 9,048 | 5,308 | 18 | 36 | 9,084 |

Each original has zero, one or multiple surviving runs. Add retained and split pieces to obtain resulting episodes. Volume alone says nothing about missed concerns or investigator time. The separate offline `rate` helper counts eligible **windows** in an exact service code and period for aggregate trials. It never uses episodes as the denominator.

The local comparison and replay suite passed 17 tests with 95.81% branch-aware coverage for the comparison modules. The web build and 174 web tests passed with 94.46% branch coverage. Fixtures include a three-way split, missing history and revoked access.
