"""Event-time visibility in the procedure release, independent of payer status."""

from fraud_buster.investigations.curation import _valid_npi


_POLICY = {
    "version": "continuity-v1",
    "reference": "Single usable OIG ID before the last service month, zero waiver and "
                 "reinstatement dates and no waiver state.",
    "cohort": "Require six published months before and twelve after listing. Exclude the "
              "listing month. Count IDs with at least one qualifying prior cell. Require a "
              "cell every following month for persistence. Retest with 24 months available.",
    "cell": "Valid biller, five alphanumeric procedure characters, at least 12 beneficiaries "
            "and lines at least beneficiaries. Either role counts once. Both counts in each role.",
    "pattern": "Consecutive visible months from the first month after listing. A short tail "
               "ends after at most two months. A later first appearance is delayed.",
    "license": "Full months under individual status 69. Show overlapping active facility "
               "status 03 and encounter-only status 05 separately.",
    "transport": "Same-ID A0100, A0130 or T2001 in every index month. Exclude the index. "
                 "Look for any later published procedure in either role, even another code.",
    "interpretation": "Descriptive evidence from a current list and selected publication. "
                      "No causal effect or fraud rate. Suppression can hide activity.",
}


def _editions(db):
    if not db.execute(
        "select 1 from information_schema.tables where table_name='editions'"
    ).fetchone():
        return {}
    return {
        source: dict(known_at=known, as_of=cutoff, preliminary_from=prelim, sha256=digest)
        for source, known, cutoff, prelim, digest in db.execute("""
            select source, known_at::varchar, as_of::varchar, preliminary_from::varchar, sha256
            from editions where source in ('hcpcs','enrollment','oig') order by source
        """).fetchall()
    }


def _cohort(db):
    # Require publication of each month. A gap in the entire source invalidates
    # the comparison window even when the outer release bounds cover it.
    db.execute(f"""
        create temp table published as
        select try_strptime(claim_from_month,'%Y-%m')::date m from (select distinct claim_from_month from hcpcs)
        where m is not null;

        create temp table reference_ids as
        with refs as (
            select trim(npi) id, try_strptime(excldate,'%Y%m%d')::date dt,
                count(*) over(partition by trim(npi)) records, waiverdate,reindate,wvrstate
            from oig
        )
        select id,date_trunc('month',dt)::date action_month
        from refs where records=1 and {_valid_npi('id')} and dt<(select max(m) from published)
            and waiverdate='0' and reindate='0' and nullif(trim(wvrstate),'') is null;

        create temp table panel as
        with months as (
            select id,action_month,date_diff('month',action_month,m) lag_m
            from reference_ids cross join published
        )
        select id, action_month, count(*) filter(lag_m between 1 and 24)=24 mature
        from months group by id,action_month having count(*) filter(lag_m between -6 and -1)=6
            and count(*) filter(lag_m between 1 and 12)=12;

        create temp table observed as
        select trim(billing_provider_npi_num) b, nullif(trim(servicing_provider_npi_num),'') s,
            try_strptime(claim_from_month,'%Y-%m')::date m
        from hcpcs where (b in (select id from panel) or s in (select id from panel))
            and total_patients>=12 and total_claim_lines>=total_patients
            and regexp_full_match(trim(hcpcs_code),'[A-Z0-9]{{5}}');

        create temp table prior_activity as
        with qualified as (select * from observed where {_valid_npi('b')}),
        appearances as (
            select b id,m from qualified union select s id,m from qualified
        ), times as (
            select id,mature,date_diff('month',action_month,m) lag_m
            from appearances join panel using (id)
        )
        select id, mature, count(*) filter(lag_m between 1 and 12)=12 full12,
            count(*) filter(lag_m between 1 and 24)=24 full24
        from times group by id,mature having count(*) filter(lag_m between -6 and -1)>0
    """)
    values = db.execute("""
        select (select count(*) from reference_ids), (select count(*) from panel),
            count(*), count(*) filter(full12), count(*) filter(mature),
            count(*) filter(mature and full24), (select strftime(min(m),'%Y-%m') from published),
            (select strftime(max(m),'%Y-%m') from published)
        from prior_activity
    """).fetchone()
    keys = ["references", "eligible", "visible", "full12", "eligible24", "full24", "start", "end"]
    return dict(zip(keys, values, strict=True))


def _prepare(db):
    db.execute("""
        create temp table monthly as
        select tag,m, count(*) as cells, sum(n) as line_count,
            count(*) filter(role='billing') billing, count(*) filter(role='servicing') servicing,
            count(*) filter(role='both') both_roles, count(*) filter(s is null) missing_servicer,
            count(*) filter(amt=0) zero_totals
        from h where flag='selected' group by tag,m;

        create temp table tied as
        select tag,b,max(m) last_m from h where period='after' and flag='selected'
            and role='servicing' group by tag,b;
        create temp table biller_history as
        select trim(billing_provider_npi_num) b, try_strptime(max(claim_from_month),'%Y-%m') last_m
        from hcpcs where b in (select b from tied) group by b;

        create temp table role_history as
        select trim(npi) id, enrl_start_dt a, enrl_end_dt z,
            enrl_status_cd status, split_part(prvdr_type_desc,' - ',1) kind
        from enrollment where trim(npi) in (select id from leads);

        create temp table statuses as
        select l.tag,m,
            bool_or(status='69' and e.kind='INDIVIDUAL') expired,
            bool_or(status='03' and e.kind='FACILITY') facility,
            bool_or(status='05') encounter
        from monthly x join leads l using (tag) join role_history e on l.id=e.id
            and e.a<=m and (e.z is null or e.z>=last_day(m)) and m>=l.event_date
        group by l.tag,m
    """)


def _timeline(db, tag, editions):
    result = []
    revision = editions.get("hcpcs")
    start = revision and revision["preliminary_from"]
    query = db.execute("""
        with calendar as (
            select unnest(generate_series(min(m),max(m),interval 1 month))::date m
            from published
        )
        select strftime(c.m,'%Y-%m') as month, date_diff('month',l.event_date,c.m) lag_m,
            case when last_day(c.m)<l.event_date then 'before' when c.m<l.event_date
                 then 'boundary' else 'after' end as period,
            case when p.m is null then 'source_gap' when x.cells is null then 'not_published'
                 else 'visible' end as visibility,
            x.cells as rows, x.line_count as lines, x.billing, x.servicing, x.both_roles as both,
            x.missing_servicer, x.zero_totals, e.expired, e.facility, e.encounter
        from calendar c cross join leads l left join published p on p.m=c.m
        left join monthly x on x.m=c.m and x.tag=l.tag
        left join statuses e on e.m=c.m and e.tag=l.tag
        where l.tag=? order by c.m
    """, [tag])
    keys = [col[0] for col in query.description]
    for values in query.fetchall():
        row = dict(zip(keys, values, strict=True))
        row["preliminary"] = bool(start and row["month"] >= start[:7]) if revision else None
        result.append(row)
    return result


def _pattern(visible, timeline):
    if not visible:
        return "unobserved"
    lags = [r["lag_m"] for r in visible]
    if lags[0] > 1 and lags[0] == timeline[0]["lag_m"]:
        return "left_censored"
    if lags[0] > 1:
        return "delayed_reappearance"
    if len(lags) != lags[-1]-lags[0]+1:
        return "interrupted"
    return "short_tail" if len(lags) <= 2 else "uninterrupted"


def _transport(db, tag):
    values = db.execute("""
        with series as (
            select id,m,sum(n) volume from h where tag=? and flag='selected' and period='after'
                and role='both' and c in ('A0100','A0130','T2001') group by id,m
        )
        select id, min(m), max(m), count(*), sum(volume),
            sum(volume) filter(m=(select max(m)-interval 1 month from series)),
            arg_max(volume,m) from series group by id
    """, [tag]).fetchone()
    if not values:
        return None
    subject, start, end, months, lines, prev, last = values
    db.execute(f"""
        create or replace temp table sustained as
        with rows as (
            select trim(billing_provider_npi_num) id, try_strptime(claim_from_month,'%Y-%m')::date m
            from hcpcs where id=trim(servicing_provider_npi_num)
                and trim(hcpcs_code) in ('A0100','A0130','T2001') and total_patients>=12
                and total_claim_lines>=total_patients
                and m in (select m from h where tag=? and flag='selected'
                    and period='after' and role='both' and c in ('A0100','A0130','T2001'))
        )
        select id from (select id from rows group by id having count(distinct m)=?)
        where {_valid_npi('id')}
    """, [tag, months])
    total, absent, lost, later, returns = db.execute("""
        with visible as (
            select trim(billing_provider_npi_num) b, trim(servicing_provider_npi_num) s
            from hcpcs where claim_from_month>? and
            (b in (select id from sustained) or s in (select id from sustained))
        ),
        reappeared as (select b id from visible union select s id from visible),
        enrolled as (select distinct trim(npi) id from enrollment where id in (select id from sustained))
        select count(*) filter(t.id<>?), count(*) filter(t.id<>? and e.id is null),
            count(*) filter(t.id<>? and r.id is null), (select count(*) from published where m>?),
            count(*) filter(t.id=? and r.id is not null)
        from sustained t left join reappeared r using (id) left join enrolled e using (id)
    """, [end.strftime("%Y-%m"), subject, subject, subject, end, subject]).fetchone()
    return {
        "start": start.strftime("%Y-%m"), "end": end.strftime("%Y-%m"),
        "months": months, "lines": lines, "previous_lines": prev, "last_lines": last,
        "peers": total, "no_enrollment": absent, "later_months": later,
        "no_return": lost if later else None, "returned": bool(returns) if later else None,
        "alternatives": ["Closure", "Broker change", "Suppression", "ID reassignment"],
    }


def run(db):
    editions = _editions(db)
    cohort = _cohort(db)
    _prepare(db)
    output = {}
    for tag, action, full12, full24 in db.execute("""
        select tag, event_date::varchar, full12, if(mature,full24,null)
        from leads left join prior_activity using (id) order by tag
    """).fetchall():
        monthly = _timeline(db, tag, editions)
        post = [r for r in monthly if r["lag_m"] > 0 and r["visibility"] == "visible"]
        license_rows = [r for r in monthly if r["expired"]]
        continuing, = db.execute("""
            select count(*) from tied t join biller_history b using (b)
            where tag=? and b.last_m>t.last_m
        """, [tag]).fetchone()
        limitations = {
            "unknown_edition": len(editions) < 3,
            "no_pre_period": not any(r["lag_m"] < 0 for r in monthly),
            "source_gap": any(r["visibility"] == "source_gap" for r in monthly),
            "incomplete_followup": sum(
                1 for r in monthly if 1<=r["lag_m"]<=12 and r["visibility"] != "source_gap"
            ) < 12,
        }
        output[tag] = {
            "policy": _POLICY, "editions": editions, "listing_date": action, "cohort": cohort,
            "monthly": monthly, "visible_months": len(post), "full12": full12, "full24": full24,
            "billing_months": sum(bool(r["billing"] or r["both"]) for r in post),
            "servicing_months": sum(bool(r["servicing"] or r["both"]) for r in post),
            "both_months": sum(bool(r["both"]) for r in post),
            "pattern": _pattern(post, monthly), "billers_continuing": continuing,
            "license": {
                "months": len(license_rows), "lines": sum(r["lines"] for r in license_rows),
                "preliminary": sum(bool(r["preliminary"]) for r in license_rows)
                if "hcpcs" in editions else None,
                "facility_months": sum(bool(r["facility"]) for r in license_rows),
                "encounter_months": sum(bool(r["encounter"]) for r in license_rows),
            },
            "transport": _transport(db, tag),
            "limitations": [k for k,v in limitations.items() if v],
        }
    return output
