import duckdb
import pytest
from fraud_buster.oig import screen, release
from peer_helpers import npi


@pytest.mark.parametrize(
    "end,waiver,state,reason",
    [
        ("0", "0", "", "clear"),
        ("", "00000000", "", "clear"),
        ("0", "", "NY", "hold"),
        ("0", None, "", "hold"),
        ("20210230", "", "", "hold"),
        ("20180101", "", "", "hold"),
        (None, "", "", "hold"),
    ],
)
def test_dates(end, waiver, state, reason):
    row = dict(
        NPI=npi(2), EXCLDATE="20200101", REINDATE=end, WAIVERDATE=waiver, WVRSTATE=state
    )
    assert screen.interval(row)[-1] == reason
    assert screen.interval(row | dict(NPI=""))[-1] == "invalid"


def sample_db():
    db = duckdb.connect()
    db.execute("""create table oig(NPI varchar,EXCLDATE varchar,REINDATE varchar,WAIVERDATE varchar,WVRSTATE varchar,ref_ord int);
    create table hcpcs(file_row_number int, BILLING_PROVIDER_NPI_NUM varchar,SERVICING_PROVIDER_NPI_NUM varchar, HCPCS_CODE varchar, CLAIM_FROM_MONTH varchar,TOTAL_PATIENTS int,TOTAL_CLAIM_LINES int,TOTAL_PAID double);
    create view ndc as select file_row_number,BILLING_PROVIDER_NPI_NUM,SERVICING_PROVIDER_NPI_NUM PRESCRIBING_PROVIDER_NPI_NUM,repeat('8',11) NATIONAL_DRUG_CODE,CLAIM_FROM_MONTH,TOTAL_PATIENTS TOTAL_UNIQUE_BENEFICIARIES,TOTAL_CLAIM_LINES,TOTAL_PAID from hcpcs""")
    a, b, c = map(npi, range(1, 4))
    db.executemany(
        "insert into oig values (?,'20200312','20200712','0','',?)", [(a, 1), (a, 2)]
    )
    db.executemany(
        "insert into hcpcs values (?,?,?,'D0120',?,12,?,5)",
        [
            (0, b, a, "2020-04", 25),
            (1, b, c, "2020-04", 50),
            (2, a, a, "2020-05", 30),
            (3, a, b, "2020-03", 12),
            (4, a, b, "2020-07", 14),
            (5, a, b, "2020-08", 14),
            (6, a, b, "2020-02", 14),
            (7, a, b, "2020-06", 11),
        ],
    )
    return db


def test_original_roles_and_boundaries(tmp_path):
    ctx = dict(catalog=release.baseline(), root=tmp_path)
    path = tmp_path / "screen"
    path.mkdir()
    with sample_db() as db:
        stats = screen.compute(ctx, db, path)
        assert (
            stats["lines"] == 55
            and stats["rows"] == 2
            and stats["billing"] == 1
            and stats["servicing"] == 2
        )
        assert (
            stats["boundary_lines"] == 26
            and stats["products"] == 0
            and stats["overlap"] == 1
        )
        screen.history(ctx, db)
        assert db.sql("select count(*),min(len(fact_ids)) from h").fetchone() == (7, 2)
        assert db.sql("select period from h where ord=5").fetchone() == ("reinstated",)
        assert db.sql("select flag from h where ord=7").fetchone() == ("counts",)
        assert db.sql("select count(*) from leads").fetchone() == (1,)
        assert db.sql("select count(*) from d where flag='code'").fetchone() == (7,)


def test_csv_and_truncated(tmp_path):
    src = tmp_path / "leie.csv"
    src.write_text(
        "NPI,EXCLDATE,REINDATE,WAIVERDATE,WVRSTATE\n"
        + npi(1)
        + ",20200401,,0,\n"
        + npi(2)
        + ",20200401,0\n"
    )
    with duckdb.connect() as db:
        screen.reference(dict(catalog=release.baseline(), paths=dict(oig=src)), db)
        assert db.sql("select decision from intervals order by id").fetchall() == [
            ("clear",),
            ("hold",),
        ]
