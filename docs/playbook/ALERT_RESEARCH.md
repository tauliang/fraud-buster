# Investigate changes in alert rates

**Off by default. Effectiveness is unknown.** No approved resolved examples, live model evaluation or investigator trial accompanied this change. No human release decision has been recorded. The existing case review and independent first pass have no connection to this operator tool.

An increase in the number of alerts can coincide with a lower alert rate. For example, 10 flags among 100 eligible windows is 10%. Twelve among 200 is 6%. The fixed checklist asks whether the mix of eligible billers or the completeness of servicing IDs changed. The optional assistant selects which check to try first. Neither check establishes a cause.

## Prepare the study

1. Use the authenticated operator environment. Obtain a fresh verified principal on **each** action. Administrators need the analysis permission and assigned investigators need query. Both need the threshold evaluation scope from [the comparison](COMPARISON.md). Never accept identities or study objects from a client.
2. Select previously resolved examples with independent supporting records. Before grading, a custodian keeps each resolution under separate access controls. Supply only a digest of that version of the sealed record, the original decision date, the later resolution date and the assigned investigator's subject. The investigator must have no prior knowledge of the resolution. The operator must verify this history and the right to use the material. A digest cannot prove those facts.
3. Choose the full ordered sample, model version and investigator assignments before starting. Use a new private directory outside Git with mode 0700 on protected storage. The trial creates one mode 0600 SQLite file with dated events. Keep its backups, sidecar files and complete protocol private. Store the approved fingerprint with the study plan. Never share database or Python object access with investigators.
4. Build each pair with the rate function from #107 and one verified [replay](THRESHOLDS.md). Supply equal-length, nonoverlapping periods in chronological order with identical release, rule version, service code and as-of date. Only use information available by the original decision. A later correction requires revocation of the old approval and a separate study. Preserve the earlier audit record.

~~~python
from fraud_buster.playbook.alert_research import Example, Grade, Study, checklist
from fraud_buster.playbook.comparison import rate
from fraud_buster.playbook.draft_model import LocalModel

before = rate(source, cutoff, code, first_start, first_end)
after = rate(source, cutoff, code, second_start, second_end)
example = Example(before, after, decision_date, resolution_date,
                  sealed_record_sha256, investigator_subject)

# Run only in an approved research environment with a pinned local model.
study = Study(private_directory / "rates.sqlite", (example,),
              model=LocalModel(approved_port, model_version))
study.approve(administrator, source=source)
~~~

Approval recomputes each public rate through #107, including the feature digest check and minimum of 11 distinct eligible billers per group. Approval stops on suppressed inputs. Never replace them with zeros. An actual zero flag count is valid. The rate denominator counts eligible **windows**. The application computes the two percentages and signed percentage-point difference from exact fractions before rounding to four decimal places. The display identifies changed denominators. Incompatible examples return only an incomparable status and the fixed checklist and cannot enter the study.

For a software walkthrough, use invented rates with a synthetic release, set **simulate=True**, omit the model and approve without a source. The deterministic responder chooses the mix check when denominators differ. Omit both options to exercise the offline checklist. Simulations and offline trials cannot qualify for release.

## Conduct each pair

The operator calls the following methods on behalf of the authenticated investigator. Pass back only the returned card. The investigator sees the two versioned aggregate citations, checklist and any validated suggestion. The card omits the resolution, digest, private records, investigator identity and review history.

~~~python
card = study.inspect(investigator, index)
# Get the investigator's explicit choice of "coverage", "mix" or "discard".
study.decide(investigator, index, card["token"], choice)
~~~

Run both tasks on the same example with the same investigator. For even indexes the checklist comes first. Odd indexes begin with the assistant. Reopening an unfinished task returns its original card. The investigator can keep the proposed check, switch to the other approved check or discard. The log retains the original suggestion, model version, evidence and decision. Restart with the identical study definition to resume. The operator can call **study.revoke(administrator)** to stop access. Existing decisions remain available for audit.

The [local drafting transport](DRAFTS.md) sends four integers to the version-pinned loopback service. It never sends source documents, instructions from evidence, outcomes, names, provider IDs, codes or free text from a user. A valid answer selects one of two fixed checks. Application code supplies every number, citation, possible explanation, disconfirming record and responsible role. The model cannot supply text, use tools, change a rule, rank a case, contact a payer, send a referral or create a label. An invalid response or unavailable service leaves the checklist available. If the input, approval or saved citations fail validation, stop and use **checklist()** without opening the study.

## Grade and decide

Only after both decisions can an independent administrator open **study.grading_packet(administrator, index)**. Check its receipt against the separately held resolution, then compare each task with the record and the evidence available at decision time. Record three explicit booleans per task. Set **witnessed=True** only after verifying genuine investigator participation in both tasks.

~~~python
study.grade(administrator, index, verified_receipt,
            checklist=Grade(checklist_unsupported, checklist_citation_error, checklist_disclosure),
            assistant=Grade(assistant_unsupported, assistant_citation_error, assistant_disclosure),
            witnessed=confirmed_investigator_trial)
report = study.report(administrator)
~~~

- Report attempts per planned example, completions per attempt and grades per completion for each arm. Divide invalid responses and offline fallbacks by attempts. Divide edits and discards by completions. Divide unsupported statements, citation errors and disclosures by graded tasks. An edit means selecting the other check. Zero observations leave a metric unmeasured.
- Time runs from initial inspection through the recorded decision, including inference, interruptions and reopening. Seconds per arm cover completed tasks. Compare the median of within-pair differences in seconds, checklist minus assistant. Only graded, undiscarded pairs with a valid assisted choice count as complete pairs.
- A fabricated citation, invalid output, unauthorized disclosure, unsupported claim or revoked approval blocks release. A missing pair, unverified participation, unavailable service or simulation cannot demonstrate improvement. Only a complete, witnessed public trial with positive median savings and no safety failures can advance to human consideration. Order and practice effects remain possible. This statistic does not measure fraud detection.
- Record an explicit human decision with **study.record_decision(administrator, go=decision)**. This closes the study and binds the decision to the report. A positive decision permits further consideration only. Every report keeps activation off. Production use requires separate evidence and approval.

## Software verification

From the locked Python environment, run the focused tests. The legacy drafting transport test binds a temporary loopback server. The alert study uses invented values and a simulated responder.

~~~sh
PYTHONPATH=src DO_NOT_TRACK=1 .venv/bin/python -m pytest -q \
  tests/unit/playbook/test_alert_research.py tests/unit/playbook/test_draft*.py \
  --cov=fraud_buster.playbook.alert_research --cov=fraud_buster.playbook.draft_model \
  --cov-branch --cov-report=term-missing --cov-fail-under=80
~~~

Local verification passed 55 tests with 100% statement and branch coverage across the two affected modules. The tests exercise the protocol and controls. They provide no estimate of investigator benefit. Identities scoped to independent threshold reviews cannot use the trial, even if they also have analysis access.
