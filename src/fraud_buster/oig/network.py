"""Bounded relationship and same-biller checks on authorized public release views."""

from collections import defaultdict

from fraud_buster.curation.common import npi
from fraud_buster.oig.administrative import _rows


def _prepare(db, scope, max_neighbors):
    db.execute("create or replace temp table permitted(id varchar)")
    if scope:
        db.executemany("insert into permitted values (?)", [(s,) for s in scope])
    # An optional narrower scope applies before selection, denominators and expansion.
    allowed = (
        """(b is null or b in (select id from permitted))
        and (s is null or s in (select id from permitted))"""
        if scope is not None
        else "true"
    )
    for source, secondary, code, count in [
        ("hcpcs", "servicing_provider_npi_num", "hcpcs_code", "total_patients"),
        ("ndc", "prescribing_provider_npi_num", "national_drug_code", "total_unique_beneficiaries"),
    ]:
        db.execute(f"""
            create or replace temp view net_{source} as select * from (
                select nullif(trim(billing_provider_npi_num),'') b,nullif(trim({secondary}),'') s,
                   trim({code}) c,claim_from_month mo,total_claim_lines n,{count} u,total_paid amt,
                   '{source}' as source from {source}
            ) where {allowed} and source in (select source from editions where known_at<=as_of);
        """)
    db.execute(f"""
        create or replace temp table net_targets as select tag,id from leads
            where {"id in (select id from permitted)" if scope is not None else "true"};
        create or replace temp table net_events as
        with authorized as (
            select tag,id,role,b,s,c,mo,period,n,u,amt,ord,'hcpcs' as source from h where flag='selected'
            union all
            select tag,id,role,b,s,c,mo,period,n,u,amt,ord,'ndc' from d where flag='selected'
        )
        select a.*,if(b=id,s,b) as peer from authorized a join net_targets using(tag,id)
        join editions using(source) where {allowed} and known_at<=as_of and (id=b or id=s);
        create or replace temp table net_edges(tag varchar, peer varchar);
    """)
    issues = defaultdict(set)
    selected = []
    candidates = db.execute(
        """
        select tag,id,peer from net_events where period='after'
        group by all order by tag,sum(n) desc,peer limit ?
    """,
        [max_neighbors + 1],
    ).fetchall()
    for tag, id_, peer in candidates:
        if npi(id_)[1] != "structurally_valid" or npi(peer)[1] != "structurally_valid":
            issues[tag].add("missing_roles")
        elif peer != id_:
            selected.append((tag, peer))
    if len(candidates) > max_neighbors:
        for tag, _, _ in candidates:
            issues[tag].add("graph_cap")
    if selected:
        db.executemany("insert into net_edges values (?,?)", selected[:max_neighbors])
    db.execute("""
        create or replace temp table net_focus as
        select * from (from net_hcpcs union all from net_ndc)
        where b in (select peer from net_edges) or s in (select peer from net_edges);
        create or replace temp table net_adjacent as
        with neighbors as (
            select peer,s as other,mo from net_focus join (select distinct peer from net_edges) on b=peer
            union all
            select peer,b,mo from net_focus join (select distinct peer from net_edges) on s=peer
        )
        select peer,other,max(mo) as latest from neighbors
        where peer is distinct from other group by all;
        create or replace temp table net_actions as
        select trim(npi) as actor,'oig' as program,
            min(try_strptime(excldate,'%Y%m%d')::date) as dt from oig
            where 'oig' in (select source from editions where known_at<=as_of) group by 1
        union all
        select trim(npi),'medicare',min(revocation_efctv_dt::date) from revoked
            where 'revoked' in (select source from editions where known_at<=as_of) group by 1;
    """)
    return issues


def _graph(db, issues, limit):
    # Limit both traversals, ignore self loops and avoid walking back to the
    # same lead. A restricted or truncated search cannot support a negative.
    reached = defaultdict(dict)
    direct = defaultdict(set)
    targets = dict(db.execute("select tag,id from net_targets").fetchall())
    for tag, peer, mo in db.execute("""select tag,peer,max(mo) from net_events join net_edges
            using(tag,peer) where period='after' group by all""").fetchall():
        direct[tag].add(peer)
        reached[tag][peer] = mo
    lead_ids = set(targets.values())
    for tag, other, mo, available in db.execute(
        """
        select tag,other,max(latest) as mo,count(*) over(partition by tag) as available
        from net_edges join net_adjacent using(peer)
        join net_targets using(tag) where other is distinct from id group by tag,other
        qualify row_number() over(partition by tag order by other nulls first)<=?
    """,
        [limit + 1],
    ).fetchall():
        if available > limit:
            issues[tag].add("graph_cap")
        if other in lead_ids:
            continue
        if npi(other)[1] != "structurally_valid":
            issues[tag].add("missing_roles")
        elif len(reached[tag]) >= limit and other not in reached[tag]:
            issues[tag].add("graph_cap")
        else:
            reached[tag][other] = max(mo, reached[tag].get(other, mo))
    actions = defaultdict(dict)
    for actor, program, dt in db.execute("""from net_actions where actor in (
            select peer from net_edges union select other from net_adjacent)""").fetchall():
        actions[actor][program] = dt
    reciprocal = db.execute("""
        with directions as (
            select distinct b,s from net_focus where b<>s and
               b in (select peer from net_edges) and s in (select peer from net_edges)
        )
        select x.b,x.s from directions x join directions y on x.b=y.s and x.s=y.b
        where x.b<x.s""").fetchall()
    results = {}
    for tag, id_ in targets.items():
        peers = direct[tag]
        touched = set(reached[tag])
        shared = set()
        for other, identifier in targets.items():
            if other != tag:
                shared.update(touched.intersection(reached[other]))
                if identifier in peers or id_ in direct[other]:
                    shared.add(identifier)
        later = at_start = boundary = 0
        for actor, mo in reached[tag].items():
            for dt in actions[actor].values():
                if not dt:
                    issues[tag].add("unknown_action_date")
                elif dt.isoformat() <= mo + "-01":
                    at_start += 1
                elif dt.isoformat()[:7] == mo:
                    boundary += 1
                else:
                    later += 1
        results[tag] = dict(
            direct_counterparties=len(peers),
            direct_oig=sum("oig" in actions[p] for p in peers),
            direct_medicare=sum("medicare" in actions[p] for p in peers),
            shared_connections=len(shared),
            later_actions=later,
            actions_by_month_start=at_start,
            boundary_actions=boundary,
            second_counterparties=len(reached[tag].keys() - peers),
            reciprocal_pairs=sum(a in peers and b in peers for a, b in reciprocal),
        )
    return results


def _pairs(db):
    # One denominator per observed directional pair and source. Preserve
    # missing opposite roles even when no edge can be traversed for them.
    db.execute("""
        create or replace temp table net_pairs as
        select ev.* from net_events ev join net_edges using(tag,peer)
        where (tag,role,source,peer) in (
            select (tag,role,source,peer) from net_events where period='after'
        );
    """)
    changes = defaultdict(list)
    for row in _rows(
        db,
        """
        with counts as (
            select tag,role,source,peer,c as code,
                count(distinct mo) filter(period='before') as before_months,
                count(distinct mo) filter(period='after') as after_months,
                sum(n) filter(period='before') as before_lines,
                sum(n) filter(period='after') as after_lines
                from net_pairs where source='hcpcs' group by all
        )
        select *,round(100*(after_lines*before_months/(before_lines*after_months)-1),1) as change_pct
        from counts where before_months>0 and after_months>0 order by tag,code
    """,
    ):
        changes[tuple(row.pop(k) for k in ("tag", "role", "source", "peer"))].append(row)
    pairs = defaultdict(list)
    for row in _rows(
        db,
        """
        with matches as (
            select distinct tag,role,source,peer,id,mo from net_pairs where period='after'
        ), volume as (
            select tag,role,source,peer,sum(n) as denominator_lines,
                coalesce(sum(n) filter(b is null or s is null),0) as missing_lines,
                count(distinct b) filter(role='billing' and b<>id) as other_billers,
                count(distinct s) filter(role<>'billing' and s<>id) as other_secondary
            from matches join net_focus using(source,mo)
            where if(role='billing',s,b)=peer group by all
        ), history as (
            select tag,role,source,peer,count(distinct mo) as months,
                min(mo) as first_month,max(mo) as last_month,
                count(distinct mo) filter(period='after') as post_months,
                sum(n) filter(period='after') as post_lines from net_pairs group by all
        )
        from history join volume using(tag,role,source,peer) order by tag,post_lines desc,peer,role,source
    """,
    ):
        row["changes"] = changes[(row["tag"], row["role"], row["source"], row.pop("peer"))]
        pairs[row.pop("tag")].append(row)
    return pairs


def _codes(db):
    pairs = defaultdict(list)
    for row in _rows(
        db,
        """
        select x.tag,x.c as left_code,y.c as right_code,count(*) as pairs,
            count(*) filter(x.n=y.n and x.u=y.u) as same_counts
        from net_events x join net_events y using(tag,b,s,mo,source,period)
        where x.source='hcpcs' and x.period='after' and x.c<y.c
        group by all having same_counts>0 order by x.tag,left_code,right_code
    """,
    ):
        pairs[row.pop("tag")].append(row)
    return pairs


def _switches(db):
    # Find an observed code disappearing after consecutive months and a new
    # set appearing in the next two months. Recheck at that biller for all IDs.
    shifts = defaultdict(list)
    for row in _rows(
        db,
        """
        with spans as (
            select tag,peer,c,min(mo) as first_month,max(mo) as last_month,count(distinct mo) as months
            from net_pairs where role='servicing' and source='hcpcs' group by all
        ), candidates as (
            select a.tag,a.peer,a.c as from_code,a.last_month as prior_month,
                strftime((a.last_month||'-01')::date+interval 1 month,'%Y-%m') as next_month,
                list(b.c order by b.c) as to_codes
            from spans a join spans b using(tag,peer)
            where a.months>=2 and date_diff('month',(a.last_month||'-01')::date,(b.first_month||'-01')::date)
                between 1 and 2 group by all having min(b.first_month)=next_month
        ), ids as (
            select t.*,s,bool_or(mo=prior_month and c=from_code) as used_before,
                bool_or(mo=next_month and list_contains(to_codes,c)) as used_after
            from candidates t join net_focus on b=peer
            where source='hcpcs' and mo in (prior_month,next_month) and s is not null group by all
        )
        select tag,from_code,to_codes,prior_month,next_month,
            count(*) filter(used_before) as prior_ids,count(*) filter(used_after) as next_ids,
            count(*) filter(used_before and used_after) as both
        from ids group by tag,peer,from_code,to_codes,prior_month,next_month
        order by tag,"both" desc,prior_month,from_code,peer
    """,
    ):
        shifts[row.pop("tag")].append(row)
    return shifts


def _rates(db):
    # Compare positive published cents per released line at the same code,
    # month and role structure. Cross-products avoid rounded rate ties.
    return {
        row.pop("tag"): row
        for row in _rows(
            db,
            """
        with subjects as (
            select tag,ord,c,mo,b,s,n,role,round(amt*100)::hugeint as cents from net_events
            where source='hcpcs' and period='after' and isfinite(amt) and round(amt*100)>0
        ), comparators as (
            select t.tag,t.ord,t.c,t.mo,
                (p.s is distinct from t.b and p.b<>t.b and
                    (t.s is null or (p.s is distinct from t.s and p.b<>t.s))) as national,
                (t.role='servicing' and p.b=t.b and p.s<>t.s or
                    t.role='billing' and p.s=t.s and p.b<>t.b) as partner,
                round(p.amt*100)::hugeint*t.n>=t.cents*p.n as higher
            from subjects t join net_hcpcs p using(c,mo)
            where p.b is not null and isfinite(p.amt) and round(p.amt*100)>0 and p.u>=12 and p.n>=p.u
            and ((t.s is null and p.s is null) or (t.b=t.s and p.b=p.s) or (t.s<>t.b and p.s<>p.b))
        ), rates as (
            select tag,ord,c,mo,count(*) filter(national) peers,
                count(*) filter(national and higher) ge_peers,
                count(*) filter(partner) as same_partner,
                count(*) filter(partner and higher) as ge_partner
            from comparators group by all
        )
        select tag,count(*) filter(peers>=100) as compared,
            count(*) filter(peers>=100 and (1+ge_peers)*20<=peers+1) as top_five,
            count(*) filter(same_partner>=10) as partner_compared,
            count(*) filter(same_partner>=10 and (1+ge_partner)*20<=same_partner+1) as partner_top_five,
            count(*) filter(peers>=100 and (1+ge_peers)*20<=peers+1 and same_partner>=10 and
                (1+ge_partner)*20>same_partner+1) as high_only_national
        from rates group by tag
    """,
        )
    }


def run(db, *, scope=None, max_neighbors=5000):
    """Analyze two hops in the approved release. Optional scope narrows every view."""
    if not isinstance(max_neighbors, int) or not 1 <= max_neighbors <= 5000:
        raise ValueError("Network budget must be between 1 and 5000")
    issues = _prepare(db, scope, max_neighbors)
    graph = _graph(db, issues, max_neighbors)
    pairs = _pairs(db)
    codes = _codes(db)
    switches = _switches(db)
    rates = _rates(db)
    totals = {
        t: (lines, zero, months)
        for t, lines, zero, months in db.execute("""
        select tag,sum(n),count(*) filter(amt=0),count(distinct mo) from net_events
        where source='hcpcs' and period='after' group by tag
    """).fetchall()
    }
    absent = bool(
        db.execute("select count(*) from editions where (known_at<=as_of) is not true").fetchone()[0]
    )
    truncated = any("graph_cap" in i for i in issues.values())
    for tag, result in graph.items():
        lines, zero, months = totals.get(tag, (0, 0, 0))
        if scope is not None:
            issues[tag].add("restricted")
        if absent:
            issues[tag].add("unavailable_source")
        if truncated:
            issues[tag].add("graph_cap")
        if any(rel["missing_lines"] for rel in pairs[tag]):
            issues[tag].add("missing_roles")
        if truncated or scope is not None or absent:
            result["shared_connections"] = None
        result.update(
            post_lines=lines,
            zero_rows=zero,
            single_month=months == 1,
            relationships=pairs[tag],
            transitions=switches[tag],
            paired_codes=codes[tag],
            rate_comparisons=rates.get(
                tag,
                dict(
                    compared=0, top_five=0, partner_compared=0, partner_top_five=0, high_only_national=0
                ),
            ),
            coverage_exceptions=sorted(issues[tag] | {"suppression"}),
            scope="Observed public links only. Suppression or unknown roles can hide links. "
            "Compare positive amounts per line at the same biller before individual attribution. "
            "Use dated enrollment evidence for competing statuses. Co-occurrence cannot establish "
            "ownership, shared patients, independent corroboration or clearance.",
        )
    return graph
