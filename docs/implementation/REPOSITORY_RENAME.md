# Fraud Buster repository naming

Implemented on `fix/rename` on October 4, 2026. The GitHub repository is [tauliang/fraud-buster](https://github.com/tauliang/fraud-buster), and the checkout remote uses that URL.

The Python distribution and CLI are `fraud-buster`; source imports, wheel assets and dbt profiles use `fraud_buster`. Application environment variables use `FRAUD_BUSTER_`. UI branding, browser session events, Docker projects/images/users/paths, CI settings, lockfile metadata, scripts, tests and documentation use the new names. `HHS_DATA_ROOT` still selects external raw data.

Existing environment files and operator scripts must adopt the new configuration and package names. The local Compose project `fraud-buster-local` creates separate named volumes; existing deployments, volumes, credentials and external raw files were not changed or deleted. Moving an existing catalog/evidence store requires the documented isolated backup/restore process, not merely changing a Compose project name.

## Local verification

| Check | Result |
|---|---|
| Full Python suite with branch coverage | 861 passed, 5 opt-in Docker tests skipped, 3 existing dependency warnings; 92.07% coverage |
| UI tests and coverage gates | 83 passed; 96.80% statements, 93.48% branches |
| Production UI build | Passed; existing large-chunk advisory |
| Existing PostgreSQL/API browser suite | 8 passed |
| Actual Docker Desktop lifecycle suite | 5 passed in 124.39 seconds, including both compiled-browser workflows, persistence and worker recovery |
| Locked Python installation | `uv sync --locked` passed; separately locked model dependencies restored for the full test run |
| Distribution and command | Wheel build passed; renamed package, dbt assets and model lock present; `fraud-buster --help` passed |
| Reference scan and diff validation | No previous branding remains in tracked text files or wheel paths; `git diff --check` passed |

Docker lifecycle tests used an isolated generated project and removed only its own volumes. The prior running deployment was left intact. Native Linux CI is a separate platform check; these results establish local verification.
