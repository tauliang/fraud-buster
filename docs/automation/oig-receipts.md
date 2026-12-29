# Review an authorized OIG response

[Historical screening](oig.md) can identify a question about a listed account
or a repeated count. It cannot confirm delivery, adjudication or payment. Keep
those questions open until the custodian provides records through an approved
channel. Fraud Buster drafts questions and logs receipts. It sends nothing.

## Before accepting evidence

1. Claim the case and review the matched roles, service period and source
   editions. Move the case through triage to review. The assigned investigator
   needs a current verified person binding, the case grants and an additional
   `private` dataset grant with the same program, cohort and matched role.
2. Choose an operator-approved route from `settings["oig_routes"]`. Its
   `payer`, `account`, `custodian` and `authority` values are references
   maintained by the agency. Supply an ISO date for `due`. Resolve every draft
   gap before receiving evidence. The route freezes on the first receipt.
3. Have the authorized registry operator validate and register the response.
   Keep the private registry, tokens and configuration outside the repository
   and public evidence volume. Mount the file read-only at the absolute path
   in the application setting `oig_registry_file`. Replace it atomically
   when issuing or withdrawing approval. The service reads the file again on
   every protected operation. The maximum registry size is 16 MiB.

## Registry contract

Use a JSON object keyed by the lowercase digest from
`canonical_id("oig_receipt_v1", record)` in
[fraud_buster.contracts.identity](../../src/fraud_buster/contracts/identity.py).
Each value is the complete corresponding record. The checksum detects a
mismatch between reference and content. The operator controls approval
through access to this registry. There is no web upload of records.

The [receipt schema](../../src/fraud_buster/oig/adjudication.py) and
[synthetic examples](../../tests/integration/oig/test_adjudication.py)
define the current format.

| Group | Required values |
| --- | --- |
| Identity | `contract_version` 1, `case_id`, current `case_version`, latest OIG `pin` bundle digest, exact case `classification` and draft `slot` |
| Edition | `sequence` 1 and `supersedes` null for the first response. Each correction increments the sequence by one and names the previous digest. |
| Authorization | Draft `payer`, `account`, `custodian`, `authority`, two-element `period` in YYYY-MM format, and the separate `scope` grant for the matched role |
| Validity | Time-zone-aware `available_at` and `expires_at`. Approval ends at the expiry instant. |
| Evidence | `ledger` and `eligibility`. Use null when absent. At least one section must be present. |

Each edition replaces the previous evidence for that slot. Carry forward
unchanged sections. Removing one can reopen its question. Preserve previous
approved records in the registry so reviewers can verify the change history.
Keep synthetic responses in synthetic cases.

The ledger contains payer-local claim roots, ordered adjudication events,
service tokens and policy coverage. Amounts are integer cents. Corrected and
replacement events carry the new total. Reversal events carry the amount
reversed. Preserve the event sequence and predecessor identifier. A repeated
copy of an identical root contributes once. A missing, incomplete or
conflicting ledger has no verified net amount. Independent settlements with
matching service attributes still require review.

Eligibility evidence binds the service date, role, account and applicable
waiver. A later final release can remove a published observation. An account
correction leaves the service and payment questions independent.

## Receive and reassess

The case workspace lists eligible references for the assigned investigator.
`POST /v1/oig/{cid}/receive` accepts only `expected_version`, `slot` and
`reference`. Refresh and compare the current case if the version changed.
Repeating an accepted reference returns its acknowledgement without another
task. Rejections after case authorization record a reason in
`oig_rejection` without retaining source values.

Compare the previous and current results in the authorized history. Review
the affected questions, record the verification in the reassessment task and
follow the independent review process before requesting external readiness.
A change invalidates active approval and preserves prior decisions. Revoking
the record or required grant blocks protected review and download. Ordinary
case exports exclude claim lines, private tokens and settlement amounts.
