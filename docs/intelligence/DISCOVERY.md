# Find a related code from an authorized billing lead

Use the protected dossier described in the [history replay](HISTORY.md). The operator must have access to the biller, case and release. Inputs stay in the authorized environment. This calculation never writes to the worklist, live rules, review cohorts or source.

```python
from fraud_buster.deep_dive.code_history import load_history
from fraud_buster.deep_dive.related_codes import discover, episodes

history = load_history(bundle)
pairs = discover(history, bundle["rule"])
summary = episodes(pairs)
```

The result compares each observed code against its own six-month median and applies the existing R001 test to each of the next three months. A missing month or zero median prevents a trigger. Each of the three counts must reach 100 lines and exceed four times the median. The comparison considers only the selected nine months. Source digests, exact codes, screening rule and window determine the stable pair key in either direction. When reviewing several windows, use `episodes` to count lines once per overlapping scoring month for the same pair. Do not sum across distinct pairs sharing a code.

Servicing ID changes never determine growth eligibility. Review the line fractions behind each pattern. Full baseline coverage followed by any incomplete fraction in the first scoring month counts as a loss at onset. If all three fractions are zero, the loss is complete. Later recovery records the first observed rise from the lowest fraction since the drop. A gap in observations can hide the actual date. Use `assess(history, bundle["rule"], other_code)` to inspect an unflagged code, including cases where rising volume on one code coincides with flat combined counts.

## Protected verification

On December 26, 2026 the original 97530 dossier and February 2026 release yielded 109 codes in the selected period. Starting from 97530 alone, the one companion was 97110. Both screens cover December 2022 through February 2023. Together they account for 5,363 released lines. Reversing the starting code preserved the pair key.

| Code | Three-month mean / baseline median | First loss | First observed recovery |
| --- | ---: | --- | --- |
| 97530 | 10.36× | December 2022, complete | August 2023, partial |
| 97110 | 6.70× | December 2022, partial | August 2023, partial |

The paired timing raises a question about shared reporting or billing processes. It does not establish shared patients, a common cause or a payment error.
