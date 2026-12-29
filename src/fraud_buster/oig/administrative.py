"""Dated, exact-identifier context for scoped OIG investigations.

A month can intersect several records. Preserve all of them, but only count
the lead's original procedure rows when reporting post-action volume.
"""

import calendar
from collections import defaultdict
from datetime import date, timedelta

from fraud_buster.curation.common import npi


def _date(value):
    text = str(value or "").strip()
    if text in ("", "0", "00000000"):
        return None
    if (len(text) == 8 and text.isdigit()) or (len(text) == 10 and text[4] == "-"):
        parsed = date.fromisoformat(text)
        if parsed.isoformat() == text or parsed.isoformat().replace("-", "") == text:
            return parsed
    raise ValueError("Invalid source date")


def _interval(fields, editions, issues):
    source, state, start, end, status, description, entity, waiver, waiver_state = fields
    start_date = end_date = waived = None
    valid = True
    try:
        start_date = _date(start)
        end_date = _date(end)
        waived = _date(waiver)
        if not start_date or (
            end_date and (end_date < start_date or source == "oig" and end_date == start_date)
        ):
            raise ValueError("Inconsistent interval")
    except ValueError:
        valid = False
        issues.add("invalid_date")
    indicated = source == "oig" and (
        waiver is None
        or str(waiver).strip() not in ("", "0", "00000000")
        or bool((waiver_state or "").strip())
    )
    if indicated:
        issues.add("verify_waiver_scope")
    if source == "revoked" and entity != "N":
        issues.add("verify_multiple_identifiers")
    sentinel = start_date == date(1900, 1, 1) or end_date == date.max
    if sentinel:
        issues.add("sentinel_date")
    return dict(
        source=source,
        state=state,
        status=status,
        description=description,
        program={"enrollment": "State enrollment", "oig": "OIG exclusion", "revoked": "Medicare"}[
            source
        ],
        entity=entity if source == "enrollment" else None,
        start=str(start_date) if start_date else None,
        end=str(end_date) if end_date else None,
        end_inclusive=source != "oig",
        open_end=valid and not end_date,
        valid=valid,
        sentinel=sentinel,
        waiver_indicated=indicated,
        waiver_state=waiver_state,
        waiver_date=str(waived) if waived else None,
        references=[],
        **editions[source],
    )


def _month(intervals, row):
    first = row["m"]
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    item = {key: row[key] for key in ("party", "role", "source", "period", "rows", "lines", "cents")}
    item.update(month=first.isoformat()[:7], full=[], partial=[], waiver=[])
    statuses = set()
    for record in intervals:
        if record["party"] != row["party"]:
            continue
        if record["waiver_indicated"]:
            w = _date(record["waiver_date"])
            item["waiver"].append(
                "unknown" if not w else "later" if w > last else "boundary" if w > first else "verify"
            )
        if not (record["valid"] and record["available"]):
            continue
        start = _date(record["start"])
        end = _date(record["end"])
        # Reinstatement ends exclusion on the previous day. State enrollment
        # and the Medicare bar use their published end day inclusively.
        if end and not record["end_inclusive"]:
            end -= timedelta(days=1)
        if start > last or (end and end < first):
            continue
        full = start <= first and (not end or end >= last)
        item["full" if full else "partial"].append(record["key"])
        if record["source"] == "enrollment":
            statuses.add(record["status"])
    item.update(competing=len(statuses) > 1, enrollment_missing=not statuses)
    return item


def _rows(db, sql):
    result = db.execute(sql)
    columns = [entry[0].lower() for entry in result.description]
    for values in result.fetchall():
        yield dict(zip(columns, values, strict=True))


def _evidence(db):
    # Use only the selected rows for each exact lead. A separate counterparty
    # observation keeps enrollment for the opposite role out of lead totals.
    db.execute("""
        create or replace temp table admin_obs as
        with services as (
            select tag,id,b,s,role,period,m,n,amt,'hcpcs' as source,'servicing' as other_role
            from h where flag='selected' union all
            select tag,id,b,s,role,period,m,n,amt,'ndc','prescribing'
            from d where flag='selected'
        ), scoped as (
            select v.* from services v join leads using(tag,id)
            join editions using(source) where known_at<=as_of and (id=b or id=s)
        ), actors as (
            select *,id as actor,role as observed_role from scoped
            union all
            select *, if(id=b,s,b),if(id=b,other_role,'billing')
            from scoped where period='after' and b<>s
        )
        select tag,actor,observed_role as role,source,period,m,
            count(*) as rows,sum(n) as lines,
            if(count(*)=count(amt) filter(isfinite(amt)),sum(round(amt*100))::bigint,null) as cents
        from actors group by all;
        create or replace temp table admin_ids as
        select id from leads union select actor from admin_obs;
    """)
    by_id = defaultdict(list)
    # Trim only the join key. Never project identity verification fields.
    for record in _rows(
        db,
        """
        select trim(npi) as id, 'enrollment' as source, state_cd as state,
            enrl_start_dt::varchar as a,enrl_end_dt::varchar as z,
            enrl_status_cd as status,enrl_status_desc as description,
            split_part(prvdr_type_desc,' - ',1) as entity,
            null as waiver,null as waiver_state,enrl_plan_cd as plan_code,
            enrl_plan_desc as plan,file_row_number as ordinal
        from enrollment where trim(npi) in (select id from admin_ids)
        union all
        select trim(npi),'revoked',state_cd,revocation_efctv_dt::varchar,reenrollment_bar_exprtn_dt::varchar,
            'revocation','Medicare reenrollment bar',multiple_npi_flag,null,null,null,null,file_row_number
        from revoked where trim(npi) in (select id from admin_ids)
        union all
        select trim(npi),'oig',state,excldate,reindate,'exclusion','OIG exclusion',
            null,waiverdate,wvrstate,null,null,ref_ord
        from oig where trim(npi) in (select id from admin_ids)
        order by source,ordinal
    """,
    ):
        by_id[record.pop("id")].append(record)
    by_tag = defaultdict(list)
    for row in _rows(db, "select * from admin_obs order by tag,m,actor,source,role,period"):
        by_tag[row["tag"]].append(row)
    return by_id, by_tag


def _case(lead, rows, records, editions):
    issues = set()
    if any(not edition["available"] for edition in editions.values()):
        issues.add("source_unavailable")
    parties = {}
    if npi(lead["id"])[1] == "structurally_valid":
        parties[lead["id"]] = "lead"
    else:
        issues.add("insufficient_identity")
        rows = []
    for row in rows:
        actor = row["actor"]
        if npi(actor)[1] != "structurally_valid":
            issues.add("insufficient_identity")
            continue
        row["party"] = parties.setdefault(actor, f"counterparty-{len(parties)}")
    intervals = []
    for actor, party in parties.items():
        grouped = {}
        for record in records[actor]:
            fields = tuple(
                record[k]
                for k in (
                    "source",
                    "state",
                    "a",
                    "z",
                    "status",
                    "description",
                    "entity",
                    "waiver",
                    "waiver_state",
                )
            )
            if fields not in grouped:
                segment = _interval(fields, editions, issues)
                segment.update(party=party, key=len(intervals))
                grouped[fields] = segment
                intervals.append(segment)
            grouped[fields]["references"].append(
                {k: record[k] for k in ("ordinal", "plan_code", "plan")}
            )
    direct = [r for r in intervals if r["party"] == "lead" and r["available"]]
    state = [r for r in direct if r["source"] == "enrollment"]
    aligned = [r for r in state if r["valid"] and r["state"] == lead["state"] and lead["state"]]
    action = str(lead["event_date"])
    if not any(r["source"] == "oig" and r["valid"] and r["start"] == action for r in direct):
        issues.add("action_unverified")
    timeline = [_month(intervals, row) for row in rows if "party" in row]
    if any(t["enrollment_missing"] for t in timeline):
        issues.add("missing_enrollment")
    if any(t["competing"] for t in timeline):
        issues.add("competing_statuses")
    subject = [r for r in timeline if r["party"] == "lead"]
    post = [r for r in subject if r["period"] == "after" and r["source"] == "hcpcs"]
    license_conflicts = [
        row
        for row in post
        if {("69", "INDIVIDUAL"), ("03", "FACILITY")}
        <= {
            (intervals[key]["status"], intervals[key]["entity"])
            for key in row["full"]
            if intervals[key] in aligned
        }
    ]
    return dict(
        license_conflict_months=len({r["month"] for r in license_conflicts}),
        license_conflict_lines=sum(r["lines"] for r in license_conflicts),
        enrollment_rows=sum(len(r["references"]) for r in state),
        enrollment_intervals=len(state),
        enrollment_plans=len(
            {ref["plan_code"] for r in state for ref in r["references"] if ref["plan_code"]}
        ),
        medicare_matches=sum(len(r["references"]) for r in direct if r["source"] == "revoked"),
        active_end_on_action=any(r["status"] == "03" and r["end"] == action for r in aligned),
        exclusion_start_on_action=any(r["status"] == "72" and r["start"] == action for r in aligned),
        prior_drug_lines_after_revocation=sum(
            r["lines"]
            for r in subject
            if r["source"] == "ndc"
            and r["period"] == "before"
            and any(intervals[i]["source"] == "revoked" for i in r["full"])
        ),
        post_rows=sum(r["rows"] for r in post),
        post_lines=sum(r["lines"] for r in post),
        post_cents=sum(r["cents"] for r in post) if all(r["cents"] is not None for r in post) else None,
        competing_months=len({r["month"] for r in post if r["competing"]}),
        intervals=intervals,
        timeline=timeline,
        issues=sorted(issues),
        scope="A shared identifier or address cannot establish historical identity, role, payer or settlement. "
        "Verify state accounts and waiver scope. Missing segments and Medicare bars cannot determine Medicaid payment. "
        "Linked administrative updates may share one cause.",
    )


def run(db):
    """Return masked summaries for the authorized lead set and pinned editions."""
    editions = {
        k: dict(
            known_at=str(a) if a else None,
            as_of=str(z) if z else None,
            available=bool(a and z and a <= z),
        )
        for k, a, z in db.execute("select source,known_at,as_of from editions").fetchall()
    }
    records, observations = _evidence(db)
    return {
        lead["tag"]: _case(lead, observations[lead["tag"]], records, editions)
        for lead in _rows(db, "select tag,id,state,event_date from leads order by tag")
    }
