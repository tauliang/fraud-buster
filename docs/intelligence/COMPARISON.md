# Compare one pair across billers and other codes

An authorized operator can run this calculation after [discovery](DISCOVERY.md). Use the same trusted case dossier and read-only source. The comparison verifies the history again against the original file before reading the cohort. Run it during protected preparation, outside the interactive request.

```python
from fraud_buster.deep_dive.code_comparison import compare

for pair in pairs:
    report = compare(bundle, history, pair["companion"])
    peers_only = compare(bundle, history, pair["companion"], exclude_index=True)
```

Keep the report with its source revision, rule, code pair, billing role, program, dates, comparison digest and limitations. Do not release individual peers. The report has no arbitrary filters, member identifiers or source coordinates. In both views, the entire peer block including exclusions is withheld unless at least 11 other eligible billing identifiers remain after removing the subject. A suppressed field is unknown. This follows the [cohort disclosure rule](../playbook/COMPARISON.md) and avoids exposing a small peer group by subtracting the known biller.

## Historical comparison

This analysis uses the February 9, 2026 Medicaid HCPCS release, June 2022 through February 2023 service months and R001 version 1. It was selected after seeing the lead. It cannot establish fraud probability, independent corroboration or national incidence.

**Other codes under the same biller.** Among 109 observed codes, 32 had positive released line counts in all nine months. Only 97530 and 97110 met the growth test. The other 30 complete codes had usable servicing IDs on all 26,552 released lines in December–February. The remaining 77 codes had incomplete histories. Their available December–February records included 2,694 lines missing servicing IDs. Missing months cannot be interpreted as zero activity.

**Other billing identifiers on those two codes.** Among billing identifiers observed on at least one of the two codes, one identifier failed structural validation and 16,141 structurally valid identifiers lacked a positive published count on one or both codes in at least one month. The following results include the subject.

| Question | Result |
| --- | ---: |
| Both histories complete | 2,291 |
| Both codes meet the three-month growth test | 1 |
| Usable servicing IDs on every baseline line of both codes | 2,065 |
| Full baseline followed by some missing IDs on each code in each later month | 2 |
| Both growth and this coverage change | 1 |

The December 26, 2026 replay cross-checked the SQL output against independent aggregation from original source cells using the existing Python growth rule. The growth test asks whether each of the three final counts reaches 100 and exceeds four times the median of the first six counts on each code. The missing-ID test counts blank or null values independently of that calculation. A nonblank invalid identifier does not count as missing or as usable.
