# OIG Deep Dive acceptance record

[Replay instructions](../../oig.md) · [Historical receipt](receipt.json) · [Evidence handling](../../oig-receipts.md) · [Epic 155](https://github.com/tauliang/fraud-buster/issues/155)

## What the replay established

The four HHS releases contained 325,508,388 rows. The separate October 20, 2026 OIG snapshot contained 84,093 records. The screen found 8,924 structurally usable intervals and held three for verification. An interval is not necessarily a distinct provider. Historical analysis used a December 29, 2026 cutoff.

Six identifiers matched in the billing field and eight in the servicing field. Three appeared in both. The 455 billing and 233 servicing links share 115 physical rows. Counting each once gives **573 rows and 108,151 published lines**, including 6,697 preliminary lines. A separate 13 partial-month rows carried 1,524 lines. The product screen excluded three placeholder drug rows with 2,972 lines and missing prescribers. None of the 11 subjects had qualifying post-action product rows.

| View | Leads | Original rows | Published lines |
| --- | ---: | ---: | ---: |
| Complete post-action months | 11 | 573 | 108,151 |
| Positive reported total before 2024 | 9 | 301 | 95,985 |
| Listed biller, after three complete months, at least 20 beneficiaries and the prior restrictions | 3 | 165 | 80,010 |

The complete set includes 334 positive totals and 239 zeros. The narrow view retains O01, O04 and O06. O03 disappears because all seven months are preliminary. Nothing about that filter resolves the account question. The judgmental selection covers 112 original rows, including all 21 for O06, all seven for O03, ten for O01 and 34 for O04. There is no basis for extrapolating losses.

## Which question to investigate

| Masked lead | Evidence to test | What could change the interpretation |
| --- | --- | --- |
| O06 | 16 of 21 dental rows doubled exactly. The 697 matched peers had at most two each. | A smaller panel also doubled. Reconstruct the publication join and compare original lines, reversals and settlements. |
| O03 | Status 72 and the listing share a start date. Seven T1019 rows report 3,348 lines with no servicing ID. | The dates can reflect one update. Use was close to 114 peers. Verify the final release, account mapping, worker, authorization and remittance. |
| O01 | 74,955 transport lines over 31 months, then no visible return. | Closure, a broker change or suppression can explain an exit. Obtain dispatch logs. |
| O04 | 43 billing months include 13 months with an individual credential conflict. | Active facility and encounter-only records may describe other roles. Check credential and account history. |
| O02 | 34 servicing months continue across a code change. | 34 of 36 identifiers in the new panel appeared in the older one. Test a facility-wide crosswalk change. |
| O05 | Reciprocal relationships and paired lab counts warrant review. | One specimen may explain both records. Verify accession numbers and billing agreements. |
| O07 | Short post-action tail with a continuing biller. | Test delayed submissions or a carried-forward worker ID. |
| O08 | Missing servicing roles obscure the observed relationship. | Check who collected and transported the specimen before assigning responsibility. |
| O09 | Two post-action rows have 36 lines and zero reported dollars. | Encounter-only reporting is possible. The 400 earlier drug lines followed a Medicare action and remain separate. |
| O10 | A single visible month limits comparisons. | Check whether medication and procedure lines belong to the same encounter. |
| O11 | An active segment ended on the listing date and a later row has 14 lines. | One row cannot establish who delivered care. Verify ordering, rendering and credential history. |

## Acceptance evidence

The following checks ran locally for each story before its push. Percentages combine statements and branches for the selected Python modules. Tests overlap. The [independent verifier](../../../../src/fraud_buster/oig/verification.py) also checks historical controls and compares row, locator and growth digests with independently retained baselines.

| Criterion | Story | Evidence | Focused coverage |
| --- | --- | --- | ---: |
| AC01 | [#156](https://github.com/tauliang/fraud-buster/issues/156) | [Integrity, cancellation and resume](../../../../tests/oig/test_release.py) | 96.99% |
| AC02 | [#157](https://github.com/tauliang/fraud-buster/issues/157) | [Original rows, waiver holds and boundaries](../../../../tests/oig/test_screen.py) | 100% |
| AC03 | [#158](https://github.com/tauliang/fraud-buster/issues/158) | [Migration, concurrency, scope and opinions](../../../../tests/integration/oig/test_origin.py) | 100% |
| AC04 | [#159](https://github.com/tauliang/fraud-buster/issues/159) | [Dated administrative evidence](../../../../tests/oig/test_administrative.py) | 95.40% |
| AC05 | [#160](https://github.com/tauliang/fraud-buster/issues/160) | [Dental comparisons](../../../../tests/oig/test_dental.py) | 100% |
| AC06 | [#161](https://github.com/tauliang/fraud-buster/issues/161) | [Account attribution and peer denominators](../../../../tests/oig/test_homecare.py) | 100% |
| AC07 | [#162](https://github.com/tauliang/fraud-buster/issues/162) | [Visibility and continuity](../../../../tests/oig/test_continuity.py) | 100% |
| AC08 | [#163](https://github.com/tauliang/fraud-buster/issues/163) | [Counterparties and controls](../../../../tests/oig/test_network.py) | 95.21% |
| AC09 | [#164](https://github.com/tauliang/fraud-buster/issues/164) | [Versioned evidence and priorities](../../../../tests/integration/oig/test_packet.py) | 95.15% |
| AC10 | [#165](https://github.com/tauliang/fraud-buster/issues/165) | [Source selection](../../../../tests/oig/test_oig_requests.py) and [draft retries](../../../../tests/integration/oig/test_drafts.py) | 93.96% |
| AC11 | [#166](https://github.com/tauliang/fraud-buster/issues/166) | [Protected synthetic corrections](../../../../tests/integration/oig/test_adjudication.py) | 95.14% |
| AC12 | [#167](https://github.com/tauliang/fraud-buster/issues/167) | [API](../../../../tests/integration/oig/test_oig_workspace.py), [receipts](../../../../tests/integration/oig/test_oig_receipt_api.py) and [browser handoff](../../../../web/e2e/oig.spec.ts) | 95.80% |
| AC13 | [#168](https://github.com/tauliang/fraud-buster/issues/168) | [Recovery and isolation](../../../../tests/oig/test_replay_oig.py) and [drift](../../../../tests/oig/test_verification.py) | 95.57% |
| AC14 | [#169](https://github.com/tauliang/fraud-buster/issues/169) | [UI recording](README.md), [caption and media tests](../../../../tests/oig/test_oig_demo.py) | 97.50% |

## Historical acceptance

The one-command run took 320.34 seconds. Peak resident memory for its Python process was 5.57 GB. Two clean runs and one interrupted run produced the same evidence digest. An independent physical scan had zero row differences. Recomputing the separate growth rule reproduced 80,844 keys and their threshold inputs. Two concurrent publishers created 11 cases, reused all 11, and left 11 unsent drafts. Revoked scope blocked preparation. Across the 11 cases, 47 checks completed and 19 did not apply.

These checks demonstrate reproducibility on the pinned editions. They do not measure detection precision, confirmed fraud, dollars recovered or completed human review. Current exclusion and enrollment snapshots cannot reconstruct every historical change. The use of protected evidence is tested with synthetic cases only.

## Local regression and recording checks

- The two Python suites passed 1,829 core and 336 analytics tests with 93.94% combined statement and branch coverage. Six opt-in checks were excluded from those totals. The original 97530/97110 publisher replay passed separately against the approved Parquet release. All five Docker Compose lifecycle tests also passed separately, including both compiled browser journeys.
- The final OIG suite passed 158 tests with 96.13% combined coverage. Some tests also appear in the core run. The rows above list focused coverage at each push.
- The TypeScript and Vite production build passed. All 283 browser component tests passed with 98.63% line and 95.20% branch coverage. Oig.tsx reached 96.19% line coverage and 87.50% branch coverage. All 21 Playwright tests passed, including desktop and narrow-width handoffs.
- The real replay UI showed 84 months per lead across all 11 open cases. The investigator accepted the O03 assignment in disposable storage. No request was sent. A separate synthetic test checked version conflicts, revoked authority and the masked export.
- The 1920 × 1080 H.264 recording has AAC narration, 11 chapters and 55 English caption cues. Decoding and audio level checks passed. Embedded caption text and timings matched the separate WebVTT. Visual review and OCR covered 101 distinct source frames. No provider identifiers, local paths or credentials were observed.
