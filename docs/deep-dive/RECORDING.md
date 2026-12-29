# Record the 97530 walkthrough locally

Run each scenario in its own disposable PostgreSQL cluster. Use the [locked Python, browser and PostgreSQL setup](../playbook/README.md#reproduce-the-checks-without-hhs-data) and the commands below from the checkout root. Ports in these examples use IPv4 loopback. Keep the machine private while the test server runs. Anyone with local access can obtain short-lived exercise tokens. No messages go to outside organizations.

## Synthetic exercises

In a dedicated shell for the API, run the following.

```sh
umask 077
unset FRAUD_BUSTER_TEST_DATABASE_URL FRAUD_BUSTER_DEMO_BUNDLE DEEP_SCENARIO
export PATH="$PWD/.venv/bin:$PATH" PYTHONPATH="$PWD/src"
export DO_NOT_TRACK=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false
export FRAUD_BUSTER_DEMO_PORT=8083
python -m pytest -q -s tests/integration/browser/deep_demo.py
```

For the line-splitting exercise, repeat in another shell with `export DEEP_SCENARIO=split FRAUD_BUSTER_DEMO_PORT=8084` before starting pytest. Both scenarios have an independent copy of the nine-month counts. Receive the first handoff record before its corrected edition. Replaying the corrected mapping restores IDs on all 2,439 lines and leaves the volume question open.

The simulated payer ledgers are **separate small teaching examples**. In the split exercise, monthly lines rise from two to eight while covered units remain at eight. In the default exercise, a replacement, a potential duplicate, a disputed record and missing clinical evidence warrant separate checks. The exercise starts on December 20, 2026 at noon UTC. After recording the initial decision, advance the synthetic clock in increments.

```sh
curl -fsS -X POST http://127.0.0.1:8083/__test__/deep/advance/90
curl -fsS -X POST http://127.0.0.1:8083/__test__/deep/advance/1
```

On day 91 the second claims edition becomes available. Receive it explicitly. It changes a simulated final payment from $80 to $60 and covered units from four to three. Prior records remain tied to the earlier edition. Another 89 days reaches day 180. Clock changes never accept evidence, decide a question or modify the historical server.

## Protected historical check

First complete [authorized intake](SOURCE.md#open-one-case). In that operator process preserve only the verified dossier needed for a separate demonstration. Set `FRAUD_BUSTER_DEMO_BUNDLE` to a new file inside a private directory outside Git.

```python
import json
import os

descriptor = os.open(os.environ["FRAUD_BUSTER_DEMO_BUNDLE"],
                     os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
with os.fdopen(descriptor, "w") as private:
    json.dump(case["provider_refs"][0]["bundle"], private)
```

Use a new API shell with the same Python environment and telemetry settings. Supply absolute canonical paths. `HHS_DATA_ROOT` must be the original raw directory, `FRAUD_BUSTER_DEMO_ARTIFACT_ROOT` the original case artifact directory and `FRAUD_BUSTER_DEMO_BUNDLE` the private file above. Retain the original files read-only.

```sh
unset FRAUD_BUSTER_TEST_DATABASE_URL DEEP_SCENARIO
export FRAUD_BUSTER_DEMO_PORT=8082
python -m pytest -q -s tests/integration/browser/deep_demo.py
```

The launcher re-verifies and registers the historical dossier in a new isolated database. The recorded case is assigned to an exercise account. The server masks provider fields, removes raw coordinates, blocks full case exports and permits the separate investigation summary. It has no simulated claims, corrections or clock controls. Keep the real investigation unresolved.

## Connect, check and reset

Start the web app in a different shell. Use the correct API port for each exercise. For concurrent sessions use separate browser contexts and distinct web ports.

```sh
cd web
FRAUD_BUSTER_API_PROXY=http://127.0.0.1:8083 npm run dev -- --port 5173 --strictPort
```

From a local Playwright request context, read `GET /__test__/deep` directly from the selected API port. The response contains a disposable case ID, classification and the tokens `analyst`, `r1`, `r2` and `r3`. Keep these values in memory. Sign in off camera with the analyst token and open **Cases**. Verify the classification and assignment before recording. Confirm that a request without a token cannot open the case. Never record sign-in, the URL bar, case IDs, private references, developer tools or tokens. Disable traces and browser downloads containing private data. Review every frame, subtitle, narration track and file metadata before sharing.

Stop the web server, then send `POST /__test__/shutdown` directly to each API port. Wait for pytest to exit and remove the disposable schema and cluster. Restart to reset the clock, cases and exercise evidence. The original source directory and retained evidence artifacts are independent of these sessions.
