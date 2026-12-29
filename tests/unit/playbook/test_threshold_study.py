import subprocess
import sys
from copy import deepcopy

import pytest

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.playbook import threshold_study as study
from fraud_buster.playbook.comparison import Change
from fraud_buster.playbook.thresholds import Run


def test_review_api_does_not_import_optional_ranking_packages():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
sys.modules['sklearn'] = sys.modules['threadpoolctl'] = None
from fraud_buster.playbook import compare_routes, threshold_study
assert 'fraud_buster.playbook.ranks' not in sys.modules
""",
        ],
        check=True,
    )


def change(n, category):
    months = ("2021-11", "2021-12", "2022-01")

    def run(dates):
        return Run(n, "T1021", dates, tuple(n + m for m in dates))

    original = run(months)
    return Change(
        original,
        {
            "retained": (original,),
            "lost": (),
            "split": (run(months[:1]), run(months[-1:])),
        }[category],
        "unknown",
    )


def seal(sample):
    data = {k: v for k, v in sample.items() if k != "sample_id"}
    return data | dict(sample_id=canonical_id(study.KIND, data))


@pytest.fixture
def example():
    frame = [change("x", "lost"), change("y", "retained"), change("z", "split")]
    sample = study.sample(frame, {"y": "org", "z": "org"}, [], 88, 3, 1)
    plan = seal(
        sample
        | dict(
            kind=study.KIND,
            synthetic=False,
            stop=dict(max_seconds_per_method=200, minimum_entities=1),
            corroboration={o: {"dated": "2023-01-02"} for o in sample["observations"]},
        )
    )
    evidence = {
        o: dict(
            seconds=60,
            outcomes=["supported_concern"] * 2,
            reviewers=["one", "two"],
            corroborated=True,
        )
        for o in plan["observations"]
    }
    return plan, evidence


def test_missed_lead_is_visible_but_cannot_promote(example):
    plan, evidence = example
    assert plan["draws"]["candidate"]["collapsed"] == 1
    assert plan["draws"]["candidate"]["probability_by_multiplicity"] == {"1": 1, "2": 1}
    assert len(plan["overlapping_episodes"]) == 2 and plan["overlapping_entities"] == [
        "org"
    ]
    report = study._summarize(plan, evidence)
    assert report["sampled_lost_leads"]["supported_concerns"] == 1
    assert report["diagnostics"]["lost"]["supported_concerns"] == 1
    assert report["queues"]["candidate"]["supported_concerns"] == 1
    assert report["queues"]["baseline"]["supported_concerns"] == 2
    assert report["queues"]["candidate"]["supported_per_hour"] == 30
    assert report["unique_work"]["seconds"] == 180
    assert report["live_cutoff"] == 4 and not report["promotion_allowed"]
    plan["stop"]["max_seconds_per_method"] = 3600
    with pytest.raises(IntegrityFailure):
        study._summarize(plan, evidence)


def test_known_omissions_and_gaps():
    frame = [
        change("a", "retained"),
        change("b", "lost"),
        change("c", "retained"),
        change("d", "split"),
    ]
    result = study.sample(frame, {"a": "group", "b": "group"}, ["a"], 42, 1, 1)
    assert result == study.sample(
        list(reversed(frame)), {"a": "group", "b": "group"}, ["a"], 42, 1, 1
    )
    assert (
        result["excluded_episodes"] == 2 and result["draws"]["lost"]["shortfall"] == 1
    )
    assert result["draws"]["candidate"]["probability_by_multiplicity"][
        "2"
    ] == pytest.approx(2 / 3)
    assert result["draws"]["baseline"]["probability_by_multiplicity"] == {"1": 0.5}
    assert not study.sample(frame, {}, list("abcd"), 5, 1, 1)["observations"]
    assert study._measurements([], {}) is None


@pytest.mark.parametrize(
    "patch,key",
    [
        (dict(outcomes=[], seconds=12), "pending"),
        (dict(outcomes=["supported_concern", "explained"]), "unresolved"),
        (dict(corroborated=False), "missing_corroboration"),
        (dict(seconds=0), "zero_time"),
        (dict(reviewers=["alias", "alias"]), "unavailable"),
        (dict(excluded=["later_correction"]), "unavailable"),
    ],
)
def test_incomplete_results_stay_unmeasured(example, patch, key):
    plan, evidence = example
    obs = plan["draws"]["lost"]["parents"][0]
    evidence[obs].update(patch)
    report = study._summarize(plan, evidence)
    assert report["status"] == "unmeasured"
    assert report["diagnostics"]["lost"][key] == 1
    assert report["queues"]["baseline"]["seconds"] == 120 + patch.get("seconds", 60)
    assert report["queues"]["candidate"]["supported_per_hour"] is None


def test_ineligible_studies_and_late_facts(example):
    plan, evidence = example
    assert study._summarize(plan, {})["unique_work"]["unavailable"] == 3
    plan = deepcopy(plan)
    plan["corroboration"] = {}
    plan["stop"].update(max_seconds_per_method=119, minimum_entities=2)
    plan["draws"]["lost"]["shortfall"] = 1
    report = study._summarize(seal(plan), evidence)
    assert set(report["reasons"]) == {
        "sample_shortfall",
        "insufficient_entities",
        "incomplete_evidence",
        "budget_exceeded",
        "insufficient_support",
    }
    assert report["sampled_lost_leads"]["supported_concerns"] == 0
    with pytest.raises(IntegrityFailure):
        study._summarize(seal(plan), {"unselected": {}})
