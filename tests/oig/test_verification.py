import pytest

from peer_helpers import database, npi, subject

from fraud_buster.oig.verification import verify, verify_growth


def test_growth_requires_nine_complete_months_and_preserves_exact_threshold(tmp_path):
    with database() as db:
        rows = []
        for b in (npi(1), npi(2), npi(3), npi(4), "invalid"):
            for i in range(1, 10):
                if b == npi(3) and i == 2:
                    continue
                n = (25 if b == npi(2) else 24) if i < 7 else 100
                row = (b, b, "99213", f"2020-{i:02}", n, 12, 0)
                rows.append(row)
                if b == npi(4) and i == 1:
                    rows.append(row)
        db.executemany("insert into hcpcs values (?,?,?,?,?,?,?)", rows)
        growth = verify_growth(db)
        assert growth["alerts"] == 1 and growth["historical"] is False
        db.execute("set temp_directory=?", [str(tmp_path)])
        with pytest.raises(ValueError, match="growth"):
            verify_growth(db, historical=True)


def _case(db):
    lead = subject(db, event="2020-01-03")
    db.execute("""
        create table editions as select 'hcpcs' as source, date '2021-01-01' preliminary_from,
            repeat('a',64) sha256;
        alter table hcpcs add column file_row_number bigint;
    """)
    db.executemany(
        "insert into hcpcs values (?,?,'99213',?,24,20,?,?)",
        [
            (lead, lead, "2020-01", 0, 1),
            (lead, lead, "2020-05", 10, 2),
            (npi(2), lead, "2020-06", 0, 3),
            (lead, None, "2021-04", 100, 4),
            (npi(2), npi(3), "2020-06", 200, 5),
        ],
    )
    return {
        "O01": {
            "views": {"narrow": {"rows": 1, "lines": 24}},
            "requests": {
                "locators": [
                    {
                        "ordinal": 2,
                        "role": "both",
                        "month": "2020-05",
                        "code": "99213",
                        "sha256": "a" * 64,
                        "lines": 24,
                        "cents": 1000,
                        "grade": "earlier",
                        "source": "hcpcs",
                    }
                ],
                "selected": 1,
                "source_rows": 3,
                "draft": {"sent": False},
            },
        }
    }


def test_ordinal_census_and_narrow_view_do_not_expand_shared_biller():
    with database() as db:
        evidence = _case(db)
        receipt = verify(db, evidence)
        assert receipt["packets"] == receipt["locators"] == 1
        assert receipt["rows"] == 3 and receipt["lines"] == 72
        assert receipt["narrow_rows"] == receipt["narrow_leads"] == 1
        assert receipt["narrow_lines"] == 24
        assert receipt["rows_sha256"] == verify(db, evidence)["rows_sha256"]
        with pytest.raises(ValueError, match="historical"):
            verify(db, evidence, historical=True)


def test_independent_source_read_catches_shifted_ordinal():
    with database() as db:
        evidence = _case(db)
        db.execute("update hcpcs set file_row_number=100 where file_row_number=2")
        with pytest.raises(ValueError, match="physical"):
            verify(db, evidence)


@pytest.mark.parametrize(
    "damage", ["duplicate", "role", "hash", "sent", "count", "packet"]
)
def test_packet_and_locator_drift_is_rejected(damage):
    with database() as db:
        evidence = _case(db)
        packet = evidence["O01"]["requests"]
        if damage == "duplicate":
            packet["locators"] *= 2
            packet["selected"] = 2
        elif damage == "role":
            packet["locators"][0]["role"] = "servicing"
        elif damage == "hash":
            packet["locators"][0]["sha256"] = "b" * 64
        elif damage == "sent":
            packet["draft"]["sent"] = True
        elif damage == "count":
            packet["source_rows"] += 1
        else:
            evidence.clear()
        with pytest.raises(ValueError, match="Replay drift"):
            verify(db, evidence)


def test_historical_controls_fail_on_peer_drift():
    # Exercise the masked comparison contract independently of raw HHS files.
    from fraud_buster.oig.verification import _controls

    case = {f"O{i:02}": {} for i in range(1, 12)}
    case["O01"]["continuity"] = dict(
        cohort=dict(
            references=7169,
            eligible=2581,
            visible=45,
            full12=2,
            eligible24=32,
            full24=2,
        ),
        transport=dict(
            lines=74955,
            months=31,
            previous_lines=1648,
            last_lines=1024,
            peers=358,
            no_enrollment=88,
            no_return=1,
        ),
    )
    case["O02"]["continuity"] = dict(servicing_months=34, full12=True, full24=True)
    case["O02"]["network"] = dict(transitions=[dict(both=34, next_ids=36)])
    case["O03"]["homecare"] = dict(
        rows=7,
        lines=3348,
        positive=7,
        blank=7,
        preliminary=7,
        aligned_intervals=1,
        exclusive_months=7,
        billers=6180,
        with_history=5463,
        status72=29,
        conflicting=29,
        peers=114,
        median=28.71,
        peer_median=30.48,
        alignment=dict(ids=29, aligned=28),
    )
    case["O04"]["continuity"] = dict(
        billing_months=43,
        full12=True,
        full24=True,
        license=dict(months=13, lines=3626, preliminary=12),
    )
    case["O05"]["network"] = dict(reciprocal_pairs=1)
    case["O06"]["dental"] = dict(
        episodes=[
            dict(
                rows=21,
                codes=14,
                lines=2361,
                doubles=16,
                double_lines=2004,
                matched=dict(peers=697, max_doubles=2),
                windows=dict(
                    same=dict(windows=178086, ids=9474, count_met=0),
                    distinct=dict(both_met=2),
                ),
                rates=dict(peers=1, codes=14, single_on_double=10),
                smaller=dict(all_doubled=1),
                proxy=dict(
                    focus=dict(rows=1054, doubles=18),
                    adjacent=dict(rows=2050, doubles=3),
                    next_year=dict(rows=1073, doubles=0),
                ),
            )
        ]
    )
    case["O07"]["continuity"] = dict(pattern="short_tail", billers_continuing=1)
    case["O08"]["network"] = dict(relationships=[dict(missing_lines=614)])
    case["O09"]["administrative"] = dict(
        prior_drug_lines_after_revocation=400, post_cents=0
    )
    case["O10"]["network"] = dict(single_month=True)
    case["O11"]["administrative"] = dict(post_lines=14, active_end_on_action=True)
    _controls(case)
    case["O03"]["homecare"]["peers"] += 1
    with pytest.raises(ValueError, match="historical controls"):
        _controls(case)
