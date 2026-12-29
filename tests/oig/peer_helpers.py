"""Small in-memory publication tables shared by the OIG comparison tests."""

from datetime import date

import duckdb


def npi(number):
    digits = f"1{number:08}"
    check = 24
    for i, ch in enumerate(digits):
        cost = int(ch) * (2 if i % 2 == 0 else 1)
        check += cost - 9 if cost > 9 else cost
    return digits + str(-check % 10)


def database():
    db = duckdb.connect(config={"threads": 2})
    db.execute("""
        create table hcpcs(
            billing_provider_npi_num varchar, servicing_provider_npi_num varchar,
            hcpcs_code varchar, claim_from_month varchar, total_claim_lines bigint,
            total_patients bigint, total_paid double
        );
        create table enrollment(
            npi varchar, state_cd varchar, enrl_status_cd varchar, enrl_start_dt date,
            enrl_end_dt date, prvdr_type_desc varchar, enrl_status_desc varchar
        );
        create table leads(
            tag varchar, id varchar, event_date date, state varchar default 'MN',
            waiverdate varchar default '0', reindate varchar default '0', wvrstate varchar
        );
        create view oig as
            select id npi, state, strftime(event_date, '%Y%m%d') excldate,
                waiverdate, reindate, wvrstate from leads;
        create view h as
            with raw as (
                select row_number() over () ord, billing_provider_npi_num b,
                    nullif(trim(servicing_provider_npi_num), '') s, hcpcs_code c,
                    claim_from_month mo, cast(mo || '-01' as date) m,
                    total_claim_lines n, total_patients u, total_paid amt from hcpcs
            )
            select raw.*, leads.*,
                case when b=s then 'both' when b=id then 'billing' else 'servicing' end as role,
                case when m>=event_date then 'after'
                     when last_day(m)<event_date then 'before' else 'boundary' end as period,
                date_diff('month', event_date, m) lag_m,
                case when b is null then 'billing_id' when u<12 or n<u then 'counts'
                     else 'selected' end as flag
            from raw join leads on id=b or id=s
    """)
    return db


def subject(db, number=1, event="2021-01-12"):
    db.execute(
        "insert into leads(tag, id, event_date) values (?, ?, ?)",
        [f"O{number:02}", npi(number), date.fromisoformat(event)],
    )
    return npi(number)
