# Local verification for epic #137

Each row records the focused Python test gate before the corresponding push. Coverage combines statements and branches in the selected story modules. Web coverage uses the affected React components and the repository’s per-file thresholds. Rows overlap, so counts cannot be added together.

| Story | Commit | Python tests passed | Python coverage | UI branch coverage |
| --- | --- | ---: | ---: | ---: |
| [#138](https://github.com/tauliang/fraud-buster/issues/138) | e0b574f | 3 | 93.29% | Backend only |
| [#139](https://github.com/tauliang/fraud-buster/issues/139) | 79d2e20 | 5 | 89.74% | Backend only |
| [#140](https://github.com/tauliang/fraud-buster/issues/140) | e628622 | 12 | 92.46% | 95.83% |
| [#141](https://github.com/tauliang/fraud-buster/issues/141) | 7cc0840 | 9 | 96.33% | 90% |
| [#142](https://github.com/tauliang/fraud-buster/issues/142) | 10be4de | 7 | 90.07% | 96.77% |
| [#143](https://github.com/tauliang/fraud-buster/issues/143) | dfac9eb | 11 | 94.81% | 93.61% |
| [#144](https://github.com/tauliang/fraud-buster/issues/144) | 9897157 | 3 | 89.29% | 89.28% |
| [#145](https://github.com/tauliang/fraud-buster/issues/145) | e8cbde3 | 11 | 93.62% | 96.55% |
| [#146](https://github.com/tauliang/fraud-buster/issues/146) | 94a84e1 | 8 | 94.58% | Backend only |
| [#147](https://github.com/tauliang/fraud-buster/issues/147) | 92ae5e5 | 7 | 92.55% | 96.96% |
| [#148](https://github.com/tauliang/fraud-buster/issues/148) | 44671e1 | 60 | 96.05% | 90.62% |
| [#149](https://github.com/tauliang/fraud-buster/issues/149) | 37e391f | 12 | 92.56% | 87.5% |
| [#150](https://github.com/tauliang/fraud-buster/issues/150) | c8b097b | 13 | 95.32% | 100% |
| [#151](https://github.com/tauliang/fraud-buster/issues/151) | 695d8b6 | 8 | 93.44% | 96.55% |
| [#152](https://github.com/tauliang/fraud-buster/issues/152) | This delivery | 159 | 94.86% | 95.5% |

## Broader regression checks

- The local Python suites passed 1,686 core tests and 321 analytics tests. Combined coverage was 94%. The ordinary run skipped five opt-in Docker Compose lifecycle tests and one publisher replay. The replay passed separately on the mounted HHS release.
- The final focused suite reran the affected modules after the delivery, access and reassessment fixes, including the real publisher replay. Its count is shown in the last row. Across the three Python runs, combined coverage reached 94.60%. Tests exercised 2,559 of 2,655 changed Python statements (96.38%).
- Production TypeScript and Vite build passed. All 280 UI tests passed with 98.93% line coverage and 95.50% branch coverage. All 19 Chromium journeys passed.
- The Docker daemon was unavailable for the five lifecycle tests. Hosted workflow checks require available GitHub Actions billing. These checks are outside the local pass counts.
- The video has H.264 picture, AAC narration and timed English captions. The delivery includes a separate VTT and transcript. The historical receipt matches the previously frozen two-code aggregate.

Run instructions and the breakdown by acceptance criterion are in the [review guide](README.md). No pilot result or financial recovery is certified by these tests.
