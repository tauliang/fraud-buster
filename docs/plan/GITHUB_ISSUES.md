# GitHub implementation backlog

Created from the 18 numbered [iteration plans](README.md). The index and shared execution contract are supporting documents, not additional iterations.

The backlog contains **18 epics and 36 stories**, with native GitHub sub-issue links and **67 native blocked-by relationships** verified after creation. Issue bodies include pinned plan/design references, deliverables, files/interfaces, fixture assertions, verification commands and completion criteria. Labels distinguish `epic`, `story`, `iteration-plan` and `conditional-extension`.

## Epic and story index

| Iteration | Epic | Child stories | Epic blocked by |
|---|---|---|---|
| 01 | [#1 — Project foundation and contract types](https://github.com/tauliang/fiscal-sentry/issues/1) | [01.1 #2](https://github.com/tauliang/fiscal-sentry/issues/2), [01.2 #3](https://github.com/tauliang/fiscal-sentry/issues/3) | None |
| 02 | [#4 — Operational catalog and artifact storage](https://github.com/tauliang/fiscal-sentry/issues/4) | [02.1 #5](https://github.com/tauliang/fiscal-sentry/issues/5), [02.2 #6](https://github.com/tauliang/fiscal-sentry/issues/6) | [#1](https://github.com/tauliang/fiscal-sentry/issues/1) |
| 03 | [#7 — Verified source registration and downloads](https://github.com/tauliang/fiscal-sentry/issues/7) | [03.1 #8](https://github.com/tauliang/fiscal-sentry/issues/8), [03.2 #9](https://github.com/tauliang/fiscal-sentry/issues/9) | [#4](https://github.com/tauliang/fiscal-sentry/issues/4) |
| 04 | [#10 — Physical row lineage and typed facts](https://github.com/tauliang/fiscal-sentry/issues/10) | [04.1 #11](https://github.com/tauliang/fiscal-sentry/issues/11), [04.2 #12](https://github.com/tauliang/fiscal-sentry/issues/12) | [#7](https://github.com/tauliang/fiscal-sentry/issues/7) |
| 05 | [#13 — Quality ledger and capability eligibility](https://github.com/tauliang/fiscal-sentry/issues/13) | [05.1 #14](https://github.com/tauliang/fiscal-sentry/issues/14), [05.2 #15](https://github.com/tauliang/fiscal-sentry/issues/15) | [#10](https://github.com/tauliang/fiscal-sentry/issues/10) |
| 06 | [#16 — Count features and batch asset execution](https://github.com/tauliang/fiscal-sentry/issues/16) | [06.1 #17](https://github.com/tauliang/fiscal-sentry/issues/17), [06.2 #18](https://github.com/tauliang/fiscal-sentry/issues/18) | [#13](https://github.com/tauliang/fiscal-sentry/issues/13) |
| 07 | [#19 — R001 rule registry and exact evaluation](https://github.com/tauliang/fiscal-sentry/issues/19) | [07.1 #20](https://github.com/tauliang/fiscal-sentry/issues/20), [07.2 #21](https://github.com/tauliang/fiscal-sentry/issues/21) | [#16](https://github.com/tauliang/fiscal-sentry/issues/16) |
| 08 | [#22 — Evidence bundles and atomic publication](https://github.com/tauliang/fiscal-sentry/issues/22) | [08.1 #23](https://github.com/tauliang/fiscal-sentry/issues/23), [08.2 #24](https://github.com/tauliang/fiscal-sentry/issues/24) | [#19](https://github.com/tauliang/fiscal-sentry/issues/19) |
| 09 | [#25 — Authorized APIs and durable asynchronous jobs](https://github.com/tauliang/fiscal-sentry/issues/25) | [09.1 #26](https://github.com/tauliang/fiscal-sentry/issues/26), [09.2 #27](https://github.com/tauliang/fiscal-sentry/issues/27) | [#22](https://github.com/tauliang/fiscal-sentry/issues/22) |
| 10 | [#28 — Case review transactions and frozen exports](https://github.com/tauliang/fiscal-sentry/issues/28) | [10.1 #29](https://github.com/tauliang/fiscal-sentry/issues/29), [10.2 #30](https://github.com/tauliang/fiscal-sentry/issues/30) | [#25](https://github.com/tauliang/fiscal-sentry/issues/25) |
| 11 | [#31 — Analyst workspace and first complete workflow](https://github.com/tauliang/fiscal-sentry/issues/31) | [11.1 #32](https://github.com/tauliang/fiscal-sentry/issues/32), [11.2 #33](https://github.com/tauliang/fiscal-sentry/issues/33) | [#28](https://github.com/tauliang/fiscal-sentry/issues/28) |
| 12 | [#34 — Reference observations and R002 status context](https://github.com/tauliang/fiscal-sentry/issues/34) | [12.1 #35](https://github.com/tauliang/fiscal-sentry/issues/35), [12.2 #36](https://github.com/tauliang/fiscal-sentry/issues/36) | [#31](https://github.com/tauliang/fiscal-sentry/issues/31) |
| 13 | [#37 — Qualified product relationships and bounded graphs](https://github.com/tauliang/fiscal-sentry/issues/37) | [13.1 #38](https://github.com/tauliang/fiscal-sentry/issues/38), [13.2 #39](https://github.com/tauliang/fiscal-sentry/issues/39) | [#34](https://github.com/tauliang/fiscal-sentry/issues/34) |
| 14 | [#40 — Dependency invalidation, backfills and recovery](https://github.com/tauliang/fiscal-sentry/issues/40) | [14.1 #41](https://github.com/tauliang/fiscal-sentry/issues/41), [14.2 #42](https://github.com/tauliang/fiscal-sentry/issues/42) | [#37](https://github.com/tauliang/fiscal-sentry/issues/37) |
| 15 | [#43 — Deployment, restoration and evaluated pilot](https://github.com/tauliang/fiscal-sentry/issues/43) | [15.1 #44](https://github.com/tauliang/fiscal-sentry/issues/44), [15.2 #45](https://github.com/tauliang/fiscal-sentry/issues/45) | [#40](https://github.com/tauliang/fiscal-sentry/issues/40) |
| 16 | [#46 — Conditional monetary cohorts](https://github.com/tauliang/fiscal-sentry/issues/46) | [16.1 #47](https://github.com/tauliang/fiscal-sentry/issues/47), [16.2 #48](https://github.com/tauliang/fiscal-sentry/issues/48) | [#43](https://github.com/tauliang/fiscal-sentry/issues/43) |
| 17 | [#49 — Conditional anomaly model experiments](https://github.com/tauliang/fiscal-sentry/issues/49) | [17.1 #50](https://github.com/tauliang/fiscal-sentry/issues/50), [17.2 #51](https://github.com/tauliang/fiscal-sentry/issues/51) | [#43](https://github.com/tauliang/fiscal-sentry/issues/43) |
| 18 | [#52 — Conditional enriched entity linkage](https://github.com/tauliang/fiscal-sentry/issues/52) | [18.1 #53](https://github.com/tauliang/fiscal-sentry/issues/53), [18.2 #54](https://github.com/tauliang/fiscal-sentry/issues/54) | [#43](https://github.com/tauliang/fiscal-sentry/issues/43) |

## Dependency rules

- Iteration 01 starts the work. Each of iterations 02–15 depends on completion of the preceding epic.
- Iterations 16–18 each depend on the qualified pilot epic for iteration 15. They do not depend on each other.
- Every story in a dependent iteration is also blocked by its prerequisite epic, so the gate is visible on the story itself.
- The second story depends on the first story in its iteration when it consumes that deliverable. Iterations 02 (catalog/storage) and 14 (invalidation/reconciliation) have independent stories and therefore no artificial internal dependency.
- Parent/child structure tracks scope; a parent epic is not marked blocked by its own stories. Close an epic after its child stories and iteration exit criteria are accepted.

Monetary, model and linkage activation prerequisites are written as explicit external gates on the relevant epics and stories. A missing external input is not represented as an invented issue dependency. Implementing a tested blocked-state path does not qualify the live capability.

## Tracking completion

Record implementation commits and actual verification evidence in each story. Check the epic exit gate and update the iteration ledger before closing the epic. GitHub blocked-by links communicate dependencies; they are not an automatic deployment or test enforcement mechanism. Issue closure alone does not replace evidence of acceptance.

No implementation work, assignment, due dates or external referrals were started by creating this backlog.
