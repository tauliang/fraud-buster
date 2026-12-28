# Monitor approved publications

Start at the existing atomic snapshot channel. The [pipeline](../design/PIPELINE_EXECUTION.md) owns discovery, partition invalidation, dbt builds and recovery. A change in content under a reused filename generates a different revision. Do not point this worker at an upload directory. Register verified releases through the publisher. Neither the schedule nor the API downloads unknown files.

Migrate the catalog. Keep the following operator configuration outside the checkout with access restricted to the service account. Replace the example scope, as-of date and approved rule digest with values from the signed-off run. Supply the absolute filename in FRAUD_SCOUT_WATCH_FILE and a private connection URI in FRAUD_SCOUT_DATABASE_URL.

~~~json
{"actor":{"sub":"pilot-intake","roles":["administrator","analyst"],"data_scopes":[{"dataset":"hcpcs","program":"Medicaid","provider_role":"billing","cohort":"fictional"}]},
 "settings":{"channel":"pilot","approved_channels":["pilot"],"mode":"shadow","revision":"v1","approved_rules":[],"as_of":"2026-10-20","owner":"operations","max_units":100000,"max_attempts":2}}
~~~

Run python -m fraud_scout.automation.worker once or load fraud_scout.automation.worker in Dagster and enable watch_job every fifteen minutes. Review the masked receipt and inspect surveillance_run by event_id. Only live mode with a listed rule can dispatch. Set mode to paused to halt intake. For retry exhaustion restore the original immutable bytes and set resume true for a tick. Use a fresh policy revision and replay true to bypass reuse. Roll back using the publisher's generation check and a known-good snapshot. Previous events remain durable. Keep cuts fixed during replays.

## Pilot denominator

Before live activation select the same feed, release dates, policy, as-of cutoff and staffing hours for a manual comparison. Count expected releases independently of the watcher. Reconcile received and validated releases separately against that manifest. Report screened units over eligible subject and end-month pairs, excluding explicit non-evaluable windows with reasons. Each coverage target is 100%. Report missing publications and budget stops as gaps. Count a human touch for each manual preparation, correction or handoff, recording wall time and active minutes separately. Keep shadow runs, retries and simulations out of the live numerator. Collect independently adjudicated samples before reporting accuracy.
