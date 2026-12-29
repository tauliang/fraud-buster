# Register a restricted response before review

The case starts with two unsent requests covering June 2022 through February 2023. The case assignee can track the servicing ID and billing questions independently. The public record supplies neither a payer nor a state. Never infer either from an address.

* Record a custodian alias, access basis, owner and due date before marking an external request **requested**. This records an action that already happened outside Fraud Buster. The application sends nothing.
* For a **blocked** or **unavailable** request, record a reason, owner and next step. Keep the question open. A draft can remain blocked while access or sponsorship is pending.
* An authorized response can arrive before a request is sent. Link a currently approved reference and record the access basis. **Received** records the server's receipt time. A receipt is no proof of care or payment.
* Mark a received request **resolved** only with a reason and no conflicting responses. This finishes the request alone. The related question still needs independent review.

Open **Restricted evidence** and expand either **Servicing ID request** or **Billing volume request**. Confirm the responsible analyst, add a due date if known and select **Save request**. To register a response, select **Received** under **Request status**, enter the **Access basis**, choose **Approved evidence** and save. A resolved request can reopen for a new edition. Compare its receipt time and effective dates with the earlier response in the history.

## Operator setup

Run the registry and protected analysis inside the approved environment. Keep original files and all raw records there. Mount the operator-managed JSON file read-only, outside Git. Set `FRAUD_BUSTER_DEEP_DIVE_FILE` to its absolute path and replace the file atomically. The server rereads up to 8 MiB and 512 records. A missing or malformed file disables new admissions. Use opaque handles that the custodian can resolve. Keep paths, URLs, patient details and free-form record contents out of every metadata field, including reasons.

For a synthetic rehearsal, substitute the synthetic case UUID and an approved source scope in this metadata-only example. The operator must check the source, classification, custodian, scope, service period and independent release date. Historical and synthetic records belong to separate cases. A trusted operator may also supply a protected processing payload governed by the corresponding source contract. That material stays in the protected process. Its contents never enter the saved request.

```json
{
  "contract_version": 1,
  "records": [{
    "classification": "synthetic",
    "case_id": "00000000-0000-4000-8000-000000000001",
    "question_id": "identifiers",
    "source_type": "audit",
    "finding_id": "reporting-review",
    "source_record": "audit-a",
    "version": "v1",
    "custodian": "synthetic-custodian",
    "scope": {"dataset":"hcpcs","program":"Medicaid","provider_role":"billing","cohort":"deep-dive-97530"},
    "effective_start": "2022-06-01",
    "effective_end": "2023-02-28",
    "available_at": "2023-05-01T00:00:00Z",
    "outcome": "unresolved"
  }]
}
```

Use `handoff` for identifiers and `claims`, `growth` or `notes` for volume. An `audit` can address either question. Include `payer` only when supported. An explicit outcome can be `unresolved`, `explained`, `data_defect` or `independently_supported`. Omit it for records without a disposition. Contradictory current outcomes remain visible.

The caller selects an approved evidence ID. The server binds that ID to the entire edition, including the payload digest. The [dated follow-up rules](../playbook/FOLLOWUP.md) govern retries and linear corrections. Keep the finding ID stable, advance the version and name the immediately preceding version in `supersedes`. Keep current approvals in the file while investigators link their corrections. Previous editions remain accessible to investigators authorized for every recorded scope. The latest edition reopens the request for review. The separate 90/180-day clock begins at disclosure of both opinions.

## Verification

```sh
.venv/bin/python -m pytest -q tests/unit/deep_dive/test_dive_registry.py \
  --cov=fraud_buster.deep_dive.registry --cov-branch --cov-fail-under=80
(cd web && npm run coverage -- src/features/deepDive/Evidence.test.tsx \
  --coverage.include=src/features/deepDive/Evidence.tsx)
```

The synthetic domain tests cover missing custodians, blocked requests, wrong scopes, revoked access, stale corrections, forged references, conflicting responses, duplicate receipts and payload minimization. Existing file attachments and post-disclosure admission remain separate workflows.
