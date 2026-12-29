import json

from peer_helpers import database, npi, subject

from fraud_buster.oig.dental import run


def test_consecutive_panels_include_counterexamples_and_role_controls():
    with database() as db:
        lead = subject(db)
        codes = ["D0120", "D1120", "D1206", *[f"D20{i:02}" for i in range(8)]]
        rows = []
        for month in ["2021-12", "2022-01"]:
            for i, code in enumerate(codes):
                lines = 24 if i < 9 else 23
                for b, s, n in [(lead, lead, lines), (npi(2), npi(2), 12),
                                (npi(3), npi(4), 24), (npi(5), "", 24)]:
                    rows.append((b, s, code, month, n, 12, n * 4.25))
                if i < 5:
                    rows.append((npi(6), npi(6), code, month, 24, 12, 100))
        # Missing January prevents this additional subject month from forming a second pair.
        for month in ["2021-10", "2022-03", "2023-01"]:
            rows.append((npi(7), npi(7), "D1120", month, 24, 12, 10))
        db.executemany("insert into hcpcs values (?,?,?,?,?,?,?)", rows)
        db.executemany("insert into enrollment(npi,state_cd) values (?, 'RI')",
                       [(npi(i),) for i in (1, 2, 6, 7)])
        result = run(db)
        assert all(npi(i) not in json.dumps(result) for i in range(1, 8))
        episode, = result["O01"]["episodes"]
        assert (episode["start"], episode["end"]) == ("2021-12", "2022-01")
        assert episode["rows"] == 22 and episode["lines"] == 524
        assert episode["doubles"] == 18 and episode["double_lines"] == 432
        assert episode["codes"] == 11
        assert len([cell for cell in episode["cells"] if cell["lines"] == 23]) == 4
        assert episode["matched"]["peers"] == 1 and episode["matched"]["max_doubles"] == 0
        assert episode["windows"]["same"]["windows"] == 1
        assert episode["windows"]["distinct"]["both_met"] == 1
        assert episode["windows"]["blank"]["count_met"] == 1
        assert episode["rates"]["peers"] == 1 and episode["rates"]["single_on_double"] == 9
        assert episode["smaller"]["all_doubled"] == 1
        assert episode["proxy"]["focus"] == {"rows": 6, "doubles": 0}
        assert episode["proxy"]["adjacent"] == {"rows": 2, "doubles": 2}
        assert episode["proxy"]["next_year"] == {"rows": 1, "doubles": 1}


def test_zero_denominators_missing_fields_and_gaps_are_not_controls():
    with database() as db:
        lead = subject(db)
        db.executemany("insert into hcpcs values (?,?,'D1120',?,?,?,10)", [
            (lead, lead, "2021-01", 24, 12), (lead, lead, "2021-02", 0, 0),
            (lead, None, "2021-02", 24, 12), (None, lead, "2021-02", 24, 12),
            (lead, lead, "2021-03", 24, 12), (lead, lead, "2021-05", 24, 12),
        ])
        result = run(db)["O01"]
        assert not result["episodes"]
        assert {"zero_denominator", "missing_identifier", "incomplete_panel"} <= set(result["limitations"])


def test_tiny_panel_and_duplicate_grain_do_not_create_positive_support():
    with database() as db:
        lead = subject(db)
        db.executemany("insert into hcpcs values (?,?,'D1120',?,24,12,100)", [
            (lead, lead, "2021-02"), (lead, lead, "2021-03"), (lead, lead, "2021-04"),
            (lead, lead, "2021-04"),
        ])
        result = run(db)["O01"]
        episode, = result["episodes"]
        assert "duplicate_grain" in result["limitations"]
        assert "insufficient_support" in episode["limitations"]
        assert episode["rates"]["peers"] == 0
        assert episode["matched"]["max_doubles"] is None


def test_no_dental_rows():
    with database() as db:
        assert run(db) == {}
