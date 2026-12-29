# Dated provider context

The public procedure file lacks verified enrollment and ownership history. The historical case therefore starts with requests for registry, payer and organizational evidence. A shared address, service code or billing surge cannot establish a relationship.

## Operator input

For each independently checked change, add a [case registry](../deep-dive/REGISTRY.md) record under `source_type="audit"` and `question_id="volume"`. Retain the source and the match to the case in protected storage. The operator must verify the provider, program, dates, role, exact identity and source authority. Never take these inputs from a browser request. The case approval must cover any linked provider and counts. Use a separate case for exercises.

For example, this synthetic payload compares the same service immediately before and after a reactivation.

```json
{
  "provider_context": {
    "contract_version": 1,
    "kind": "reactivation",
    "source": "payer_registry",
    "basis": "exact_npi",
    "program": "Medicaid",
    "role": "billing",
    "effective_start": "2022-12-01",
    "end_exclusive": null,
    "available_on": "2022-12-02",
    "comparison": {
      "code": "A0001",
      "before": {"month": "2022-11", "lines": 90},
      "after": {"month": "2022-12", "lines": 450}
    }
  }
}
```

Use a registry version such as `v1`. Supply `available_at` in UTC when this edition and all of its observations first became available to the reviewer. For this example the earliest date is January 1, 2023 because the count covers all of December. Preserve the original when issuing a correction under the same finding ID with a new version and a `supersedes` link. Keep each history linear with ascending availability times.

| Change | Source and basis | Scope of interpretation |
| --- | --- | --- |
| Enrollment, deactivation or reactivation | `payer_registry`, `exact_npi` | Compare neighboring months around enrollment or reactivation. Resolve conflicting periods before interpreting an increase. |
| Exclusion or revocation | `status_register`, `exact_npi` | Use the effective dates and program of the action. |
| Exception | `waiver_register`, `exact_npi` | Name the exclusion finding in `exception_for`. Review the terms of any overlapping exception separately. |
| Location change | `location_registry`, `exact_npi` | Show the change without disclosing an address or inferring ownership. |
| Ownership | `ownership_document`, `documented_ownership_or_control` | Use `documented_relationship` on the verified output of `build_entity_groups`. Select only a direct documented pair in an undisputed group. |
| Affiliation | `affiliation_document`, `verified_affiliation` | Require independently checked dated affiliation documents for the exact pair. |

When comparing activity across a verified pair, supply `related_lines` on both months from the same approved scope. A relationship must cover both complete months. Opposing counts invite review of changes in caseload, staffing, reporting and payer mix. They cannot prove movement of patients or payments.

## Replay

Call `provider_context.timeline(person, case_id, classification, cutoff=day, records=catalog.values())` only after checking case assignment and review blinding. Use the server's approved catalog. Each source scope and any different role or program must be authorized. The inclusive UTC day selects editions available to the reviewer. Effective dates use half-open intervals. A later edition preserves the previous event as superseded. An earlier replay omits that correction. The projection identifies evidence by event label, source category and edition, omitting private handles and identities.

[Tests](../../tests/unit/deep_dive/test_provider_context.py) cover the approval boundary, corrections, date conflicts, waivers, missing context, masking, expired relationships and alternative explanations.
