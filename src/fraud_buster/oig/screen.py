"""Reconcile physical rows, never a whole biller when only a servicer matched."""

from datetime import date
from pathlib import Path

import pyarrow as pa
from fraud_buster.curation.common import npi
from fraud_buster.investigations.curation import _valid_npi
from fraud_buster.investigations.references import _date, _waiver_indicated
from .release import identity


def interval(row):
    subject, status = npi(row.get("NPI"))
    start = _date(row.get("EXCLDATE"))
    raw = row.get("REINDATE")
    end = _date(raw)
    if status != "structurally_valid" or not start:
        reason = "invalid"
    elif (
        _waiver_indicated(row)
        or (not end and raw not in ("", "0", "00000000"))
        or (end and end <= start)
    ):
        reason = "hold"
    else:
        reason = "clear"
    return subject, start, end, reason


def facts(db, source):
    data = []
    # Empty LEIE cells are explicit sentinels. Truncated rows remain unknown.
    columns = [
        "id",
        "event_date",
        "until_date",
        "decision",
        "fact_id",
        "excltype",
        "state",
        "general",
        "specialty",
        "kind",
        "waiverdate",
        "wvrstate",
        "reindate",
    ]
    for row in source:
        data.append(
            dict(
                zip(
                    columns,
                    (
                        *interval(row),
                        identity([row["publisher"], row["ref_ord"]]),
                        row.get("EXCLTYPE"),
                        row.get("STATE"),
                        row.get("GENERAL"),
                        row.get("SPECIALTY"),
                        "entity"
                        if (row.get("BUSNAME") or "").strip()
                        else "individual",
                        row.get("WAIVERDATE"),
                        row.get("WVRSTATE") or None,
                        row.get("REINDATE"),
                    ),
                )
            )
        )
    db.register(
        "reference_rows",
        pa.Table.from_pylist(
            data, schema=pa.schema([(c, pa.string()) for c in columns])
        ),
    )
    db.execute("""create table intervals as select * replace(event_date::date as event_date, until_date::date as until_date)
                 from reference_rows;
                 create table eligible as from intervals where decision='clear'""")


def reference(ctx, db):
    import csv

    sha = ctx["catalog"]["sources"]["oig"]["sha256"]
    if "paths" in ctx:
        with ctx["paths"]["oig"].open(encoding="utf-8-sig", newline="") as stream:
            facts(
                db,
                (
                    r | dict(ref_ord=i, publisher=sha)
                    for i, r in enumerate(csv.DictReader(stream))
                ),
            )
    else:
        facts(
            db,
            (
                r | dict(publisher=sha)
                for r in db.sql("from oig").to_arrow_table().to_pylist()
            ),
        )


def subset(ctx, db, kind):
    if kind == "hcpcs":
        other, code, people, role = (
            "SERVICING_PROVIDER_NPI_NUM",
            "HCPCS_CODE",
            "TOTAL_PATIENTS",
            "servicing",
        )
        valid = "regexp_full_match(c,'[A-Z0-9]{5}')"
        ids = "eligible"
    else:
        other, code, people, role = (
            "PRESCRIBING_PROVIDER_NPI_NUM",
            "NATIONAL_DRUG_CODE",
            "TOTAL_UNIQUE_BENEFICIARIES",
            "prescribing",
        )
        valid = "regexp_full_match(c,'[0-9]{11}') and c not in (repeat('0',11),repeat('8',11),repeat('9',11))"
        ids = "aliases"
    cat = ctx["catalog"]
    db.execute(f"""create or replace table subset as
        select file_row_number ord, nullif(trim(BILLING_PROVIDER_NPI_NUM),'') b,
        nullif(trim({other}),'') s, trim({code}) c, claim_from_month mo,
        try_strptime(mo,'%Y-%m')::date m, {people} u,total_claim_lines n,total_paid amt
        from {kind} where trim(BILLING_PROVIDER_NPI_NUM) in (select id from {ids})
                       or trim({other}) in (select id from {ids})""")
    db.execute(
        f"""create table {kind}_ledger as
        with matched as (
        select x.*,e.* from subset x join eligible e on x.b=e.id
        union all select x.*,e.* from subset x join eligible e on x.s=e.id where x.b is distinct from x.s
        ), classified as (
        select *, case when b=s then 'both' when b=id then 'billing' else '{role}' end as role,
           b=id as billing_match, coalesce(s=id,false) secondary_match,
           case when last_day(m)<event_date then 'before' when until_date<=m then 'reinstated'
           when m>=event_date and (until_date is null or until_date>last_day(m)) then 'after'
           else 'boundary' end as period, date_diff('month',event_date,m) lag_m,
           case when m is null or m not between ? and ? then 'month'
           when not coalesce({_valid_npi("b")},false) then 'billing_id'
           when not coalesce(({valid}),false) then 'code'
           when u<12 or n<u or u is null or n is null then 'counts' else 'selected' end flag,
           coalesce({_valid_npi("s")},false) usable_secondary, ? as publisher
        from matched)
        select * exclude(fact_id),list(fact_id order by fact_id) over(partition by id,ord,period) fact_ids
        from classified qualify row_number() over(partition by id,ord
        order by case period when 'after' then 1 when 'boundary' then 2 else 3 end,event_date,fact_id)=1""",
        [
            date.fromisoformat(cat["start"]),
            date.fromisoformat(cat["end"]),
            cat["sources"][kind]["sha256"],
        ],
    )


def compute(ctx, db, work):
    reference(ctx, db)
    subset(ctx, db, "hcpcs")
    db.execute("""create table aliases as
        with peak as (select id,b,c,sum(n) volume from hcpcs_ledger
             where period='after' and flag='selected' group by all)
        select id,printf('O%02d',row_number() over(order by max(volume) desc,id)) tag
        from peak group by id;
        create table subjects as select * exclude(decision,fact_id),
            count(distinct (event_date,until_date)) over(partition by id)>1 as ambiguous
            from eligible join aliases using(id)
            qualify row_number() over(partition by id order by event_date,fact_id)=1""")
    subset(ctx, db, "ndc")
    for folder, query in {
        "leads": "from subjects",
        "facts": "from intervals",
        "h": "from hcpcs_ledger join aliases using(id)",
        "d": "from ndc_ledger join aliases using(id)",
        "rejected": "from hcpcs_ledger where flag!='selected' or period!='after'",
    }.items():
        db.sql(query + " order by all").write_parquet(str(work / f"{folder}.parquet"))
    result = db.execute(
        """with rows as (select ord,any_value(n) n,any_value(m) m, bool_or(billing_match) b,
            bool_or(secondary_match) s from hcpcs_ledger where period='after' and flag='selected' group by ord)
        select count(*) as "rows", count(*) filter(b) billing,count(*) filter(s) servicing,
        count(*) filter(b and s) overlap, coalesce(sum(n),0) as lines,coalesce(sum(n) filter(m>=?),0) preliminary
        from rows""",
        [date.fromisoformat(ctx["catalog"]["preliminary_from"])],
    )
    stats = dict(zip([x[0] for x in result.description], result.fetchone()))
    stats.update(
        db.sql("""select (select count(*) from aliases) as leads,
        (select count(*) from intervals where decision!='invalid') as intervals,
        (select count(*) from intervals where decision='hold') as held,
        (select count(*) from ndc_ledger where flag='selected' and period='after') as products,
        count(*) boundary_rows,coalesce(sum(n),0) boundary_lines
        from (select distinct ord,n from hcpcs_ledger join aliases using(id) where period='boundary' and flag='selected')""")
        .to_arrow_table()
        .to_pylist()[0]
    )
    return {k: int(v) for k, v in stats.items()}


def history(ctx, db):
    for name in ("leads", "h", "d"):
        db.read_parquet(
            str(Path(ctx["root"]) / "screen" / f"{name}.parquet")
        ).create_view(name, replace=True)
