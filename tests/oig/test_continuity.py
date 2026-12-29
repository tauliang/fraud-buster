import json

from peer_helpers import database, npi, subject

from fraud_buster.oig.continuity import run


def _calendar(db, count=31):
    db.execute("""
        create table editions as
        select source, date '2025-01-01' known_at, date '2025-02-01' as_of,
            date '2022-01-01' preliminary_from, repeat('a',64) sha256
        from unnest(['hcpcs','enrollment','oig']) e(source)
    """)
    db.execute("""
        insert into hcpcs
        select ?, null, '99214', strftime(d, '%Y-%m'), 12, 12, 40
        from (select date '2020-01-01'+to_months(i::int) d from range(?) t(i))
    """, [npi(100), count])


def test_cohort_requires_available_months_and_distinguishes_roles_and_zero():
    with database() as db:
        _calendar(db)
        lead = subject(db, event="2020-07-20")
        other = subject(db, 2, "2020-07-02")
        subject(db, 3, "2020-07-05")
        db.execute("update leads set wvrstate='NY' where tag='O03'")
        db.execute("insert into hcpcs select ?, ?, '99213', claim_from_month, 16, 12, 0 "
                   "from hcpcs", [lead, lead])
        db.executemany("insert into hcpcs values (?,?,'99213',?,16,12,10)", [
            (npi(100), other, mo) for mo in ("2020-06", "2020-08", "2020-09")
        ])
        db.executemany("insert into enrollment values (?,'TN',?,?,null,?,null)", [
            (lead, "69", "2021-12-26", "INDIVIDUAL - Physician"),
            (lead, "69", "2021-12-26", "INDIVIDUAL - Physician"),
            (lead, "03", "2020-01-01", "FACILITY - Facility"),
            (lead, "05", "2020-01-01", "INDIVIDUAL - Physician"),
        ])
        result = run(db)
        assert all(npi(i) not in json.dumps(result) for i in (1, 2, 3, 100))
        first, second = result["O01"], result["O02"]
        cohort = first["cohort"]
        assert cohort["references"] == cohort["eligible"] == cohort["visible"] == 2
        assert cohort["full12"] == cohort["full24"] == 1 and cohort["eligible24"] == 2
        assert first["billing_months"] == first["servicing_months"] == first["visible_months"] == 24
        assert first["both_months"] == 24
        assert first["monthly"][6]["period"] == "boundary"
        assert first["monthly"][7]["lines"] == 16 and first["monthly"][7]["zero_totals"] == 1
        assert first["license"]["lines"] == 7*16
        assert first["license"]["months"] == first["license"]["preliminary"] == 7
        assert first["license"]["facility_months"] == first["license"]["encounter_months"] == 7
        assert first["pattern"] == "uninterrupted"
        assert second["pattern"] == "short_tail" and second["billers_continuing"] == 1
        assert second["servicing_months"] == 2 and second["billing_months"] == 0
        assert second["monthly"][9]["lines"] is None
        assert second["monthly"][9]["visibility"] == "not_published"
        assert second["editions"]["oig"]["known_at"] == "2025-01-01"


def test_transport_compares_same_window_and_checks_later_rows_in_either_role():
    with database() as db:
        _calendar(db, 6)
        lead = subject(db, event="2019-02-01")
        db.executemany("insert into hcpcs values (?,?,'A0100',?,?,12,60)", [
            (b, b, m, n) for b in [lead, npi(2), npi(3), npi(4)]
            for m, n in (("2020-01", 99), ("2020-02", 98), ("2020-03", 47))
        ])
        db.execute("insert into enrollment(npi) values (?)", [npi(4)])
        db.execute("insert into hcpcs values (?,?,'99214','2020-04',13,13,20)", [npi(4), npi(2)])
        result = run(db)["O01"]
        assert result["pattern"] == "left_censored"
        transport = result["transport"]
        assert transport["months"] == 3 and transport["lines"] == 244
        assert transport["previous_lines"] == 98 and transport["last_lines"] == 47
        assert transport["peers"] == 3 and transport["no_enrollment"] == 2
        assert transport["no_return"] == 1 and transport["later_months"] == 3
        assert "no_pre_period" in result["limitations"]


def test_missing_source_month_and_short_followup_do_not_count_as_observed_zero():
    with database() as db:
        _calendar(db, 18)
        db.execute("delete from hcpcs where claim_from_month='2020-09'")
        lead = subject(db, event="2020-07-10")
        db.execute("insert into hcpcs values (?,null,'A0100','2020-10',18,12,0)", [lead])
        result = run(db)["O01"]
        assert result["cohort"]["eligible"] == 0
        assert result["pattern"] == "delayed_reappearance"
        assert "incomplete_followup" in result["limitations"]
        assert result["monthly"][8]["visibility"] == "source_gap"
        assert result["monthly"][9]["missing_servicer"] == 1
        assert result["monthly"][9]["zero_totals"] == 1


def test_empty_release_and_absent_editions():
    with database() as db:
        subject(db)
        result = run(db)["O01"]
        assert result["monthly"] == [] and result["pattern"] == "unobserved"
        assert "unknown_edition" in result["limitations"]
        assert result["cohort"]["references"] == 0


def test_interruption_and_followup_end_are_explicit():
    with database() as db:
        _calendar(db, 10)
        db.execute("alter table leads add column kind varchar default 'entity'")
        lead = subject(db, event="2020-07-10")
        db.executemany("insert into hcpcs values (?,?,'A0130',?,12,12,60)", [
            (lead, lead, m) for m in ("2020-08", "2020-10")
        ])
        case = run(db)["O01"]
        assert case["pattern"] == "interrupted"
        assert case["transport"]["returned"] is None and case["transport"]["no_return"] is None
        assert case["transport"]["previous_lines"] is None
        assert "incomplete_followup" in case["limitations"]
