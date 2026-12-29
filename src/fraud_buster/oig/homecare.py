"""Separate the T1019 account question from a utilization comparison."""

from fraud_buster.investigations.curation import _valid_npi


_POLICY = {
    "version": "homecare-v1",
    "account": "Other valid T1019 billers in the index billing months, any servicing role. "
               "Require at least 12 beneficiaries and lines at least beneficiaries per cell.",
    "exclusion": "One status 72 interval spanning the full calendar month. An absent end "
                 "is open. Collapse repeated state and status intervals before joining.",
    "conflict": "Any overlapping 01–06 segment in any state, even for part of a month. "
                "These codes include restricted statuses and cannot establish authorization.",
    "utilization": "Any Minnesota enrollment link as a geographic proxy. One blank-servicer "
                   "row per index month. Median of billers' median monthly lines per cell "
                   "beneficiary. No rollup of patients across cells.",
    "alignment": "Minnesota-listed IDs with Minnesota enrollment, usable single OIG record, "
                 "zero waiver and reinstatement dates and no waiver state, before the last "
                 "published month. Same-day status 72 starts may share an administrative origin.",
    "interpretation": "Account status and utilization are separate. The files cannot resolve "
                      "the payer, local account, rendering worker or any settled payment.",
}


def _prepare(db):
    db.execute(f"""
        create temp table care_source as
        select nullif(trim(billing_provider_npi_num),'') b,
            nullif(trim(servicing_provider_npi_num),'') s,
            try_cast(claim_from_month || '-01' as date) m,
            total_patients u, total_claim_lines n
        from hcpcs where trim(hcpcs_code)='T1019'
            and total_patients>=12 and total_claim_lines>=total_patients
            and claim_from_month in (select mo from care_index);

        create temp table care_ids as
        select b from (select distinct b from care_source) where {_valid_npi('b')};

        create temp table care_cutoff as
        select max(try_cast(claim_from_month || '-01' as date)) cutoff from hcpcs;

        create temp table care_reference as
        with listed as (
            select trim(npi) b, state, try_strptime(excldate,'%Y%m%d')::date action_date,
                count(*) over (partition by trim(npi)) records, waiverdate, reindate, wvrstate
            from oig
        )
        select b, action_date from listed, care_cutoff
        where records=1 and state='MN' and action_date<cutoff and {_valid_npi('b')}
            and waiverdate='0' and reindate='0' and nullif(trim(wvrstate),'') is null;

        create temp table care_segments as
        select distinct trim(npi) b, state_cd st, enrl_status_cd status,
            enrl_start_dt a, enrl_end_dt z from enrollment
        where trim(npi) in (select b from care_ids union select b from care_reference);

        create temp table care_months as
        with published as (
            select b, m, count(*) filter(s is null) blanks,
                max(n/u) filter(s is null) ratio
            from care_source join care_ids using (b) group by b,m
        )
        select p.*, count(e.b)>0 history, bool_or(st='MN') mn,
            coalesce(bool_or(status='72' and a<=m and (z is null or z>=last_day(m))),
                     false) excluded,
            coalesce(bool_or(status in ('01','02','03','04','05','06')
                and a<=last_day(m) and (z is null or z>=m)),false) active
        from published p left join care_segments e using (b) group by all;
    """)


def _account(db, tag, revision_known, preliminary_from):
    db.execute("create or replace temp table target as select * from care_index where tag=?",
               [tag])
    start, end, rows, months, lines, positive, blank, preliminary, exception = db.execute("""
        select min(mo), max(mo), count(*), count(distinct m), sum(n),
            count(*) filter(amt>0), count(*) filter(s is null), count(*) filter(m>=?),
            bool_or(waiverdate is distinct from '0' or reindate is distinct from '0'
                    or nullif(trim(wvrstate),'') is not null)
        from target
    """, [preliminary_from]).fetchone()
    intervals, aligned = db.execute("""
        select count(*), count(*) filter(a=event_date) from care_segments
        join (select distinct b,event_date from target) using (b) where status='72'
    """).fetchone()
    history, covered, overlap, exclusive, median = db.execute("""
        select bool_or(history), count(*) filter(excluded),
            count(*) filter(excluded and active), count(*) filter(excluded and not active),
            case when count(*) filter(blanks=1)=? then round(median(ratio),2) end
        from care_months join (select distinct b,m from target) using (b,m)
    """, [months]).fetchone()
    billers, enrolled, status72, conflicts, peers, peer_median = db.execute("""
        with billers as (
            select b, bool_or(history) enrolled, bool_or(excluded) has72,
                bool_or(excluded and not active) unopposed,
                case when count(*) filter(blanks=1 and mn)=? then median(ratio) end typical
            from care_months where m in (select m from target) and b not in (select b from target)
            group by b
        )
        select count(*), count(*) filter(enrolled), count(*) filter(has72),
            count(*) filter(has72 and not unopposed), count(typical), round(median(typical),2)
        from billers
    """, [months]).fetchone()
    ids, agrees, cutoff = db.execute("""
        select count(distinct b), count(distinct b) filter(status='72' and a=action_date),
            (select strftime(cutoff,'%Y-%m') from care_cutoff)
        from care_reference join care_segments using (b) where st='MN'
    """).fetchone()
    flags = {
        "unidentified_servicer": blank > 0, "incomplete_blank_panel": median is None,
        "no_matched_peers": not peers, "missing_enrollment": not history,
        "active_overlap": overlap > 0, "verify_exception_scope": exception,
        "revision_unknown": not revision_known,
        "await_final_release": revision_known and preliminary > 0,
    }
    return {
        "policy": _POLICY, "start": start, "end": end, "rows": rows, "months": months,
        "lines": lines, "positive": positive, "blank": blank, "median": median,
        "preliminary": preliminary if revision_known else None,
        "final_rows": rows-preliminary if revision_known else None,
        "intervals": intervals, "aligned_intervals": aligned,
        "covered_months": covered, "overlap_months": overlap, "exclusive_months": exclusive,
        "billers": billers, "with_history": enrolled, "status72": status72,
        "conflicting": conflicts, "peers": peers, "peer_median": peer_median,
        "alignment": {"ids": ids, "aligned": agrees, "before": cutoff},
        "limitations": [key for key, value in flags.items() if value],
        "verify": "Reconcile the final release and corrections to payer account mappings, "
                  "exception scope, service authorization, worker assignments, visit records, "
                  "reversals and settlement records. Retain this question if filtering removes "
                  "all preliminary activity.",
    }


def run(db):
    """Analyze full billing months. Missing or preliminary evidence is never clearance."""
    tags = db.execute("""
        create temp table care_index as select * from h
        where period='after' and flag='selected' and b=id and c='T1019';
        select distinct tag from care_index order by tag
    """).fetchall()
    if not tags:
        return {}
    _prepare(db)
    has_editions = db.execute(
        "select 1 from information_schema.tables where table_name='editions'"
    ).fetchone()
    revision = has_editions and db.execute(
        "select preliminary_from from editions where source='hcpcs'"
    ).fetchone()
    return {tag: _account(db, tag, bool(revision), revision and revision[0]) for tag, in tags}
