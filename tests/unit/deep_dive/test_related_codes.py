"""Pair discovery on unrelated code families and service periods."""

from copy import deepcopy

import pytest
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive.related_codes import assess, discover, episodes
from fraud_buster.detection.growth import month_index, month_name
from fraud_buster.detection.registry import resolve_rule

RULE = resolve_rule("R001", dict(implementation_commit="d" * 40))


def history(mapping, *, start="2020-10", subject="example", anchor="X"):
    codes = {}
    for code, counts in mapping.items():
        codes[code] = []
        for i, value in enumerate(counts):
            n, k = value if isinstance(value, tuple) else (value, value)
            month = month_name(month_index(start) + i)
            digest = (
                canonical_id(
                    "example", dict(subject=subject, code=code, month=month, lines=n)
                )
                if n is not None
                else None
            )
            codes[code].append(
                dict(
                    month=month,
                    follow_up=i >= 9,
                    released_lines=n,
                    identified_lines=k,
                    source_digest=digest,
                )
            )
    fields = dict(
        source_sha256="a" * 64,
        revision_id="b" * 64,
        classification="synthetic",
        start_month=start,
        end_month=month_name(month_index(start) + 8),
        codes=codes,
    )
    return fields | dict(
        history_id=canonical_id("hcpcs_history", fields), anchor=anchor, locators={}
    )


def test_find_partial_loss_without_preselecting_a_companion():
    a = [20] * 6 + [(100, 0)] * 3 + [(101, 1)]
    b = [10] * 6 + [(748, 48), (1268, 0), (908, 0), (102, 102)]
    h = history({"X": a, "Z": b, "A": [100] * 10})
    before = deepcopy(h)
    (pair,) = discover(h, RULE)
    assert pair["companion"] == "Z" and pair["codes"] == ["X", "Z"]
    assert pair["growth"]["Z"]["baseline_median"] == 10
    assert pair["growth"]["X"]["monthly_passes"] == [True] * 3
    assert pair["onset"] == "2021-04"
    x, z = [pair["attribution"][c] for c in pair["codes"]]
    assert x["pattern"] == "complete_loss" and z["pattern"] == "partial_loss"
    assert x["recovery"] == "partial" and z["recovery"] == "full"
    assert z["first_loss"] == "2021-04" and z["first_recovery"] == "2021-07"
    assert (
        z["months"][6]["identified_lines"] == 48
        and z["months"][6]["released_lines"] == 748
    )
    (other,) = discover(h | dict(anchor="Z"), RULE)
    assert other["episode_id"] == pair["episode_id"] and other["companion"] == "X"
    assert h == before and pair == discover(h, RULE)[0]
    assert len(episodes([pair, other, pair])) == 1


@pytest.mark.parametrize(
    "counts,expected",
    [
        ([25] * 6 + [100] * 3, False),
        ([25] * 6 + [101] * 3, True),
        ([10] * 6 + [100, 100, 99], False),
        ([10] * 6 + [100] * 3, True),
        ([10] * 6 + [100, None, 100], False),
        ([0] * 6 + [100] * 3, False),
        ([100] * 6 + [(100, 0)] * 3, False),
        ([10] * 6 + [90, 100, 100, 100], False),
    ],
)
def test_existing_growth_rule_is_unchanged(counts, expected):
    h = history({"X": [10] * 6 + [100] * 3, "Y": counts})
    assert bool(discover(h, RULE)) == expected


@pytest.mark.parametrize(
    "counts,pattern",
    [
        ([(10, 0)] * 6 + [(100, 0)] * 3, "persistent_absence"),
        ([10] * 6 + [101, (105, 0), (110, 0)], "delayed_loss"),
        ([10] * 6 + [101, 105, 110], "stable"),
        ([(10, 5)] * 6 + [101, (105, 0), (110, 0)], "mixed"),
        ([10] * 5 + [0, 101, 105, 110], "incomplete"),
    ],
)
def test_attribution_is_independent_of_growth(counts, pattern):
    (pair,) = discover(history({"X": [10] * 6 + [101] * 3, "Y": counts}), RULE)
    assert pair["attribution"]["Y"]["pattern"] == pattern


def test_flat_reallocation_is_distinct_from_joint_growth():
    h = history({"X": [10] * 6 + [100] * 3, "Y": [100] * 6 + [10] * 3})
    assert discover(h, RULE) == []
    assert assess(h, RULE, "Y")["kind"] == "flat_combined_volume"
    gap = history({"X": [10] * 6 + [100] * 3, "Y": [100] * 6 + [10, None, 10]})
    assert assess(gap, RULE, "Y")["kind"] == "incomplete"
    assert (
        assess(history({"X": [10] * 6 + [100] * 3, "Y": [10] * 9}), RULE, "Y")["kind"]
        == "no_joint_growth"
    )
    with pytest.raises(ValueError):
        assess(h, RULE, "X")


def test_overlapping_windows_are_counted_once_per_biller_and_pair():
    def scan(start, n, subject="example"):
        return discover(history({"X": n, "Y": n}, start=start, subject=subject), RULE)[
            0
        ]

    first = scan("2018-01", [10] * 6 + [100] * 3)
    second = scan("2018-02", [10] * 5 + [100] * 4)
    later = scan("2020-01", [10] * 6 + [100] * 3)
    unrelated = scan("2018-02", [10] * 5 + [100] * 4, "unrelated")
    grouped = episodes([second, first, first, later, unrelated])
    assert len(grouped) == 3
    (merged,) = [g for g in grouped if len(g["window_ids"]) == 2]
    assert merged["released_lines"] == 800
    assert grouped == episodes([first, second, later, unrelated])


def test_changed_inputs_and_threshold_are_rejected():
    h = history({"X": [10] * 6 + [100] * 3, "Y": [20] * 6 + [100] * 3})
    with pytest.raises(IntegrityFailure):
        discover(
            h,
            resolve_rule(
                "R001", dict(implementation_commit="d" * 40, ratio_multiplier="6")
            ),
        )
    h["codes"]["X"][0]["released_lines"] = 4
    with pytest.raises(IntegrityFailure):
        discover(h, RULE)


def test_discovery_never_promotes_a_non_trigger_or_counts_later_lines():
    initial = [10] * 6 + [(100, 0)] * 3
    h = history({"X": [10] * 9, "Y": initial})
    assert discover(h, RULE) == []
    assert episodes([assess(h, RULE, "Y")]) == []
    (short,) = discover(history({"X": initial, "Y": initial}), RULE)
    (long,) = discover(
        history({"X": initial + [None, 101], "Y": initial + [None, 101]}), RULE
    )
    assert long["episode_id"] == short["episode_id"]
    assert episodes([long, short])[0]["released_lines"] == 600
    assert long["attribution"]["X"]["first_recovery"] == "2021-08"
    with pytest.raises(IntegrityFailure):
        discover(history({"X": initial, "Y": initial[:8]}), RULE)
