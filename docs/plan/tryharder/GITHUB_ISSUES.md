# Tryharder GitHub epic and stories

Parent: [#77 — Identify corroborated potential-fraud cases and clusters in real HHS data](https://github.com/tauliang/fraud-buster/issues/77).

The 12 core iterations are native GitHub sub-issues. Blocked-by relationships below are also recorded natively; textual links are a readable roadmap, not a substitute for those relationships. Plans are pinned to commit `abfc737` in the story bodies.

| Iteration | Story | Blocked by |
|---|---|---|
| 1 | [#78 — Define investigation protocols and manifests](https://github.com/tauliang/fraud-buster/issues/78) | None |
| 2 | [#79 — Qualify the full HCPCS population out of core](https://github.com/tauliang/fraud-buster/issues/79) | [#78](https://github.com/tauliang/fraud-buster/issues/78) |
| 3 | [#80 — Qualify dated identities, exclusions and case references](https://github.com/tauliang/fraud-buster/issues/80) | [#78](https://github.com/tauliang/fraud-buster/issues/78) |
| 4 | [#81 — Build count hypotheses, features and provider-role edges](https://github.com/tauliang/fraud-buster/issues/81) | [#79](https://github.com/tauliang/fraud-buster/issues/79), [#80](https://github.com/tauliang/fraud-buster/issues/80) |
| 5 | [#82 — Train and score qualified live anomaly models](https://github.com/tauliang/fraud-buster/issues/82) | [#81](https://github.com/tauliang/fraud-buster/issues/81) |
| 6 | [#83 — Build descriptive provider-similarity clusters](https://github.com/tauliang/fraud-buster/issues/83) | [#82](https://github.com/tauliang/fraud-buster/issues/82) |
| 7 | [#84 — Discover observed relationship communities and test stability](https://github.com/tauliang/fraud-buster/issues/84) | [#81](https://github.com/tauliang/fraud-buster/issues/81), [#82](https://github.com/tauliang/fraud-buster/issues/82) |
| 8 | [#85 — Assess cluster concerns using independent corroboration](https://github.com/tauliang/fraud-buster/issues/85) | [#80](https://github.com/tauliang/fraud-buster/issues/80), [#83](https://github.com/tauliang/fraud-buster/issues/83), [#84](https://github.com/tauliang/fraud-buster/issues/84) |
| 9 | [#86 — Evaluate models against a frozen investigation benchmark](https://github.com/tauliang/fraud-buster/issues/86) | [#81](https://github.com/tauliang/fraud-buster/issues/81), [#82](https://github.com/tauliang/fraud-buster/issues/82), [#85](https://github.com/tauliang/fraud-buster/issues/85) |
| 10 | [#87 — Publish immutable cluster evidence and retain provenance](https://github.com/tauliang/fraud-buster/issues/87) | [#85](https://github.com/tauliang/fraud-buster/issues/85), [#86](https://github.com/tauliang/fraud-buster/issues/86) |
| 11 | [#88 — Deliver the authorized cluster workspace and case workflow](https://github.com/tauliang/fraud-buster/issues/88) | [#87](https://github.com/tauliang/fraud-buster/issues/87) |
| 12 | [#89 — Run the real-data campaign and deliver investigated findings](https://github.com/tauliang/fraud-buster/issues/89) | [#78](https://github.com/tauliang/fraud-buster/issues/78), [#79](https://github.com/tauliang/fraud-buster/issues/79), [#80](https://github.com/tauliang/fraud-buster/issues/80), [#81](https://github.com/tauliang/fraud-buster/issues/81), [#82](https://github.com/tauliang/fraud-buster/issues/82), [#83](https://github.com/tauliang/fraud-buster/issues/83), [#84](https://github.com/tauliang/fraud-buster/issues/84), [#85](https://github.com/tauliang/fraud-buster/issues/85), [#86](https://github.com/tauliang/fraud-buster/issues/86), [#87](https://github.com/tauliang/fraud-buster/issues/87), [#88](https://github.com/tauliang/fraud-buster/issues/88) |

Iteration 13 is a conditional supervised-ranking follow-up, outside the 12 core stories and not a blocker for #77. Its label-readiness and evaluation requirements remain in [the plan](04_SUPERVISED_RANKING.md).

Closing software stories does not establish fraud or satisfy the epic automatically. Preserve the original potential-fraud evidence criteria and record individual-lead and cluster outcomes separately. If evidence is inconclusive, report it and keep the identification goal unmet.
