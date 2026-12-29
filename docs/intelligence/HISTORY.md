# Verify the two service histories

The [original 97530 case](../deep-dive/SOURCE.md) fixes the source release and the lead. In the protected operator environment, point `CAMPAIGN_ROOT` to the archived campaign and `HHS_DATA_ROOT` to the read-only directory containing the original Medicaid HCPCS Parquet file. Use canonical absolute directories outside Git. Run from the repository root with the locked Python environment.

```sh
umask 077
check=$(mktemp -d)
PYTHONPATH=src TMPDIR="$check" .venv/bin/python -m fraud_buster.deep_dive.code_history \
  --root "$CAMPAIGN_ROOT" --raw-root "$HHS_DATA_ROOT" > "$check/history.json" &&
  shasum -a 256 "$check/history.json"
```

The replay rebuilds the original first-window selection against the archived manifests. Multiple matches stop verification before expected counts can influence selection. It checks the file digest and HCPCS column types, then compares the index code's frozen row map to the publisher cells. A change in the file, an ambiguous lead or a duplicated cell requires source review. No case or review record is written. The historical example selects 97110 explicitly for verification only.

For an already authorized case, call `load_history(bundle)` from [code_history.py](../../src/fraud_buster/deep_dive/code_history.py) during protected preprocessing. Read only a trusted pinned dossier. Each code has nine screening months and, by default, six follow-up months. Missing months have null totals. An observed zero has count zero and undefined coverage. Invalid nonblank servicing IDs count separately from missing IDs. Authorization for the source, scope and complete case must be checked before processing. The returned history, row hashes and per-month `locators` belong in restricted storage. Use only the aggregate projection for a masked receipt.

## Protected replay receipt

On December 26, 2026 the archived selection and a separate aggregation of the [February 9, 2026 HHS release](https://opendata.hhs.gov/datasets/medicaid-provider-spending/) agreed on all 30 code-months and both baseline medians. The independent calculation matched the unique nine-count series and grouped original lines by code and month. The official selection requires a unique coverage transition among first windows before checking counts. The masked JSON from the command above had SHA-256 `b34691fc89c201b80c7612d0eeeba2a2a304fa8a9eadd9a2615325d3e156a384` including the final newline.

| Service months | 97530 usable IDs / lines | 97110 usable IDs / lines |
| --- | ---: | ---: |
| June–November 2022 | 511 / 511 | 785 / 785 |
| December 2022 | 0 / 569 | 48 / 748 |
| January 2023 | 0 / 1,065 | 0 / 1,268 |
| February 2023 | 0 / 805 | 0 / 908 |
| March–July 2023, follow-up | 0 / 3,566 | 0 / 4,194 |
| August 2023, follow-up | 62 / 621 | 72 / 772 |

Median baseline volumes were 78.5 and 145.5 released lines respectively. Later observations cannot enter the February calculation. Servicing ID coverage describes structural validity. Public line counts do not establish visits, payment support, intent or loss.
