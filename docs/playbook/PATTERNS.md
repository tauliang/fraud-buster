# Comparing billing patterns

Run these offline checks on **one pinned revision and rule version at a time**. Keep provider-level results, matched sets and input records outside Git. In the repository root, use `PYTHONPATH=src .venv/bin/python` for this synthetic example.

```python
from fraud_buster.playbook.patterns import ShiftPlan, substitution

plan = ShiftPlan(end="2022-06", as_of="2022-06-30", block_months=3, tolerance_pct=5)
mapping = dict(status="qualified", known_at="2022-01-01", families=[
    dict(code=c, family="example", start="2022-01", end=None) for c in "AB"])
billers = ["1000000004", "1000000012", "1000000020"]
rows = [
    dict(billing_npi=b, hcpcs=c, service_month=f"2022-{m:02}",
         released_lines=100 + (30 if c == "A" else -30) * (b == billers[0] and m > 3))
    for b in billers for c in "AB" for m in range(1, 7)]
result = substitution(rows, mapping, plan=plan, billing_npi=billers[0], rising="A", falling="B")
assert result["status"] == "isolated_shift"
print(result["counts"])
```

## Decisions and evidence

Use `HYPOTHESES` for each pattern’s alternatives, evidence owner, minimum independent record, remaining gaps and disconfirming evidence. Require payer-specific adjudication, adjustments and reversals before any payment conclusion. These comparisons cannot establish intent, loss or coordination.

- **Retain growth as a descriptive baseline.** The 2018–2023 screen has 73,466 windows. It measures released lines. Check the encounter and submission ledger for delayed reporting.
- **Defer substitution.** Require a qualified family reference known at the cutoff, start month inclusive and end month exclusive. Each family code must appear once per biller-month throughout both blocks. The family total and the imbalance between gains and declines must each change by at most 5% of baseline family lines by default. Compare at least two complete peers. Half or more shifting suggests a coding change. Check any independently documented consolidation. The example gives one shift among three complete billers. Real coding-policy applicability remains open.
- **Defer turnover.** Pass first windows keyed by `billing_npi, hcpcs, first_end` to `turnover(episodes, monthly, edges)` with complete monthly feature rows and observed edge rows. Require full servicing identity and exact line reconciliation for all nine months. Exclude self-links and blocks with fewer than two distinct servicing NPIs. Among 6,264 eligible episodes on the pinned snapshot, disjoint servicing sets occurred 42 times between the first two quarters and 16 times between the next two, with one episode in both counts. Check dated rosters for transfers.
- **Defer synchronized changes.** Use `synchronized_changes(edges, monthly=monthly, plan=SyncPlan(end="2022-09"), hcpcs="A", expected_edges=n)`. Supply the predeclared edge count, source and target global degrees, and a pinned `source_ref` per observed edge. Default checks require a stable neighborhood of two to five billers. At least two of the same billers below the growth trigger must show 5–40% monthly link increases together in at least two of the last three months. Compare disjoint same-degree hubs, 99 seeded date shuffles and common reporting changes. The synthetic test has one repeated change among three hubs. Check batch logs. Incomplete scopes withhold interpretation. This scoped analysis leaves the blocked national graph unresolved.

## Separate comparison

Apply `turnover` separately to development windows and to fresh first windows plus unflagged candidate windows. Freeze `selection = freeze_holdout(development, sample, development_end="2021-12")` before `compare_holdout(selection, sample)`. Save the selection digest and definitions alongside the input hashes. Exclude overlapping service periods and previously observed billing or servicing identities. Include the original boolean `flagged` on each candidate. Take one eligible window per biller, flagged first. A biller with a growth flag cannot provide a control on another code, even if the flagged window lacks usable servicing identities. Match without replacement by exact code, end month, complete coverage and closest six-month baseline lines within 10%. Report unmatched counts and marginal Wilson 95% intervals. A missing comparison stays unavailable. Synthetic comparisons test behavior and supply no evidence of real-world effectiveness.

### What the 2024 replay could test

Call `fraud_buster.playbook.holdout.holdout(db, features, edges)` with a DuckDB connection and the verified feature and edge partition paths from the pinned replay. The September–December endpoints have nine full months after December 2023. The [prior campaign](../investigations/tryharder/README.md) already screened this preliminary release, so independent validation remains unavailable.

After excluding billers seen in either role during development, the replay retained 14,377 candidate windows, including 22 first growth flags. Of these windows, 646 lacked full identity coverage, 6,191 had self-links and 4,541 had too few distinct partners. Only four of the 2,999 eligible windows were flagged. **All four shared servicing identifiers with development.** Removing 2,932 windows with prior identities and 49 repeated biller observations left 18 controls and zero matched pairs. Turnover rates and uncertainty for a matched comparison remain unavailable. Keep this check out of ranking until a fresh release supports both groups.
