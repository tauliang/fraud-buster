"""Independent replay checks. Export aggregate receipts only, never the joined rows."""

from pathlib import Path
from tempfile import TemporaryDirectory

from fraud_buster.investigations.curation import _valid_npi
from fraud_buster.investigations.hypotheses import GROWTH
from fraud_buster.oig.release import identity

# Canonical SHA-256 of sorted tuples in the independent, pre-epic comparison.
# Growth uses all verified candidate partitions. The two row receipts use the
# verified procedure extract and the independently prepared locator selection.
_GROWTH = "9ad43f7e106475bf2f21b7622efc3032b1b7632bd62f48cc34fd73f7e30c4a6a"
_LOCATORS = "d423650eed3dc192180393c2abcbdc9d80cdc5fb32035c19dceed6bc1f0d9611"
_ROWS = "e3e1d26bc7307e570e42a5ad6c00b4a613a87ee752d47274deea20df2839a6c8"


def _check(ok, name):
    if not ok:
        raise ValueError(f"Replay drift in {name}")


def _partition(db):
    # Rebuild independently at the physical grain before rolling up billers.
    # Eight monthly lags suffice because each biller/code has one row per month.
    lagged = ", ".join(f"lag(n,{i}) over w n{i}" for i in range(1, 9))
    return db.execute(f"""
        with unique_rows as (
            select b,s,c,m,min(n) n,min(u) u from comparison_part
            group by b,s,c,m having count(*)=1
        ), ids as (
            select b from (select distinct b from comparison_part) where {_valid_npi("b")}
        ), months as (
            select b,c,m,sum(n)::bigint n from unique_rows join ids using (b)
            where u>=12 and n>=u and regexp_full_match(c,'[A-Z0-9]{{5}}') and m is not null
            group by b,c,m
        ), series as (
            select b,c,m,n,lag(m,8) over w first_month, {lagged}
            from months window w as (partition by b,c order by m)
        ), windows as (
            select b,c,m,least(n,n1,n2) minimum_scoring_lines,
                list_sort([n8,n7,n6,n5,n4,n3]) counts
            from series where date_diff('month',first_month,m)=8
        ), features as (
            select b,c,m,minimum_scoring_lines,counts[3]+counts[4] baseline_twice,
                'evaluable' eligibility from windows
        )
        select b,c,strftime(m,'%Y-%m'),minimum_scoring_lines,baseline_twice
        from features where {GROWTH}
    """).fetchall()


def verify_growth(db, historical=False):
    """Retest the existing growth rule without using the investigation's feature tables."""
    source = """
        select nullif(trim(billing_provider_npi_num),'') b,
            nullif(trim(servicing_provider_npi_num),'') s, trim(hcpcs_code) c,
            try_strptime(claim_from_month,'%Y-%m')::date m,
            total_claim_lines n,total_patients u from hcpcs
    """
    rows = []
    if not historical:
        db.execute("create or replace temp view comparison_part as " + source)
        rows.extend(_partition(db))
    else:
        # The release runner creates a dedicated, private spill root per run.
        root = Path(
            db.execute("select current_setting('temp_directory')").fetchone()[0]
        )
        if not root.is_absolute():
            raise ValueError("Historical growth requires a private spill directory")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root) as temp:
            target = str(Path(temp) / "growth").replace("'", "''")
            db.execute(f"""
                copy (select *,hash(b)%48 bucket from ({source}))
                to '{target}' (format parquet, partition_by (bucket), compression snappy)
            """)
            for folder in sorted((Path(temp) / "growth").glob("bucket=*")):
                db.read_parquet(str(folder / "*.parquet")).create_view(
                    "comparison_part", replace=True
                )
                rows.extend(_partition(db))
    digest = identity(sorted(rows))
    _check(not historical or digest == _GROWTH, "growth")
    return {"alerts": len(rows), "sha256": digest, "historical": historical}


def _independent_rows(db):
    # Re-read the original cells and dated source directly. In particular, do
    # not start at the screen's list of leads or widen matches to a biller.
    db.execute(f"""
        create or replace temp table audit_actions as
        with dates as (
            select trim(npi) id, try_strptime(excldate,'%Y%m%d')::date effective,
                case when coalesce(trim(reindate),'') in ('','0','00000000')
                     then date '9999-12-31' else try_strptime(reindate,'%Y%m%d')::date end end_date
            from oig
            where coalesce(trim(waiverdate),'') in ('','0','00000000')
                and nullif(trim(wvrstate),'') is null
        )
        select distinct * from dates where effective<end_date and {_valid_npi("id")};

        create or replace temp table audit_cells as
        select file_row_number ord, nullif(trim(billing_provider_npi_num),'') b,
            nullif(trim(servicing_provider_npi_num),'') s, trim(hcpcs_code) c,
            claim_from_month mo, try_strptime(claim_from_month,'%Y-%m')::date m,
            total_claim_lines n,total_patients u,round(total_paid*100)::bigint cents
        from hcpcs where b in (select id from audit_actions) or s in (select id from audit_actions);

        create or replace temp table audit_matched as
        with parties as (
            select *,b id from audit_cells union all
            select *,s id from audit_cells where b is distinct from s
        )
        select p.*, min(a.effective) event_date
        from parties p join audit_actions a using (id)
        where p.m>=a.effective and last_day(p.m)<a.end_date and p.n>=p.u and p.u>=12
            and {_valid_npi("p.b")} and regexp_full_match(p.c,'[A-Z0-9]{{5}}')
        group by all
    """)
    # Compare multisets. A duplicate in the exported ledger is a mismatch,
    # even if the number of unique physical ordinals remains unchanged.
    (delta,) = db.execute("""
        with expected as (
            select id,b,s,c,mo,n,u,ord,cents,event_date,
                case when b=s then 'both' when b=id then 'billing' else 'servicing' end as role
            from audit_matched
        ), actual as (
            select id,b,s,c,mo,n,u,ord,round(amt*100)::bigint cents,event_date,role
            from h where period='after' and flag='selected'
        )
        select count(*) from (
            (from expected except all from actual) union all (from actual except all from expected)
        )
    """).fetchone()
    _check(delta == 0, "physical procedure rows")
    return db.execute("""
        select tag,ord,role,c,mo,n,u,round(amt*100)::bigint cents,
            coalesce(m>=preliminary_from,false) preliminary,
            (amt>0 and not preliminary and b=id and u>=20
                and date_diff('month',event_date,m)+if(day(event_date)=1,1,0)>3) narrow
        from h cross join (select preliminary_from from editions where source='hcpcs')
        where period='after' and flag='selected' order by all
    """).fetchall()


def _verify_locators(evidence, rows, publisher):
    by_tag = {}
    for row in rows:
        by_tag.setdefault(row[0], set()).add(row[:5])
    _check(set(evidence) == set(by_tag), "packet set")
    published = {r[:5]: r[5:9] for r in rows}
    selected = []
    for tag, packet in evidence.items():
        passes = [row for row in rows if row[0] == tag and row[-1]]
        _check(
            packet["views"]["narrow"]
            == {"rows": len(passes), "lines": sum(r[5] for r in passes)},
            "narrow view",
        )
        req = packet["requests"]
        _check(req["draft"]["sent"] is False, "request side effect")
        _check(req["source_rows"] == len(by_tag[tag]), "source count")
        _check(req["selected"] == len(req["locators"]) > 0, "locator count")
        for ref in req["locators"]:
            key = (tag, ref["ordinal"], ref["role"], ref["code"], ref["month"])
            _check(key in by_tag[tag] and ref["sha256"] == publisher, "locator")
            n, _, cents, preliminary = published[key]
            grade = "preliminary" if preliminary else "earlier"
            _check(
                (ref["source"], ref["lines"], ref["cents"], ref["grade"])
                == ("hcpcs", n, cents, grade),
                "locator attributes",
            )
            selected.append(key)
    _check(len(selected) == len(set(selected)), "duplicate locator")
    return sorted(selected)


def _controls(evidence):
    """Named acceptance assertions for the pinned historical releases only."""

    def expect(record, **expected):
        _check(
            all(record.get(k) == v for k, v in expected.items()), "historical controls"
        )

    (dental,) = evidence["O06"]["dental"]["episodes"]
    expect(dental, rows=21, codes=14, lines=2361, doubles=16, double_lines=2004)
    expect(dental["matched"], peers=697, max_doubles=2)
    expect(dental["windows"]["same"], windows=178086, ids=9474, count_met=0)
    expect(dental["windows"]["distinct"], both_met=2)
    expect(dental["rates"], peers=1, codes=14, single_on_double=10)
    expect(dental["smaller"], all_doubled=1)
    expect(dental["proxy"]["focus"], rows=1054, doubles=18)
    expect(dental["proxy"]["adjacent"], rows=2050, doubles=3)
    expect(dental["proxy"]["next_year"], rows=1073, doubles=0)
    care = evidence["O03"]["homecare"]
    expect(
        care,
        rows=7,
        lines=3348,
        positive=7,
        blank=7,
        preliminary=7,
        aligned_intervals=1,
        exclusive_months=7,
        billers=6180,
        with_history=5463,
        status72=29,
        conflicting=29,
        peers=114,
        median=28.71,
        peer_median=30.48,
    )
    expect(care["alignment"], ids=29, aligned=28)
    first = evidence["O01"]["continuity"]
    expect(
        first["cohort"],
        references=7169,
        eligible=2581,
        visible=45,
        full12=2,
        eligible24=32,
        full24=2,
    )
    expect(
        first["transport"],
        lines=74955,
        months=31,
        previous_lines=1648,
        last_lines=1024,
        peers=358,
        no_enrollment=88,
        no_return=1,
    )
    expect(evidence["O02"]["continuity"], servicing_months=34, full12=True, full24=True)
    expect(evidence["O04"]["continuity"], billing_months=43, full12=True, full24=True)
    expect(
        evidence["O04"]["continuity"]["license"], months=13, lines=3626, preliminary=12
    )
    expect(evidence["O07"]["continuity"], pattern="short_tail", billers_continuing=1)
    expect(
        evidence["O09"]["administrative"],
        prior_drug_lines_after_revocation=400,
        post_cents=0,
    )
    expect(evidence["O11"]["administrative"], post_lines=14, active_end_on_action=True)
    expect(evidence["O02"]["network"]["transitions"][0], both=34, next_ids=36)
    expect(evidence["O05"]["network"], reciprocal_pairs=1)
    expect(evidence["O08"]["network"]["relationships"][0], missing_lines=614)
    expect(evidence["O10"]["network"], single_month=True)


def verify(db, evidence, historical=False):
    """Compare the complete packet set to its source. Return a stable audit receipt."""
    rows = _independent_rows(db)
    (publisher,) = db.execute(
        "select sha256 from editions where source='hcpcs'"
    ).fetchone()
    locators = _verify_locators(evidence, rows, publisher)
    physical = {r[1]: r[5] for r in rows}
    narrow = {r[1]: r[5] for r in rows if r[-1]}
    result = {
        "rows": len(physical),
        "lines": sum(physical.values()),
        "packets": len(evidence),
        "locators": len(locators),
        "narrow_rows": len(narrow),
        "narrow_lines": sum(narrow.values()),
        "narrow_leads": len({r[0] for r in rows if r[-1]}),
        "rows_sha256": identity(rows),
        "locators_sha256": identity(locators),
        "historical": historical,
    }
    if historical:
        _check(result["rows_sha256"] == _ROWS, "historical ordinals")
        _check(result["locators_sha256"] == _LOCATORS, "historical locators")
        _controls(evidence)
    return result
