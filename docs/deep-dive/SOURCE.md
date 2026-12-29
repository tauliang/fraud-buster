# Reproduce and open the 97530 case

**December 2022 was the first affected service month. February 2023 was the first month when all three increased counts were available to the screen.** The [HHS release](../evidence/hhs-source-manifest.json) was published on February 9, 2026. The screen is retrospective. It establishes neither the cause of the missing servicing IDs nor whether the released lines represent supported services.

## Repeat the protected check

Use the [saved campaign and locked environment](../playbook/README.md#replay-the-saved-campaign-locally) with the original publisher file. Set `CAMPAIGN_ROOT` to the directory containing `build_root` and `artifact_root`. Set `HHS_DATA_ROOT` to the canonical directory directly containing `medicaid-provider-spending.parquet`. Keep these directories read-only. Use a private local temporary volume outside the checkout.

```sh
umask 077
export PYTHONPATH="$PWD/src"
check=$(mktemp -d)
TMPDIR="$check" .venv/bin/python -m fraud_buster.deep_dive.source \
  --root "$CAMPAIGN_ROOT" --raw-root "$HHS_DATA_ROOT" > "$check/source.json" &&
  cat "$check/source.json"
```

This command reads no cases and writes no durable dossier. It checks the pinned protocol and feature manifests, the size and SHA-256 of 256 monthly feature partitions and 256 candidate partitions, and the original publisher file. It reconstructs 73,466 primary flags in 37,694 episodes. The 7,378 preliminary 2024 flags are counted separately. Among first windows ending in February 2023 for exact code 97530, only one had six full months of servicing identification followed by three at zero. Selection must be unique **before** comparing counts.

On failure, stop. Check file availability, restore the approved bytes and repeat the check. A different revision, multiple matches, a missing month or a difference between the frozen and original rows requires review. Never substitute a simulated dossier or edit the expected counts to fit a different vintage.

## Open one case

From an authorized operator process with the application's migrated PostgreSQL connection, verified principal and trusted storage settings, call the same reconstruction with native intake enabled.

```python
from os import environ
from pathlib import Path
from fraud_buster.deep_dive.source import open_episode

case = open_episode(
    connection, actor, settings,
    Path(environ["CAMPAIGN_ROOT"]), Path(environ["HHS_DATA_ROOT"]),
)
```

The actor needs an analyst or reviewer role and the Medicaid billing scope for dataset `hcpcs` and cohort `deep-dive-97530`. The original directory must already be in `settings["provider_source_roots"]`. Retain `settings["artifact_root"]` in protected storage for the dossier and its row map. Keep the returned case and all case IDs private. The function registers a verified version 2 dossier, creates an unassigned case on first use and returns the current case on subsequent imports. It uses a transaction lock across operators and compares the original pin. Reopening preserves edits and history. This intake is separate from the 24 selected demonstration cases.

Claim the case from the worklist with a rationale. The assignee needs a live [verified identity](../design/INDEPENDENT_REVIEW_AUTHORITY.md) and the episode scope to open the investigation. In **Case workspace**, select **Source** for a month. Use **Technical coverage and provenance** and **Publisher source coordinates** in the pinned provider dossier to trace the calculation to the release and the specific rows. The authorized dossier endpoint returns the source revision and all 12 original cells for this episode. Sum released lines for that month. Sum the subset with structurally valid servicing identifiers for the numerator. Blank and invalid IDs are separate categories. A missing month has no observation and breaks the screen. An observed zero denominator has no defined fraction.

## Masked historical result

| Service month | Published lines | Lines with usable servicing IDs | Original cells | Lines ÷ prior month |
| --- | ---: | ---: | ---: | ---: |
| Jun 2022 | 74 | 74 | 1 | Outside window |
| Jul 2022 | 83 | 83 | 1 | 1.12× |
| Aug 2022 | 109 | 109 | 2 | 1.31× |
| Sep 2022 | 50 | 50 | 1 | 0.46× |
| Oct 2022 | 48 | 48 | 1 | 0.96× |
| Nov 2022 | 147 | 147 | 3 | 3.06× |
| Dec 2022 | 569 | 0 | 1 | 3.87× |
| Jan 2023 | 1,065 | 0 | 1 | 1.87× |
| Feb 2023 | 805 | 0 | 1 | 0.76× |

The six-month median is (74 + 83) ÷ 2 = **78.5**. Each of the following three months must exceed **314** lines and reach at least **100**. December's 569 ÷ 147 = 3.87× uses November as its denominator. The three-month mean of 813 ÷ 78.5 = **10.36×** uses the baseline median. Neither displayed ratio determines the trigger.

Coverage fell from **511/511 to 0/2,439**. All 2,439 affected lines had missing servicing IDs. No affected line carried an invalid nonblank value. In a disposable PostgreSQL schema two imports by different operators returned the same open case, one creation event and the same masked exhibit. No external records or reviewer findings were supplied.
