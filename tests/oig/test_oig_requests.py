import json

import duckdb
import pytest

from fraud_buster.oig import requests


@pytest.fixture
def db():
    with duckdb.connect() as db:
        db.execute("""
            create table editions as select source,repeat('a',64) as sha256,date '2019-01-01' preliminary_from,
                   date '2024-02-01' known_at,date '2024-03-01' as_of
                from unnest(['hcpcs','enrollment']) t(source);
            create table leads as select 'R1' tag,'1234567893' id,'CA' state;
            create table enrollment as select id npi,state state_cd,'INDIVIDUAL - MEDICAL' prvdr_type_desc,
                   '03' enrl_status_cd,date '2005-01-01' enrl_start_dt,date '2019-03-23' enrl_end_dt from leads
               union all select id,state,'INDIVIDUAL - MEDICAL','69',date '2019-05-07',null from leads;
            create table h as select i as ord,tag,id, 'both' as role,'after' as period,'selected' flag,
               (date '2018-01-01'+i*interval 1 month)::date m,strftime(m,'%Y-%m') mo,
               'D1110' as c,if(i=5,0,120) as amt,25 n from leads,range(24) a(i)
        """)
        yield db


def test_full_sample_boundaries_and_duplicate_rows(db):
    db.execute("insert into h from h where ord=0")
    db.execute("insert into h select * replace(682 as ord, 'before' as period) from h where ord=7")
    out = requests.run(db)["R1"]
    assert out["source_rows"] == out["selected"] == 24
    assert [r["ordinal"] for r in out["locators"]] == list(range(24))
    assert all(
        row["reasons"] and row["sha256"] == "a" * 64 and row["question"] for row in out["locators"]
    )
    assert "settlement" in str(out["draft"]["questions"])
    assert "1234567893" not in json.dumps(out)
    db.execute("insert into h select * replace('D2222' as c) from h where ord=5")
    with pytest.raises(ValueError):
        requests.run(db)


def test_transitions_periods_and_ties(db):
    db.execute(
        "insert into h select * replace(24 as ord, '2020-01' as mo, date '2020-01-01' as m) from h where ord=5"
    )
    db.execute("update h set c='99214'")
    out = requests.run(db)["R1"]
    selected = [r["ordinal"] for r in out["locators"]]
    assert selected == [0, 5, 12, 14, 16, 17, 24]
    assert out["selected"] < out["source_rows"]
    assert requests.run(db)["R1"] == out
    db.execute("update h set c='A0100'")
    assert [r["ordinal"] for r in requests.run(db)["R1"]["locators"]] == [0, 5, 12, 23, 24]
    db.execute("update h set c=if(ord<10,'H2010','99222')")
    assert [r["ordinal"] for r in requests.run(db)["R1"]["locators"]] == [0, 5, 9, 10, 12, 24]


@pytest.mark.parametrize(
    ("code", "phrase"),
    [
        ("T1019", "visit logs"),
        ("A0130", "dispatch"),
        ("99214", "credential"),
        ("H2010", "facility"),
        ("D1999", "dentist"),
        ("S5000", "orders"),
        ("U0003", "accession"),
        ("P9604", "specimen"),
        ("00952", "medication"),
        ("99213", "encounter"),
        ("AAAAA", "provider"),
    ],
)
def test_draft_only_and_missing_authority(db, code, phrase):
    db.execute("update h set c=?,amt=0", [code])
    original = requests.run(db)["R1"]["draft"]
    assert phrase in str(original["questions"]).lower()
    assert "authority" in original["gaps"] and "custodian" in original["gaps"]
    revised = requests.revise(
        original,
        dict(
            payer="payerA",
            account="accountB",
            custodian="unit_C",
            authority="approval-D",
            due="2026-01-01",
        ),
    )
    assert revised["slot"] == original["slot"] and revised["status"] == "draft" and not revised["sent"]
    assert not revised["gaps"]
    for bad in (
        {"sent": True},
        {"due": "2025-02-30"},
        {"account": "1234567893"},
        {"authority": "unsafe text"},
    ):
        with pytest.raises(ValueError):
            requests.revise(original, bad)
