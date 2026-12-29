"""Adversarial monthly histories without an archived input."""

import duckdb
import pytest

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.deep_dive import source
from fraud_buster.detection.growth import month_index, month_name
from fraud_buster.detection.registry import resolve_rule


MONTHS = [month_name(month_index("2022-06") + i) for i in range(9)]
RULE = resolve_rule("R001", dict(implementation_commit="d" * 40))


@pytest.mark.parametrize("i", [6, 7, 8])
def test_each_month_must_be_strictly_over_four_medians_and_clear_floor(i):
    counts = dict(zip(MONTHS, source.COUNTS, strict=True))
    source._check_screen(counts, RULE)
    with pytest.raises(IntegrityFailure, match="trigger did not pass"):
        source._check_screen(counts | {MONTHS[i]: 314}, RULE)
    # At 315 R001 passes. The independent historical count check still rejects it.
    with pytest.raises(IntegrityFailure, match="Monthly counts differ"):
        source._check_screen(counts | {MONTHS[i]: 315}, RULE)
    small = dict.fromkeys(MONTHS[:6], 20) | dict.fromkeys(MONTHS[6:], 100)
    with pytest.raises(IntegrityFailure, match="Monthly counts differ"):
        source._check_screen(small, RULE)
    with pytest.raises(IntegrityFailure, match="trigger did not pass"):
        source._check_screen(small | {MONTHS[i]: 99}, RULE)
    del counts[MONTHS[i]]
    with pytest.raises(IntegrityFailure, match="Incomplete"):
        source._check_screen(counts, RULE)


def test_invalid_id_null_cell_empty_denominator_and_missing_month_are_distinct():
    rows = [
        dict(
            billing_npi="anonymous",
            source_revision_id="fake",
            hcpcs="97530",
            physical_ordinal=i,
            service_month=MONTHS[i],
            released_lines=count,
            row_group=0,
            row_in_group=i,
            servicing_npi=servicing,
        )
        for i, (servicing, count) in enumerate([("invalid", 12), (None, 36), ("", 0)])
    ]
    history = source._monthly(rows)
    assert history["pattern"] == "incomplete"
    invalid, missing, zero, absent = history["months"][:4]
    assert invalid["invalid_lines"] == 12 and invalid["missing_id_lines"] == 0
    assert missing["status"] == "none" and missing["coverage"] == 0
    assert missing["missing_id_lines"] == 36 and missing["invalid_lines"] == 0
    assert missing["over_prior_month"] == 3
    assert zero["status"] == "unavailable" and zero["coverage"] is None
    assert absent["status"] == "missing" and absent["released_lines"] is None
    assert absent["over_prior_month"] is None and absent["invalid_lines"] is None


def test_unique_selection_rejects_gaps_and_ties_before_count_matching():
    with duckdb.connect() as db:
        db.execute("CREATE TABLE episodes(billing_npi VARCHAR,hcpcs VARCHAR,first_end DATE)")
        db.execute("""CREATE TABLE monthly(billing_npi VARCHAR,hcpcs VARCHAR,service_month VARCHAR,
                   period_status VARCHAR,known_role_fraction DOUBLE,released_lines INTEGER)""")

        def add(person, code="97530", first="2023-02-01", period="primary_2018_2023", fraction=1):
            db.execute("INSERT INTO episodes VALUES (?,?,?)", [person, code, first])
            db.executemany(
                "INSERT INTO monthly VALUES (?,?,?,?,?,?)",
                [
                    (person, code, month, period, fraction if i < 6 else 0, i)
                    for i, month in enumerate(MONTHS)
                ],
            )

        add("later", first="2023-03-01")
        add("prefix", code="97530X")
        add("mixed", fraction=0.75)
        add("other", period="preliminary_2024")
        with pytest.raises(IntegrityFailure, match="No first-window"):
            source._candidate(db)
        add("selected")
        assert source._candidate(db) == ("selected", dict(zip(MONTHS, range(9), strict=True)))
        add("another")
        db.execute("UPDATE monthly SET released_lines=50 WHERE billing_npi='another'")
        with pytest.raises(IntegrityFailure, match="Ambiguous"):
            source._candidate(db)
        db.execute("DELETE FROM monthly WHERE service_month='2022-06'")
        with pytest.raises(IntegrityFailure, match="Missing or duplicate"):
            source._candidate(db)
