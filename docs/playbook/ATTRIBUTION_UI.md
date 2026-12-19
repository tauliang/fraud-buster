# Reviewing servicing provider IDs

In **Provider dossiers** or an assigned case, expand **Growth episode**. Each window shows six baseline months followed by three growth months. The table compares released lines carrying a structurally usable servicing provider ID with all released lines in that month. Use **Source** with Enter or Space to inspect the pinned source coordinates, cell count and collection digest. Coordinates start at zero. Overlapping windows may share months.

| What the table shows | What to check |
| --- | --- |
| Zero coverage in all nine observed months | Check the reporting specification in force throughout the period. |
| Full coverage in the baseline and zero throughout growth | Compare dated payer submissions and file conversions at the first growth month. |
| Mixed coverage | Check the monthly counts alongside changes in reporting practice. |
| No released lines | There is no denominator for a percentage. |
| Missing month | The source has no observation. A missing month prevents a new growth window from qualifying. |

The original count rule still determines selection. A missing identifier leaves both the number of providers and the reason for the gap unknown. Even full coverage cannot confirm provider identity, payment or intent.

## Prepare a request

From an open case assigned to you, select **Prepare records request** in the relevant window. The question and records fields are editable. An existing draft stays intact. Enter the owner and decision rationale, then choose **Save request draft** to create the case record. Neither viewing the table nor saving a draft sends anything, changes priority or starts a referral.

The authorized export keeps the same episode, attribution version, counts and monthly evidence available in the dossier. Independent review can withhold selection details. Older dossiers without monthly coverage remain available in their original form. See [Reading a growth episode](EXHIBITS.md) for the operator workflow.

## Verify locally

From `web/`, run `npm run coverage` and `npm run e2e -- e2e/attribution.spec.ts e2e/standalone.spec.ts` with the project’s browser dependencies installed. The test server builds synthetic Parquet sources, exercises both overlapping windows and verifies that an identity outside the authorized scope cannot read the dossier or either export.

The local #105 run passed all 164 web tests and four browser scenarios. The attribution component reached 100% line, branch, function and statement coverage. The production web build passed.
