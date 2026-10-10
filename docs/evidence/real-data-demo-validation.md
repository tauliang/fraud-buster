# Real HHS demo validation

The real-data implementation is on `demo2`. The final analyst/API pipeline used commit `3af2d7c`; it published a fresh snapshot with the production local application and worker against isolated native PostgreSQL. The default fictional store and source downloads were preserved.

## Measured source and cohort results

All four original files passed full SHA-256, byte-count and row-count verification against `hhs-source-manifest.json`: 325,508,388 source rows in total. The HCPCS parent SHA-256 is `f646d426126638dd0177cb14a86bfe7d7e9ed6b081a3e1c270bfe5070fb3fb94`.

The checked-in profile screened 4,096 billing-NPI/HCPCS pairs and 92,927 original cells for March–November 2024. It retained 227 unchanged cells for four triggered pairs and four evaluable unflagged controls. Publication produced four R001 count-growth leads. The quality/evaluation view enumerated 72 provider/procedure/end-month units, of which 64 were not evaluable because the nine-month projection does not supply earlier baseline history. Missing observations were never replaced with zeros.

The profile is deliberately signal-enriched following exploratory screening. These counts demonstrate investigation behavior; they are not population-wide fraud estimates, confirmed fraud or estimated losses. Amounts, product semantics and cross-program eligibility are unqualified.

## Application acceptance

The real-data Playwright test passed the complete analyst workflow: real-data sign-in and inventory, lead inspection, original-cell preview, automatically executed contributing-row query, case creation, notes and evidence requests, independent second-review approval, pinned export and verified download. It asserts that the export contains the full publisher hash, projection hash and all 227 origin mappings. No synthetic observation or test endpoint is installed in that application.

The complete Python suite passed 870 tests with 92.07% coverage; five opt-in container lifecycle tests were skipped. The eight existing browser regressions passed separately. The frontend suite passed all 84 tests with 96.68% statement coverage and the production frontend build passed. The publisher-provenance change passed 127 focused real-demo, evidence, catalog and case tests. A separate row-group boundary test passed for original-coordinate mapping. Read-only code review found the export provenance gap, which was fixed and reviewed again without further concrete findings.

## Container limitation

The resolved Compose configuration tests pass, including pinned build identity and read-only source mounts. Container startup could not be verified on this machine: Docker Desktop could not fork its build process, and the alternate Colima engine could not create runtime threads. An unrelated Docker Desktop AuthScope gateway reported roughly 49,000 processes. No unrelated service was stopped or restarted. Native acceptance verifies application behavior; it does not establish successful container deployment.

See `docs/runbooks/real-data-demo.md` for the persistent Compose launcher, source-selection method and optional native acceptance procedure. The native acceptance server uses temporary storage and is not a persistent deployment.
