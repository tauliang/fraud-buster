import json

from peer_helpers import database, npi, subject

from fraud_buster.oig.homecare import run


def _episodes(db):
    lead = subject(db)
    db.execute("""
        create table editions as select 'hcpcs' as source, date '2022-02-01' preliminary_from;
    """)
    db.executemany("insert into hcpcs values (?,?,'T1019',?,?,12,?)", [
        (b, s, month, n, total)
        for month, total in [("2022-02", 21), ("2022-03", 30)]
        for b, s, n in [(lead, "", 24), (npi(2), None, 36), (npi(4), npi(5), 55),
                        (npi(6), None, 42), ("invalid", None, 38)]
    ])
    db.executemany("insert into enrollment(npi,state_cd,enrl_status_cd,enrl_start_dt,enrl_end_dt) "
                   "values (?,?,?,?,?)", [
        (lead, "MN", "72", "2021-01-12", None),
        (lead, "MN", "72", "2021-01-12", None),
        (npi(2), "MN", "72", "2021-01-12", "2022-02-28"),
        (npi(2), "WI", "06", "2022-02-28", "2022-02-28"),
        (npi(4), "MN", "72", "2022-02-02", "2022-03-30"),
    ])
    db.execute("insert into leads(tag,id,event_date) values ('O02',?,date '2021-01-12')", [npi(2)])
    return lead


def test_full_month_eligibility_uses_all_states_and_distinct_accounts():
    with database() as db:
        lead = _episodes(db)
        result = run(db)["O01"]
        assert lead not in json.dumps(result)
        assert result["rows"] == result["months"] == result["blank"] == result["positive"] == 2
        assert result["lines"] == 48 and result["aligned_intervals"] == 1
        assert result["exclusive_months"] == 2 and result["preliminary"] == 2
        assert result["billers"] == 3 and result["with_history"] == 2
        assert result["status72"] == result["conflicting"] == 1
        assert result["peers"] == 1 and result["median"] == 2 and result["peer_median"] == 3
        assert result["alignment"]["ids"] == result["alignment"]["aligned"] == 2
        assert result["final_rows"] == 0 and "await_final_release" in result["limitations"]
        assert result["verify"] and "unidentified_servicer" in result["limitations"]


def test_exception_signal_and_active_overlap_change_interpretation_on_revision():
    with database() as db:
        lead = _episodes(db)
        db.execute("update editions set preliminary_from=null")
        db.execute("update leads set waiverdate='20211201', wvrstate='MN' where tag='O01'")
        db.execute("insert into enrollment(npi,state_cd,enrl_status_cd,enrl_start_dt) "
                   "values (?, 'WI', '01', '2022-02-01')", [lead])
        db.execute("update hcpcs set total_paid=0 where claim_from_month='2022-03'")
        result = run(db)["O01"]
        assert result["positive"] == 1 and result["final_rows"] == 2
        assert result["exclusive_months"] == 0 and "active_overlap" in result["limitations"]
        assert "verify_exception_scope" in result["limitations"]
        assert result["alignment"]["ids"] == 1


def test_corrected_id_missing_evidence_and_incomplete_peer():
    with database() as db:
        lead = _episodes(db)
        db.execute("update hcpcs set billing_provider_npi_num=? where billing_provider_npi_num=?",
                   [npi(10), lead])
        db.execute("drop table editions")
        db.execute("delete from enrollment")
        result = run(db)
        assert "O01" not in result
        actual = result["O02"]
        assert actual["peers"] == 0 and actual["peer_median"] is None
        assert actual["preliminary"] is None and actual["final_rows"] is None
        assert {"revision_unknown", "missing_enrollment", "no_matched_peers"} <= set(actual["limitations"])


def test_mixed_roles_and_absent_target():
    with database() as db:
        assert run(db) == {}
    with database() as db:
        lead = subject(db)
        db.execute("insert into hcpcs values (?,?,'T1019','2022-01',14,12,40)", [lead, npi(3)])
        result = run(db)["O01"]
        assert result["blank"] == 0 and result["median"] is None
        assert "incomplete_blank_panel" in result["limitations"]
