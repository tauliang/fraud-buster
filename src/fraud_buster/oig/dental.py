"""Descriptive checks for repeated quantities in consecutive dental months."""

from fraud_buster.investigations.curation import _valid_npi


_POLICY = {
    "version": "dental-v1",
    "grain": "One published row per billing ID, servicing ID, D + four digits and month.",
    "scope": "Valid biller, at least 12 beneficiaries, lines at least beneficiaries. "
             "Exclude the index ID from either role. Keep missing service IDs separate.",
    "matched": "Equal billing and servicing IDs, same two months and episode codes, "
               "at least 21 rows with both months present.",
    "windows": "Exploratory overlapping two-month windows across all dental codes. "
               "Require both months and 21 rows. Count and share cutoffs are 16 and 16/21. "
               "Overlapping windows are dependent.",
    "rates": "Same-ID peers matching each second-month code's exact cents per line.",
    "smaller": "Focal pairs have at least 4 rows per month, 10 total and at least 75% "
               "exact doubles. Smaller panels have fewer than 21 rows.",
    "proxy": "Same-ID rows on D0120, D1120 and D1206 with any Rhode Island enrollment. "
             "Remove focal IDs and index ID. Compare two months on either side and the "
             "same months a year later. Geography is a proxy, not payer identification.",
    "interpretation": "An exact double describes aggregate counts. Individual service "
                      "frequency cannot be inferred.",
}
_HYPOTHESES = [
    "Submission duplication", "Release-join multiplication",
    "Legitimate repeat services", "Adjustments",
]


def _prepare(db):
    # Collapse the publication grain before generating windows. Ambiguous cells are
    # excluded rather than adding their counts or guessing which revision to use.
    db.execute(f"""
        create temp table dental_raw as
        select nullif(trim(billing_provider_npi_num), '') b,
            nullif(trim(servicing_provider_npi_num), '') s, trim(hcpcs_code) c,
            try_cast(claim_from_month || '-01' as date) m, total_claim_lines n,
            total_patients u, try_cast(round(total_paid * 100) as bigint) cents
        from hcpcs where regexp_full_match(trim(hcpcs_code), 'D[0-9]{{4}}')
            and total_patients >= 12 and total_claim_lines >= total_patients;

        create temp table dental_billers as
        select b from (select distinct b from dental_raw) where {_valid_npi('b')};

        create temp table dental_rows as
        select b, s, c, m, min(n) n, min(u) u, min(cents) cents
        from dental_raw join dental_billers using (b)
        where m is not null group by b, s, c, m having count(*)=1;

        create temp table dental_months as
        select b, s, m, count(*) k, count(*) filter(n=2*u) doubled
        from dental_rows group by b, s, m;

        create temp table dental_pairs as
        select x.b, x.s, x.m, least(x.k,y.k) smaller, x.k+y.k k,
               x.doubled+y.doubled doubled,
               case when x.b=x.s then 'same' when x.s is null then 'blank'
                    else 'distinct' end roles
        from dental_months x join dental_months y
        on x.b=y.b and x.s is not distinct from y.s and y.m=x.m + interval 1 month;
    """)


def _controls(db, subject, start, end):
    db.execute("""
        create or replace temp table dental_controls as
        select *, smaller>=4 and k>=10 and 4*doubled>=3*k focal
        from dental_pairs where b<>? and s is distinct from ?
    """, [subject, subject])
    windows = {}
    for role, total, ids, count, both in db.execute("""
        select roles, count(k), count(distinct b), count(*) filter(doubled>=16),
               count(*) filter(doubled>=16 and 21*doubled>=16*k)
        from (values ('same'),('distinct'),('blank')) r(roles)
        left join (select * from dental_controls where k>=21) using (roles) group by roles
    """).fetchall():
        windows[role] = dict(windows=total, ids=ids, count_met=count, both_met=both)

    peers, maximum = db.execute("""
        with peers as (
            select b, count(*) filter(n=2*u) doubled
            from dental_rows where b=s and b<>? and m between ? and ?
                and c in (select c from dental_index)
            group by b having count(*)>=21 and count(distinct m)=2
        )
        select count(*), max(doubled) from peers
    """, [subject, start, end]).fetchone()

    # Cross-multiply integer cents instead of comparing rounded floating rates.
    rates, singles, codes, doubled = db.execute("""
        with benchmark as (select * from dental_index where m=?),
        controls as (
            select p.b, count(*) filter(p.n=p.u and t.n=2*t.u) singles
            from benchmark t join dental_rows p using (m,c)
            where p.b=p.s and p.b<>? and p.cents::hugeint*t.n=t.cents::hugeint*p.n
            group by p.b having count(*)=(select count(*) from benchmark)
        )
        select count(*), max(singles), (select count(*) from benchmark),
               (select count(*) from benchmark where n=2*u) from controls
    """, [end, subject]).fetchone()
    small, all_doubled = db.execute("""
        select count(*), count(*) filter(doubled=k) from dental_controls
        where m=? and focal and k<21 and roles='same'
    """, [start]).fetchone()

    proxy = {}
    for period, rows, doubles in db.execute("""
        with focal as (select b,s from dental_controls where m=? and focal),
        omitted as (select b from focal union select s from focal where s is not null),
        eligible as (
            select date_diff('month', ?, m) offset_m, n, u from dental_rows
            where b=s and b<>? and c in ('D0120','D1120','D1206')
            and b not in (select b from omitted)
            and b in (select trim(npi) from enrollment where state_cd='RI')
        ),
        periods as (select * from (values ('focus',[0,1]),('adjacent',[-2,-1,2,3]),
                           ('next_year',[12,13])) p(period,months))
        select period, count(n), count(*) filter(n=2*u)
        from periods left join eligible on list_contains(months,offset_m) group by period
    """, [start, start, subject]).fetchall():
        proxy[period] = dict(rows=rows, doubles=doubles)
    return {
        "matched": dict(peers=peers, max_doubles=maximum),
        "windows": windows,
        "rates": dict(peers=rates, codes=codes, double_codes=doubled, single_on_double=singles),
        "smaller": dict(panels=small, all_doubled=all_doubled),
        "proxy": proxy,
    }


def _episode(db, subject, biller, servicer, start, end):
    db.execute("""
        create or replace temp table dental_index as
        select * from dental_subjects where id=? and b=? and s=? and m between ? and ?
            and eligible
    """, [subject, biller, servicer, start, end])
    cells = [
        dict(month=month, code=code, lines=n, beneficiaries=u, cents=cents, double=n == 2*u)
        for month, code, n, u, cents in db.execute("""
            select strftime(m,'%Y-%m'), c, n, u, cents from dental_index order by m,c
        """).fetchall()
    ]
    controls = _controls(db, subject, start, end)
    doubles = [cell for cell in cells if cell["double"]]
    limitations = []
    if len(cells) < 21 or not controls["matched"]["peers"]:
        limitations.append("insufficient_support")
    if not controls["rates"]["peers"]:
        limitations.append("no_complete_rate_match")
    if any(not p["rows"] for p in controls["proxy"].values()):
        limitations.append("incomplete_proxy_support")
    return {
        "start": start.strftime("%Y-%m"), "end": end.strftime("%Y-%m"),
        "role": "same" if biller == servicer else "distinct",
        "rows": len(cells), "codes": len({c["code"] for c in cells}),
        "lines": sum(c["lines"] for c in cells), "doubles": len(doubles),
        "double_lines": sum(c["lines"] for c in doubles), "cells": cells,
        "limitations": limitations, **controls,
    }


def run(db):
    """Return masked episode evidence. Do not export identifiers or query paths."""
    db.execute("""
        create temp table dental_subjects as
        with cells as (
            select tag,id,b,s,m,c,n,u,flag,try_cast(round(amt*100) as bigint) cents,
                count(*) over (partition by tag,b,s,m,c) multiplicity
            from h where period='after' and regexp_full_match(c,'D[0-9]{4}')
        )
        select *, flag='selected' and b is not null and s is not null and u>=12
            and n>=u and multiplicity=1 eligible from cells
    """)
    results = {}
    for tag, missing, zero, duplicate, excluded in db.execute("""
        select tag, bool_or(b is null or s is null), bool_or(u=0), bool_or(multiplicity>1),
            count(*) filter(not eligible) from dental_subjects group by tag order by tag
    """).fetchall():
        flags = {"missing_identifier": missing, "zero_denominator": zero,
                 "duplicate_grain": duplicate}
        results[tag] = {
            "policy": _POLICY, "episodes": [], "excluded_rows": excluded,
            "limitations": [k for k, v in flags.items() if v],
            "hypotheses": _HYPOTHESES,
            "verify": "Request dated encounters, submission and reversal IDs, release join "
                      "keys and remittances from the payer to reconcile service counts.",
        }
    pairs = db.execute("""
        with months as (select distinct tag,id,b,s,m from dental_subjects where eligible)
        select x.*, y.m from months x join months y using (tag,id,b,s)
        where y.m=x.m + interval 1 month order by x.tag,x.m,x.b,x.s
    """).fetchall()
    if pairs:
        _prepare(db)
        lo, hi = db.execute("select min(m), max(m) from dental_months").fetchone()
        for tag, *args in pairs:
            episode = _episode(db, *args)
            episode["history"] = [m.strftime("%Y-%m") for m in (lo, hi)]
            results[tag]["episodes"].append(episode)
    for result in results.values():
        if not result["episodes"]:
            result["limitations"].append("incomplete_panel")
    return results
