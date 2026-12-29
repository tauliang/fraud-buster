# December 10 operations validation

This record covers the existing local Compose lifecycle on `feat/1210`, starting at `03d1acb573715e23f93e44dd933a311021feedc0` (latest remote main plus the investigation branch). Other agents were editing investigation modules concurrently; images were built from the working tree, so this is not a clean committed-tree final regression. It does not qualify full-source pilot performance, shared OIDC/TLS hosting, independent investigator review or native Linux x86_64. This validation package changed no application implementation, container digest, authentication gate or acceptance threshold.

## Runtime and isolation

The host is macOS 26.6.2 arm64. Existing default Colima was stopped before this run and was started with:

```sh
colima start --activate=false --save-config=false --ssh-config=false
```

Docker client is 28.4.0, Compose is 2.39.2-desktop.1, and the daemon is Docker 29.5.2 on Ubuntu 24.04.4 Linux arm64, with 4 CPUs and 8,307,159,040 bytes of RAM. Its configured disk is 100 GiB. Every Docker operation uses `DOCKER_HOST=unix:///Users/tau/.colima/default/docker.sock` with `DOCKER_CONTEXT` removed from that command's environment. The active user context remained `desktop-linux`; Colima automatically registered its own named context without activating it. No profile, image, existing volume or saved Colima configuration was reset or deleted.

Host tests use `.venv/bin/python` 3.12.14 and the bundled Node 24.22.3 at `/Users/tau/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin`. The default host Node 25.6.1 does not satisfy the declared browser engine range. Dependency compatibility passed for 142 installed Python packages using uv 0.12.22 and `UV_CACHE_DIR=/private/tmp/1210-ops-uv-cache`.

The installed Playwright package requires Chromium revision 1243, which was absent from the normal browser cache. The exact pinned headless shell and FFmpeg were installed into a separate temporary cache:

```sh
PATH=/Users/tau/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH \
PLAYWRIGHT_BROWSERS_PATH=/private/tmp/1210-ops-playwright \
node web/node_modules/playwright/cli.js install chromium --only-shell
```

## First lifecycle attempt and DNS diagnosis

The first run collected the five existing opt-in tests and ended with **five shared-setup errors in 23.66 seconds**. Application containers never started. Pulling the exact pinned PostgreSQL image failed because Colima's generated resolver `192.168.5.3:53` timed out resolving `registry-1.docker.io`. This is an observed environment failure, not passing application acceptance and not a skipped test.

Diagnostics isolated the boundary: the host resolved the registry; the guest could establish verified HTTPS to the registry using its resolved address (expected HTTP 401); guest UDP DNS requests to `192.168.5.3` timed out, while the host's configured resolver `172.20.255.1` answered from the guest in 13 ms. No certificate check was disabled. Host Python's independent default CA bundle failed registry verification, while system curl and guest curl verified it; no Python CA change was needed for Docker.

To test the application, the exact original guest `/etc/resolv.conf` was backed up to guest `/tmp/1210-ops-resolv.conf`, then temporarily replaced with the existing host resolver `172.20.255.1`. This changed no saved Colima YAML, Docker daemon configuration, image reference or product file. The exact pinned PostgreSQL image then pulled successfully; its digest remained `sha256:f819dd96de74db3de87d13f0a4fbcdfbdc4f4ca37ed6e0807bf73848170eae3d`. The original resolver was subsequently restored and byte-verified before VM shutdown; restoration details are below.

Colima startup also reported that its guest could not enter the host Documents checkout. The default stack uploads its build context and uses named volumes, so that warning is separate from its execution path. External real-source bind accessibility has not been accepted by this run.

## Lifecycle command and observed result

The test harness creates a random project named `fraud-buster-acceptance-<12 hex digits>` and only removes that project's disposable volumes. Port 18173 was free before startup. The full command is:

```sh
env -u DOCKER_CONTEXT \
DOCKER_HOST=unix:///Users/tau/.colima/default/docker.sock \
PATH=/Users/tau/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:$PATH \
PLAYWRIGHT_BROWSERS_PATH=/private/tmp/1210-ops-playwright \
FRAUD_BUSTER_COMPOSE_ACCEPTANCE=1 FRAUD_BUSTER_ACCEPTANCE_PORT=18173 \
DO_NOT_TRACK=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false \
.venv/bin/python -m pytest tests/integration/deployment/test_lifecycle.py \
  --basetemp=/private/tmp/1210-ops-validation/lifecycle -v -ra
```

The first attempt's output is preserved at `/private/tmp/1210-ops-validation/lifecycle-pytest.log`; its fixture diagnostics are under `/private/tmp/1210-ops-validation/lifecycle/compose-evidence0`. The retry used the same command and port with `--basetemp=/private/tmp/1210-ops-validation/lifecycle-retry`, preserving the failed attempt separately.

**Retry result: all five tests passed in 168.13 seconds (exit 0), with no skips.** The random disposable project was `fraud-buster-acceptance-6924551ab784` on port 18173. Initial `up --build --wait --wait-timeout 300` took **90.771638292 seconds**, including image builds and startup on fresh test volumes after the PostgreSQL image was pulled. This is not a built-images-only readiness or empty-engine cold-build measurement.

| Existing acceptance test | Observed result |
|---|---|
| Real query/export jobs and `down/up` persistence | Passed; pinned cases, completed jobs and export bytes survive recreation |
| Worker interruption and real process crash | Passed; accepted queued work completes after restart and SIGKILL recovery |
| Database outage and migration checksum failure | Passed; readiness/API become unavailable, changed migration is refused and recovery succeeds |
| Denied identities/scopes and no test controls | Passed; unauthenticated, altered persona, unauthorized analysis and foreign job access are denied; test route is absent |
| Compiled browser journey on actual stack | Passed; both browser workflows below completed |

The browser subprocess separately reports **two tests passed in 50.7 seconds**: analyst evidence/automatic queries/independent fictional reviewer/historical verified export (47.4 seconds), and dated status context/bounded product graph/human link review with uncertainty preserved (665 ms). These are fictional application workflow checks, not genuine pilot investigator evaluation. The only browser warning concerns `NO_COLOR` being ignored when `FORCE_COLOR` is set.

Passing stdout is preserved at `/private/tmp/1210-ops-validation/lifecycle-retry-pytest.log`. The passing fixture directory `/private/tmp/1210-ops-validation/lifecycle-retry/compose-evidence0` contains `startup.json`, `browser.log`, `services.json` and `containers.log`; the harness redacts logs. An additional scan found no raw JWT, private-key header or unredacted password-bearing PostgreSQL DSN patterns in the saved JSON/log files. Pinned browser download and PostgreSQL pull logs remain alongside them.

## Cleanup verification

The test harness completed `down --volumes --remove-orphans` for its own random project. Read-only Docker queries then found no remaining acceptance containers and no volumes labeled for `fraud-buster-acceptance-6924551ab784`. Existing non-test images and volumes were retained.

The guest resolver was restored from its preserved original bytes and compared byte-for-byte before deleting only the temporary backup. Its restored SHA-256 is `60e25c55ab5fe86bf68bc1f3035a87d43b7f02e33c4fa904bf952ecc50015bf5`. `colima stop --profile default` then stopped only the default VM started for this validation. The user Docker context remained `desktop-linux`. No product fix was needed.

## Fresh native Linux CI check

Historical tryharder run [39527930031](https://github.com/tauliang/fraud-buster/actions/runs/39527930031) and main run [37221536382](https://github.com/tauliang/fraud-buster/actions/runs/37221536382) show `tests` and `local-compose` jobs failing before any step because account payments failed or spending limits needed increasing. They establish an October scheduling failure, not the status of the new branch. No workflow was rerun during this package.

The fresh push of `feat/1210` commit `948d9d3478538408e70df3b14dbd6a89898184b0` created [run 48583593224](https://github.com/tauliang/fraud-buster/actions/runs/48583593224) on December 10 at 15:41:56 UTC. Both jobs actually started at 15:42 UTC. The [local-compose job](https://github.com/tauliang/fraud-buster/actions/runs/48583593224/job/149283744644) **passed all five real lifecycle tests in 166.36 seconds, with no skips**, and uploaded its evidence successfully. Its downloaded browser log separately records **two compiled-browser tests passed in 52.1 seconds**. Startup on fresh disposable volumes took **82.586809199 seconds**, including image builds; this is not a built-images-only readiness measurement. The project was `fraud-buster-acceptance-c5de1ff5484b`, port 18073.

The job used Ubuntu 24.04 hosted runner image `20261129.29.1` and runner version `2.338.2`. Its log records Linux x86_64 uv/Python and Linux x64 Node runtime downloads, establishing the native Linux platform separately from the earlier macOS arm64 guest. The image's [published software inventory](https://github.com/actions/runner-images/blob/ubuntu24/20261129.29/images/ubuntu/Ubuntu2404-Readme.md) lists Docker Client/Server **28.0.4** and Docker Compose **2.38.2**; these version values come from that exact image inventory rather than an added runtime version command. Python was 3.12.14, uv 0.12.22 and Node 24.19.0.

The [redacted lifecycle artifact](https://github.com/tauliang/fraud-buster/actions/runs/48583593224/artifacts/16423013188) (ID `16423013188`, 9,602 bytes) contains startup, service, container and browser records. A local copy is preserved under `/private/tmp/1210-ops-validation/ci-48583593224-artifacts`; the redacted job log is `/private/tmp/1210-ops-validation/ci-48583593224-local-compose.log`. The observed annotation is an action-runtime deprecation warning: the pinned checkout/upload actions target Node 20 and are automatically run on Node 24. It did not fail this job. The historical billing restriction did not prevent this run from executing.

**The complete run finished successfully for `948d9d3` at 15:54:04 UTC.** Native Linux x86_64 Compose/browser acceptance has executed passing evidence, and the separate [tests job](https://github.com/tauliang/fraud-buster/actions/runs/48583593224/job/149283745244) finished successfully at 15:53:59 UTC. Its final results are:

| Final hosted check | Executed result |
|---|---|
| Locked Python and experimental model dependencies | Installed; dependency compatibility passed |
| Python suite with statement/branch coverage | **1,048 passed, five opt-in Docker tests skipped, 131 warnings in 575.40 seconds; 90.83% total coverage**, above the 80% gate |
| UI coverage | **91 tests across 14 files passed**; 96.38% statements / 93.60% branches; configured per-module 80% gates passed |
| Production browser build | Passed |
| Actual API/PostgreSQL browser workflows | **Nine passed in 28.5 seconds** |
| Separate actual Compose suite | **Five passed in 166.36 seconds**, including its **two compiled-browser tests** |

The five skips in the ordinary Python suite are the opt-in container checks actually executed in the separate passing `local-compose` job; the skips are not counted as platform acceptance. The redacted complete test-job log is preserved at `/private/tmp/1210-ops-validation/ci-48583593224-tests.log`.

While monitoring, run/watch metadata requests briefly returned GitHub HTTP 503/504. Those were status API errors, not executed test failures. A fresh direct run API read confirmed `status=completed`, `conclusion=success` and the exact commit above. This successful software/platform run does not satisfy the independent pilot evidence below.

## Remaining pilot gates

Issues #43/#45 still require the exact full-source publication, overlapping five-user full-pipeline benchmark, publication-bound restore/trigger receipts and genuine independent human reviews. The Linux and macOS fictional lifecycle tests cannot supply that evidence. Production source execution elsewhere on the host is a separate qualification path; this CI run does not claim a full-source Docker production run.
