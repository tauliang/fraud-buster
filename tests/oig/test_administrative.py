import json

import duckdb
import pytest

from fraud_buster.oig.administrative import run


@pytest.fixture
def db():
    with duckdb.connect() as db:
        db.execute("""
        create table editions as select source,date '2024-02-01' known_at,date '2024-03-01' as_of
        from unnest(['oig','enrollment','revoked','hcpcs','ndc']) t(source);
        create table leads as select 'T1' tag,'1234567893' id,date '2021-04-23' event_date,'WA' state;
        create table oig as select id npi, state,'20210423' excldate, '0' reindate, '00000000' waiverdate,
           '' wvrstate,0 ref_ord, 'Hidden Name' firstname from leads;
        create table revoked as select id npi,state state_cd,date '2020-01-01' revocation_efctv_dt,
           date '2022-01-01' reenrollment_bar_exprtn_dt, 'N' multiple_npi_flag,0 file_row_number from leads;
        create table enrollment as select id npi,state state_cd,'2021-04-23' enrl_start_dt,
           null::varchar enrl_end_dt,'72' enrl_status_cd,'Exclusion' enrl_status_desc,
           p::varchar enrl_plan_cd,if(p=1,'MEDICAID','CHIP') enrl_plan_desc,'FACILITY - F' prvdr_type_desc,
           i*2+p file_row_number from leads,range(4) a(i),range(1,3) b(p);
        create table h as select tag,id,id b,'1000000004' s,'billing' as role,'after' period,
            'selected' flag,date '2021-05-01' m,14 n, 0.0 amt, 51 ord from leads;
        create table d as select tag,id,s b,id s,'prescribing' as role,'before' period,
            flag,date '2020-06-01' m,20 n, 34.0 amt,34 ord from h;
        """)
        yield db


def test_scoped_overlaps_and_ordinals(db):
    db.execute("""insert into enrollment values
        ('1000000004','CA','1900-01-01','9999-12-31','01','Do not pay','1','MEDICAID','INDIVIDUAL',100)""")
    case = run(db)["T1"]
    assert case["enrollment_rows"] == 8 and case["enrollment_intervals"] == 1
    assert case["enrollment_plans"] == 2 and case["exclusion_start_on_action"]
    assert case["medicare_matches"] == 1 and case["prior_drug_lines_after_revocation"] == 20
    assert (case["post_rows"], case["post_lines"], case["post_cents"]) == (1, 14, 0)
    seg = next(i for i in case["intervals"] if i["source"] == "enrollment" and i["party"] == "lead")
    assert seg["open_end"] and len(seg["references"]) == 8
    assert sorted(r["ordinal"] for r in seg["references"]) == list(range(1, 9))
    assert set(r["plan"] for r in seg["references"]) == {"MEDICAID", "CHIP"}
    peer = next(i for i in case["intervals"] if i["party"] != "lead")
    assert peer["sentinel"] and peer["state"] == "CA"
    assert any(t["role"] == "servicing" and t["party"] != "lead" for t in case["timeline"])
    assert case == run(db)["T1"]
    assert not any(x in json.dumps(case) for x in ("1234567893", "1000000004", "Hidden Name"))


def test_dated_conflicts_and_waiver(db):
    db.execute("""update enrollment set enrl_end_dt='2021-04-23',enrl_status_cd='03',
        enrl_status_desc='Active',enrl_start_dt='2020-01-01';
        insert into enrollment values
        ('1234567893','WA','2021-05-01',NULL,'69','License expired','1','MEDICAID','INDIVIDUAL',11),
        ('1234567893','WA','2021-05-01',NULL,'03','Active','2','CHIP','FACILITY',12),
        ('1234567893','OR','2021-04-30',NULL,'05','Encounter only','1','MEDICAID','INDIVIDUAL',13);
        update oig set reindate='20210513',waiverdate='20210601',wvrstate='WA';
        """)
    case = run(db)["T1"]
    assert case["active_end_on_action"] and case["competing_months"] == 1
    row = next(t for t in case["timeline"] if t["party"] == "lead" and t["period"] == "after")
    assert len(row["full"]) == 4 and len(row["partial"]) == 1
    assert row["waiver"] == ["later"] and "verify_waiver_scope" in case["issues"]
    assert "competing_statuses" in case["issues"]
    db.execute("update oig set reindate='20210501', waiverdate='20210507'")
    row = next(t for t in run(db)["T1"]["timeline"] if t["party"] == "lead" and t["period"] == "after")
    assert not row["partial"] and row["waiver"] == ["boundary"]


def test_invalid_and_unavailable_evidence(db):
    db.execute("""update editions set known_at='2025-01-01' where source='revoked';
        update oig set reindate='20210231', waiverdate='broken';
        update enrollment set enrl_end_dt='2021-04-20';""")
    case = run(db)["T1"]
    assert {"invalid_date", "verify_waiver_scope", "source_unavailable"} <= set(case["issues"])
    assert not case["medicare_matches"] and not case["prior_drug_lines_after_revocation"]
    assert not any(m["full"] for m in case["timeline"])
    assert not case["exclusion_start_on_action"]
    db.execute("update leads set id='0000000000'")
    case = run(db)["T1"]
    assert "insufficient_identity" in case["issues"]
    assert not case["intervals"] and not case["post_rows"]
