# Monitor approved publications

Start at the existing atomic snapshot channel. The [pipeline](../design/PIPELINE_EXECUTION.md) owns discovery, partition invalidation, dbt builds and recovery. A change in content under a reused filename generates a different revision. Do not point this worker at an upload directory. Register verified releases through the publisher. Neither the schedule nor the API downloads unknown files.

Migrate the catalog. Keep the following operator configuration outside the checkout with access restricted to the service account. Replace the example scope, as-of date and approved rule digest with values from the signed-off run. Supply the absolute filename in FRAUD_BUSTER_WATCH_FILE and a private connection URI in FRAUD_BUSTER_DATABASE_URL.

~~~json
{"actor":{"sub":"pilot-intake","roles":["administrator","analyst"],"data_scopes":[{"dataset":"hcpcs","program":"Medicaid","provider_role":"billing","cohort":"fictional"}]},
 "settings":{"channel":"pilot","approved_channels":["pilot"],"mode":"shadow","revision":"v1","approved_rules":[],"as_of":"2026-10-20","owner":"operations","max_units":100000,"max_attempts":2}}
~~~

Run python -m fraud_buster.automation.worker once or load fraud_buster.automation.worker in Dagster and enable watch_job every fifteen minutes. Review the masked receipt and inspect surveillance_run by event_id. Only live mode with a listed rule can dispatch. Set mode to paused to halt intake. For retry exhaustion restore the original immutable bytes and set resume true for a tick. Use a fresh policy revision and replay true to bypass reuse. Roll back using the publisher's generation check and a known-good snapshot. Previous events remain durable. Keep cuts fixed during replays.

## Pilot denominator

Before live activation select the same feed, release dates, policy, as-of cutoff and staffing hours for a manual comparison. Count expected releases independently of the watcher. Reconcile received and validated releases separately against that manifest. Report screened units over eligible subject and end-month pairs, excluding explicit non-evaluable windows with reasons. Each coverage target is 100%. Report missing publications and budget stops as gaps. Count a human touch for each manual preparation, correction or handoff, recording wall time and active minutes separately. Keep shadow runs, retries and simulations out of the live numerator. Collect independently adjudicated samples before reporting accuracy.

## Configure review operations

Apply migrations 022 through 029 in filename order before the API or worker starts. Use the same verified identity namespace, person directory and [routing policy](routing.md) for both processes. The API reads FRAUD_BUSTER_ROUTING_POLICY_FILE. The protected worker settings object uses auth_mode, oidc_issuer, person_authority_file and the parsed routing_policy object. The service principal needs only the intended data scopes, analyst intake and administrator execution roles. It cannot sign a human opinion. Ensure the operator controls the configuration file and its directory.

Set custodians for each of identifiers and volume. Each entry supplies custodian, access_basis and days. A missing value is a review exception. The operator can pass authorized, dated numeric aggregates under case_sources keyed by case ID and then source kind. See the [evidence contracts](packet.md). For withdrawals or corrections, supply editions keyed by case ID with a monotonically increasing sequence, source, digest and affected findings. Keep event references outside the checkout. See [reassessment](reassessment.md). If identity verification fails, correct the binding before retrying. The worker does not bypass reviewer qualification.

Use the [deadline schedule](deadlines.md) to check missed work and the [supervisor dashboard](151-metrics.md) to reconcile active cases. Review held alerts in automation_intake. An ambiguous match has no automatically chosen case. Check both candidates under separate authorization before an explicit human decision. If a later stage fails after intake, replay the same publication. The original event, case and packet keys prevent duplicate work. A preserved older packet cannot authorize a current decision.

## Verify before rollout

Run the [isolated demonstration](demo/README.md) first. Check the 10 denominators and exceptions in the scorecard. Keep the live model disabled outside a separately approved and independently reviewed trial. Never use the synthetic clocks, reviewer accounts, local tokens or demonstration service as production defaults. Keep the pilot in shadow until the approved roster, source coverage, independent labels and active-time measurement protocol are in place.
