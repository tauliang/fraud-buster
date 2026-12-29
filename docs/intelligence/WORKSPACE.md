# From an existing lead to a related code

Apply migration 021 with the normal migration runner. After registering an approved dossier in the [97530 intake workflow](../deep-dive/RECORDING.md), run the operator step in the same protected environment.

```python
from fraud_buster.deep_dive import comparison

with connection.transaction():
    digest = comparison.publish(connection, actor, settings, bundle)
```

The actor must have source scope. The operator reads the pinned release, discovers qualifying codes and measures each comparison against the release. Repeating an identical import reuses the edition. This can take time on a national file. The HTTP request never starts a national scan. Existing cases without a comparison keep their original workflow.

In **Cases**, open the existing 97530 case and expand **Related codes**. Read the two six-month medians and the next three service months. Publication comes later. Use Tab and Enter on a month for the count of contributing aggregate rows, usable IDs, missing IDs and invalid IDs. Switch comparison groups to see what was eligible. Incomplete rows remain unknown. A withheld cohort is never a zero.

Choose **Link comparison** to pin the episode and its edition to this case. Repeating the selection creates no new revision. The active assignee can trace an authorized monthly value inside the protected environment.

```python
addresses = comparison.coordinates(
    connection, case_id, actor, episode, code, month, settings
)
```

Use the linked episode key from the approved case and a service month in YYYY-MM form. Keep addresses inside the source environment. Neither the timeline nor the leadership view includes the row map. Access is rechecked on every call.

A new edition keeps the previous link visible with a warning. Review the replacement and link a new episode before making a new recommendation. Superseded evidence invalidates prior decisions for current use and preserves the revision history. A person assigned to an independent review cannot inspect the comparison while blinded. See the [paired evidence contract](PAIRED_REVIEW.md) for the records needed to explain an overlap.
