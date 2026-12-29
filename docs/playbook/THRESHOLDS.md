# How a stricter growth cutoff changes the review queue

**Keep R001 at 4× for now.** In the historical replay, a 6× rule produced 16,580 episodes across 8,413 billing IDs. Deciding whether to change the rule requires independent review of the leads it would drop, under the same time budget. Queue volume alone cannot measure investigative value.

## Reproduce the comparison

Use the [local project environment](../implementation/LOCAL_DEVELOPMENT.md) and [saved campaign](README.md#replay-the-saved-campaign-locally) on a trusted workstation. Set `CAMPAIGN_ROOT` to its external directory containing `artifact_root` and `build_root`. The command needs no live service or investigator records.

```sh
export PYTHONPATH=src
.venv/bin/python -m fraud_buster.playbook.thresholds --root "$CAMPAIGN_ROOT"
```

The command verifies the campaign and feature manifests, 256 feature partitions and 256 candidate partitions. DuckDB runs with two threads, a 2 GB memory target and up to 20 GB of private temporary spill. Keep the source directory read-only. Only the aggregate summary goes to standard output. The local Python function `replay(root)` also returns in-memory run membership and verified paths for authorized analysis. Never log, serialize or export that private object.

For CI or local checks without the saved artifacts, run the synthetic tests.

```sh
PYTHONPATH=src .venv/bin/python -m pytest tests/unit/playbook/test_thresholds.py \
  --cov=fraud_buster.playbook.thresholds --cov-branch --cov-fail-under=80 -q
```

## Results on the pinned Medicaid release

The [February 9, 2026 public file](https://opendata.hhs.gov/datasets/medicaid-provider-spending/) and the October 20, 2026 campaign vintage support a retrospective comparison. The replay counted **53,812,792 evaluable windows** spanning January 2018 through December 2023. It kept 7,378 preliminary 2024 growth flags separate.

| Strict cutoff | Flagged windows | Episodes | Distinct billing IDs | Configuration prefix | Membership prefix |
| ---: | ---: | ---: | ---: | --- | --- |
| 4× | 73,466 | 37,694 | 16,324 | `fc7371a6e9f2` | `7220b508fa1c` |
| 5× | 46,119 | 24,167 | 11,382 | `4afce329d347` | `c2b0480a15ed` |
| 6× | 31,143 | 16,580 | 8,413 | `8283a51b1b85` | `492be3dbba9e` |
| 8× | 16,883 | 9,084 | 5,253 | `3e3af710ffdd` | `4ec8a06e1190` |

Every version requires six complete baseline months with a positive median and three complete months after them. Each of those three months must have at least 100 released lines and **strictly exceed** the selected multiple of the baseline median. The calculation compares twice the smallest later count with the multiple times the sum of the two middle baseline counts. This preserves half-integer medians. Missing months never count as zeros.

The replay checks every baseline flag against the [saved screen](replay.json) in both directions. Each higher cutoff can only remove windows from that set. Within a release and configuration, the replay groups consecutive end months for each billing ID and exact code. Losing an interior month splits a run. The same window retains its observation ID across versions. The membership digest covers the ordered IDs and grouping boundaries.

## Verification record

Two local runs produced byte-identical JSON. For the version tested in #106, the aggregate output SHA-256 was `f0c15c61dfc8a5dee2ee6bfbf494481f7fb3d1dfd574644fed4d03f83f4c96a2`. The observation set digest was `e13b41670779cfaf597fed308c1e12285336f6db3feac2b29971d1e7e7f64a3c`. The output includes full digests for each alternative, the replay module, the source and the verified partitions. The archived transform revision was `c3fdb2c6d7c139550db3a7176ff209436d34a299`.

The command rejects a different release, protocol, baseline rule, incomplete population or mismatched candidates. Keep the #99 [review experiment](REVIEW.md) unchanged. This comparison cannot promote a rule or create a new case.
