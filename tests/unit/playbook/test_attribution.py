from copy import deepcopy

import pytest
from provider_fixture import provider_input as provider_input
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.evidence import provider
from fraud_buster.playbook import attribution as a
from fraud_buster.playbook.exhibits import timeline


def cells(i, pairs):
    return [
        dict(
            service_month=f"2019-{i:02}",
            billing_npi="1234567893",
            hcpcs="X",
            servicing_npi=k,
            released_lines=v,
            source_revision_id="release",
            source_row_id=str(i * 10 + j),
            physical_ordinal=i * 10 + j,
            row_group=i,
            row_in_group=j,
        )
        for j, (k, v) in enumerate(pairs)
    ]


def test_coverage_is_weighted_and_calendar_explicit():
    rows = cells(1, [("bad", 900), ("1003000126", 50), ("1999999984", 50)]) + cells(
        2, [(None, 0)]
    )
    entries = a.history(rows, "2019-09")
    jan, feb, mar, *_ = entries["months"]
    assert (jan["coverage"], jan["identified_lines"], jan["status"]) == (
        0.1,
        100,
        "partial",
    )
    assert jan["source"]["cell_count"] == 3 and jan["source"]["ordinal"] == 10
    assert (
        feb["status"] == "unavailable"
        and feb["coverage"] is None
        and feb["released_lines"] == 0
    )
    assert (
        mar["status"] == "missing"
        and mar["released_lines"] is None
        and mar["source"] is None
    )
    assert len(entries["months"]) == 9 and entries["pattern"] == "incomplete"
    assert a.history(rows[::-1], "2019-09") == entries
    for altered in [
        rows + [rows[0]],
        rows + [rows[0] | {"billing_npi": "other"}],
        [rows[0] | {"released_lines": -1}],
        [rows[0] | {"source_revision_id": "other"}, rows[1]],
    ]:
        with pytest.raises(IntegrityFailure):
            a.history(altered, "2019-09")


@pytest.mark.parametrize(
    "pattern,ids",
    [
        ("persistent_absence", "0000000000"),
        ("loss_at_onset", "1111110000"),
        ("mixed", "1010101111"),
        ("complete", "1111111111"),
    ],
)
def test_two_overlapping_windows_keep_history_and_rule(provider_input, pattern, ids):
    rows = [
        cells(i, [("1234567893" if flag == "1" else None, 20 if i <= 6 else 140)])[0]
        for i, flag in enumerate(ids, 1)
    ]

    def build(**kw):
        return timeline(
            rows,
            {"npi": "1234567893", "code": "X"},
            provider_input["rule"],
            "2019-09",
            **kw,
        )

    old = build(version=1)
    result = build()
    assert result["version"] == 2 and old["version"] == 1
    first, second = result["windows"]
    assert first["attribution"]["pattern"] == pattern
    assert first["attribution"]["months"][1:] == second["attribution"]["months"][:-1]
    assert first["attribution"]["months"][-1]["coverage"] == first["coverage"]
    assert first["attribution"]["months"][-1]["status"] == (
        "full" if ids[8] == "1" else "none"
    )
    for current, previous in zip(result["windows"], old["windows"], strict=True):
        assert {k: v for k, v in current.items() if k != "attribution"} == previous
    with pytest.raises(ValueError):
        build(version=99)


def test_independently_reproduce_old_and_new_dossiers(provider_input, monkeypatch):
    bundle = provider.build_provider_dossier(**provider_input, include_exhibits=True)
    assert provider.verify_provider_dossier(bundle)
    damaged = deepcopy(bundle)
    damaged["episode"]["windows"][0]["attribution"]["months"][0]["identified_lines"] = 0
    assert not provider.verify_provider_dossier(damaged)
    old = provider._exhibits
    with monkeypatch.context() as m:
        m.setattr(provider, "_exhibits", lambda *args: old(*args, version=1))
        legacy = provider.build_provider_dossier(
            **provider_input, include_exhibits=True
        )
    assert provider.verify_provider_dossier(legacy)
    assert bundle["dossier_id"] != legacy["dossier_id"]
    assert (
        provider.build_provider_dossier(**provider_input, include_exhibits=True)
        == bundle
    )
    with monkeypatch.context() as m:
        m.setattr(
            provider, "_exhibits", lambda *args, **kw: {"episode": damaged["episode"]}
        )
        assert not provider.verify_provider_dossier(bundle)


def test_first_window_replay_and_gaps(tmp_path, monkeypatch):
    from fraud_buster.playbook import verify as v
    import pyarrow as pa
    import pyarrow.parquet as pq

    monkeypatch.setattr(v, "validate_manifest", lambda m: m)
    monkeypatch.setattr(v, "checked_files", lambda root, parts, count: parts)
    monkeypatch.setattr(
        v,
        "EXPECTED",
        dict(
            growth=dict(windows=2, episodes=1, billers=1, ambiguous=2),
            preliminary_windows=0,
        ),
    )
    feature = []
    for j in range(10):
        feature.append(
            dict(
                service_month=f"2020-{j + 1:02d}",
                billing_npi="b",
                hcpcs="X",
                observation_id=str(j),
                eligibility="evaluable",
                baseline_twice=40,
                minimum_scoring_lines=120,
                known_role_fraction=0.0,
                original_cells=1,
                counterparty_concentration=1.0,
                hypothesis="persistent_growth",
                period_status="primary_2018_2023",
            )
        )
    source = tmp_path / "monthly.parquet"
    flags = tmp_path / "flags.parquet"
    pq.write_table(pa.Table.from_pylist(feature[8:]), flags)

    def save(rows):
        import datetime

        pq.write_table(
            pa.Table.from_pylist(
                [
                    r
                    | dict(
                        period=datetime.date.fromisoformat(r["service_month"] + "-01")
                    )
                    for r in rows
                ]
            ),
            source,
        )

    save(feature)
    folder = tmp_path / "build_root"
    folder.mkdir()
    import json

    (folder / f"features-{v.PROTOCOL}.json").write_text(
        json.dumps(
            dict(
                manifest_id=v.FEATURE_ID,
                state="complete",
                payload=dict(
                    feature_partitions=[str(source)], rule_candidates=[str(flags)]
                ),
            )
        )
    )
    assert a.replay(tmp_path) == dict(
        first_windows=1,
        all_window_gaps=2,
        affected_first_windows=1,
        patterns={"persistent_absence": 1},
    )
    save(feature[1:])
    with pytest.raises(IntegrityFailure, match="Unreconciled"):
        a.replay(tmp_path)
