"""Aggregate-only descriptive replay on the already screened 2024 release."""
from fraud_buster.playbook.patterns import compare_holdout, freeze_holdout, turnover


def _bounded(db, query, maximum):
    """Read at most one extra row to identify an over-budget scope. Never truncate."""
    rel = db.sql(query).limit(maximum + 1)
    rows = rel.to_arrow_table()
    return None if rows.num_rows > maximum else rows.to_pylist()


def holdout(db, features: list[str], edges: list[str], *, max_windows=20000, max_edges=400000):
    """Read verified paired partitions. No provider-level records leave this call.

    All identities from both roles before 2024 are development identities. Only
    Sep–Dec 2024 endpoints have all nine months after that cutoff. The release
    was already screened, so even a matched result is strictly exploratory.
    """
    if not features or len(set(features)) != len(features) or len(set(edges)) != len(edges) or len(features) != len(edges):
        raise ValueError('Expected nonempty, paired, unique partition lists')
    report = dict(status='unavailable', ranking='defer', exploratory=None, reason='scope_exceeds_budget',
                  development_end='2023-12', endpoints=['2024-09', '2024-10', '2024-11', '2024-12'],
                  volume_tolerance_pct=10, max_windows=max_windows, max_edges=max_edges)
    # Use a private cursor for all views and temporary tables. Distinct prior
    # identities are the only population-wide intermediate. Restrict by biller
    # before recovering monthly histories or matching any controls.
    with db.cursor() as con:
        con.register('holdout_monthly', con.read_parquet(features))
        con.register('holdout_links', con.read_parquet(edges))
        con.execute("""
            CREATE TEMP TABLE development_ids AS
            SELECT DISTINCT billing_npi AS id FROM holdout_monthly WHERE service_month<'2024-01'
            UNION SELECT DISTINCT target_npi AS id FROM holdout_links WHERE service_month<'2024-01'
        """)
        con.execute("""
            CREATE TEMP TABLE eligible_ends AS
            SELECT billing_npi, hcpcs, service_month AS first_end,
                minimum_scoring_lines >= 100 AND minimum_scoring_lines*2 > baseline_twice*4 AS flagged
            FROM holdout_monthly ANTI JOIN development_ids ON id=billing_npi
            WHERE service_month BETWEEN '2024-09' AND '2024-12' AND eligibility='evaluable'
        """)
        windows = _bounded(con, """
            WITH series AS (
                SELECT *, lag(first_end) OVER sequence AS previous_end, lag(flagged) OVER sequence AS was_flagged
                FROM eligible_ends WINDOW sequence AS (PARTITION BY billing_npi,hcpcs ORDER BY first_end)
            )
            SELECT billing_npi, hcpcs, first_end, flagged FROM series
            WHERE NOT flagged OR NOT coalesce(was_flagged, false)
               OR date_diff('month',strptime(previous_end,'%Y-%m'),strptime(first_end,'%Y-%m')) > 1
        """, max_windows)
        if windows is None:
            return report
        con.execute("CREATE TEMP TABLE scoped_pairs AS SELECT DISTINCT billing_npi, hcpcs FROM eligible_ends")
        links = _bounded(con, """
            SELECT source_npi,target_npi,hcpcs,service_month,released_lines
            FROM holdout_links l SEMI JOIN scoped_pairs p ON l.source_npi=p.billing_npi AND l.hcpcs=p.hcpcs
            WHERE service_month BETWEEN '2024-01' AND '2024-12'
        """, max_edges)
        if links is None:
            return report
        monthly = _bounded(con, """
            SELECT billing_npi,hcpcs,service_month,known_role_fraction,released_lines
            FROM holdout_monthly SEMI JOIN scoped_pairs USING(billing_npi,hcpcs)
            WHERE service_month BETWEEN '2024-01' AND '2024-12'
        """, max_windows * 12)
        if monthly is None:
            return report
        earlier = con.sql("""
            SELECT count(DISTINCT billing_npi) FROM holdout_monthly SEMI JOIN development_ids ON id=billing_npi
            WHERE service_month BETWEEN '2024-09' AND '2024-12' AND eligibility='evaluable'
        """).fetchone()[0]
        # The biller anti-join is complete. Only previously seen servicing IDs
        # appearing in the new cohort need to cross into the Python matcher.
        con.execute('CREATE TEMP TABLE active_partners (id VARCHAR)')
        con.execute('INSERT INTO active_partners SELECT unnest(?)', [sorted({r['target_npi'] for r in links})])
        overlap = con.sql('SELECT id FROM active_partners SEMI JOIN development_ids USING(id) ORDER BY id').fetchall()

    sample = turnover(windows, monthly, links)
    development = dict(keys=[], identities=[r[0] for r in overlap])
    frozen = freeze_holdout(development, sample, development_end=report['development_end'],
                            volume_tolerance_pct=report['volume_tolerance_pct'])
    comparison = compare_holdout(frozen, sample)
    eligible_flags = [r for r in sample['observations'] if r['flagged']]
    prior = set(development['identities'])
    new_flags = sum(prior.isdisjoint(r['servicing_npis']) for r in eligible_flags)
    return report | dict(reason='preliminary_2024_already_screened', exploratory=comparison,
                         scope=dict(excluded_prior_billers=earlier, window_count=len(windows),
                                    first_flags=sum(r['flagged'] for r in windows),
                                    eligible_flags=len(eligible_flags),
                                    flags_without_prior_partners=new_flags,
                                    window_gaps=sample['reasons']))
