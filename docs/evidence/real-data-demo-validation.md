# Real HHS demo validation

The [five-minute review](../demo/README.md) used the [real HHS screening profile](../../config/demo/real-hhs.json). The [launcher](../../scripts/run-real-demo.sh) mounted the source directory read-only and used an isolated PostgreSQL database and artifact volumes. The API, worker and web endpoint reached healthy status.

## Measured source and cohort results

The launcher verified all four files against the [publisher checksums and byte sizes](hhs-source-manifest.json) and [expected row counts](../../src/fraud_buster/operations/qualification.py). Together the files contained 325,508,388 rows. Only the Medicaid procedure file (HCPCS) supplied counts for this screen.

The screen examined 4,096 billing identifier and procedure pairs covering 92,927 original rows from March through November 2024. It retained 227 rows for four flagged pairs and four unflagged controls. Only the four flagged pairs appeared in the lead queue. Of 72 possible monthly evaluations, 64 lacked enough prior history. Missing observations stayed unknown.

The profile deliberately selects examples after exploratory screening. The preliminary 2024 counts cannot establish fraud, prevalence or loss. Payment amounts, drug codes and eligibility across programs remain unverified.

## Reproducing the G0463 review

Start the [four-file demo](../runbooks/real-data-demo.md#start) from a clean checkout. For a fresh run, the local report records the checkout's Git commit and the extracted file's SHA-256 digest. At the [default configuration endpoint](http://127.0.0.1:8181/v1/demo/config), compare each entry in `real_data.sources` with the manifest and row counts above. Check `real_data.screening`, `real_data.cohort_rows` and `real_data.signals` against the recorded totals.

For the masked billing account and G0463, sum `TOTAL_CLAIM_LINES` by service month across the 142 contributing publisher rows. A separate calculation reproduced the [nine published counts](../demo/README.md#reproduce-the-count-check) and the March–August median of 368 lines.

The analyst opened the 100-row preview and requested all 142 contributors. The case history recorded creation, a note, triage, review, a draft evidence request, submission for second review and readiness approval by a separate simulated reviewer. The downloaded version 7 export matched the projection digest, identified all four source files and included publisher coordinates for all 227 cohort rows. The request remained unsent.

## Local acceptance

The standard Python suites passed 2,201 tests with 94.60% combined coverage including branches. Two additional packaging tests verified the narrated video, captions, transcript and chapters. The six opt-in checks passed separately, including the historical publisher replay and five Docker lifecycle checks. The web build passed, as did 288 frontend tests with 98.64% line coverage and 21 standard browser tests.

The [browser test](../../web/e2e/real-compose.spec.ts) passed repeatedly against the isolated Docker application. It opens the first available lead, which may differ from G0463, creates a case and verifies the export. With the demo running, web dependencies and Chromium installed, run from the repository root.

```sh
cd web
FRAUD_BUSTER_REAL_URL=http://127.0.0.1:8181 npx playwright test --config playwright.real.config.ts
```

Both sign-ins simulate local users. No independent investigation or external adjudication took place.
