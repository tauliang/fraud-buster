# Grouping and correction

The live watcher consumes each publication event in one transaction. Inspect automation_intake by event_id to reconcile created, linked, replay and held windows. Operators resolve held rows in a scoped review, including ties without a unique case. Only open, unassigned signal cases receive automatic pins. Previously reviewed or protected cases retain their original decision.

GET /v1/cases/{case_id}/windows lists the history. POST to the same path with /split appended, passing signal_id, expected_version and a reason. Only a linked window can move to a new unassigned investigation. The original pin and event remain available for audit. Refresh the original case before making a second correction.

Sample adjudicated alert pairs independently. Divide correct unattended links by all confirmed duplicates for the 95% target. Report missed duplicate pairs and false links separately with reviewed denominators. Replays are excluded.
