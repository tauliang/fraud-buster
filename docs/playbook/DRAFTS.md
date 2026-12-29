# Cited draft evaluation

**Decision: defer activation.** No investigator comparisons with a live model are recorded. The shipping application has the exercise disabled. Ordinary independent review works without a model, an approval file or access to this trial.

## Exercise the workflow locally

Start from the locked development environment with PostgreSQL binaries on the path, Node 24, installed web dependencies and Chromium for Playwright. Run from the repository root.

```sh
export PATH="$PWD/.venv/bin:$PATH"
export PYTHONPATH="$PWD/src"
python -m pytest -q tests/unit/playbook/test_draft*.py tests/integration/playbook/test_draft*.py
cd web
npm test -- --run src/features/playbook/DraftTrial.test.tsx
npm run e2e -- e2e/drafts.spec.ts
```

The Python tests use a disposable database and a short-lived loopback HTTP responder to check the model protocol. The browser test uses a synthetic exhibit, signed test identities and a deterministic local stand-in. It verifies that accepting and discarding the drafts leave case version, notes and evidence requests unchanged. Neither path requires a live model or original HHS data.

## Run an approved trial

1. Use the shared OIDC service with the [independent identity authority](../design/INDEPENDENT_REVIEW_AUTHORITY.md) and migration `017_draft_trials.sql`. Keep the trial database, configuration and reports private. Bind a separate, trusted offline model server to `127.0.0.1` in the API's network namespace. It must accept structured JSON using `POST /v1/chat/completions` and identify the exact approved model in the response’s `model` field. Disable forwarding, external telemetry and request logging. No host, proxy, redirect, API token or tool configuration is accepted from a browser or configuration file.
2. Approve individual, immutable, public or synthetic provider exhibits by their **bundle ID**. Do not authorize uploads or protected records. Store the following JSON outside the checkout. Replace the example ID and model with the actual approved bundle hash and a version-pinned local model identifier.

```json
{
  "approved": {
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa": "synthetic"
  },
  "trial_id": "approved-drafting-evaluation-01",
  "model": "local-model-version",
  "port": 1234
}
```

3. Mount the file read-only, set `FRAUD_BUSTER_DRAFT_TRIAL_FILE` to its absolute path and restart the shared service. The app reloads the allowlist for each trial action. Removing a bundle immediately blocks new actions for that bundle. The file is limited to 1 MiB and 4,096 entries. A removed or unusable file denies trial access. To roll back, unset the variable and restart. Preserve the append-only event history.
4. Use one case with one verified provider dossier. The assigned investigator must have a verified person binding and all current scopes. Complete the two concealed first passes. A disagreement needs a qualified third decision. If the round remains unresolved or stale, the exercise stays unavailable. Check the case for open evidence conflicts before drafting.
5. In **Case workspace**, select **Open drafting exercise**. Check the observation against the cited pinned exhibit and revision. The investigator can edit the proposed follow-up by selecting the reporting-unit or service-mix question. Both alternatives use fixed wording. Mark unsupported statements, wrong citations or disclosures before discarding. **Accept for trial** saves only an evaluation record. Open and review the other draft. The exercise never creates notes, requests, referrals, labels, scores or payment actions.

## What the model sees

Fraud Buster independently verifies the original source and recomputes the six-month median and minimum of the following three monthly released-line counts. Missing observations or declared supplement conflicts stop drafting. The local model receives only the latter minimum and twice the median, both integers, plus a fixed task. It can return one choice, `{"focus":"units"}` or `{"focus":"mix"}`. The application verifies the structured candidate and attaches every fact to the same frozen bundle and source revision. Case identity, provider ID, code, ranks, notes, opinions, links and attachment text never enter the prompt.

A five-second socket timeout, failed service, redirect, duplicate key, malformed candidate or response above 8 KiB prevents producing an assisted draft. Check that the model server supports strict JSON output and is listening on the approved port. Invalid candidates and failed attempts are recorded without model output. The ordinary review remains available.

## Compare matched work

Before examining results, choose a unique trial ID and archive the approved configuration privately. The protocol hash binds this ID to the complete allowlist, classifications, task and version-pinned model. Changes start a separate comparison. The assigned investigator performs both tasks against the same case version, source, authority binding and current independent review. A change to that basis prevents adopting the old draft. To reduce order effects, public exhibits with odd first hexadecimal digits start with the assistant and the rest start with the fixed template. Synthetic walkthroughs always start with the template. This comparison remains susceptible to practice effects.

Use a private PostgreSQL connection to retrieve results for one frozen protocol. The report omits unrelated trials, even when they share a case or use the same server.

```python
from fraud_buster.playbook.draft_model import load_trial
from fraud_buster.playbook.draft_routes import trial_report

report = trial_report(connection, load_trial(archived_config_path))
```

Only matching case, exhibit, investigator, case version and review basis can form a pair. The report counts public task attempts by arm, including incomplete work, discarded drafts and failures. Corrections count decisions that changed the selected question. Unsupported statements, citation errors and disclosures count affected tasks. Divide each count by that arm's task count. Only pairs with two accepted drafts contribute to median elapsed seconds. The clock includes inference and elapsed time from the original draft to the investigator's decision, including interruptions. It excludes prior review time.

A lower assisted median on completely matched work and no quality or safety failures permits further evaluation. A fabricated citation, disclosure, malformed candidate or failed service blocks release for that protocol, including in synthetic checks. The safety failure count covers all attempted tasks in both classifications. An empty or unmatched set cannot demonstrate time savings. The report never enables the feature. Keep genuine observations separate from fixture checks and retain the original first-review metrics. Trial events are excluded from case exports, corroboration and model training.
