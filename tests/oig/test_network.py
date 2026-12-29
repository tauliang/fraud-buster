import json
import duckdb
import pytest
from fraud_buster.oig.network import run


A, B, C = "1234567893", "1000000004", "1999999984"


@pytest.fixture
def graph():
    with duckdb.connect() as db:
        db.execute("""
            create table leads(tag varchar,id varchar,event_date date);
            create table hcpcs(billing_provider_npi_num varchar, servicing_provider_npi_num varchar,
                hcpcs_code varchar, claim_from_month varchar,total_claim_lines int,total_patients int,total_paid double);
            create table ndc(billing_provider_npi_num varchar, prescribing_provider_npi_num varchar,
                national_drug_code varchar, claim_from_month varchar,total_claim_lines int,
                total_unique_beneficiaries int,total_paid double);
            create table editions as select source,date '2024-01-01' known_at,date '2025-01-01' as_of
                from unnest(['hcpcs','ndc','oig','revoked']) x(source);
            create table oig(npi varchar,excldate varchar);
            create table revoked(npi varchar,revocation_efctv_dt date);
            create view h as with x as (select billing_provider_npi_num b,servicing_provider_npi_num s,
                hcpcs_code c,claim_from_month mo, (mo||'-01')::date m,total_claim_lines n,
                total_patients u,total_paid amt,row_number() over () as ord from hcpcs)
            select *,if(b=s,'both',if(b=id,'billing','servicing')) as role,
                if(m>=event_date,'after',if(last_day(m)>=event_date,'boundary','before')) as period,
                'selected' flag from x join leads on id=b or id=s;
            create view d as with x as (select billing_provider_npi_num b,prescribing_provider_npi_num s,
                national_drug_code c,claim_from_month mo, (mo||'-01')::date m,total_claim_lines n,
                total_unique_beneficiaries u,total_paid amt,row_number() over () as ord from ndc)
            select *,if(b=s,'both',if(b=id,'billing','prescribing')) as role,
                if(m>=event_date,'after','before') as period,'selected' flag
                from x join leads on id=b or id=s;
        """)
        db.execute("insert into leads values ('L1',?,'2020-06-12')", [A])
        yield db


def add(db, b, s, c="99214", mo="2020-07", n=21, amt=100):
    db.execute("insert into hcpcs values (?,?,?,?,?,12,?)", [b, s, c, mo, n, amt])


def test_shared_peer_later_action_cycle_and_missing(graph):
    graph.execute("insert into leads values ('L2',?,'2020-06-12')", [B])
    graph.execute("insert into oig values (?,'20201001')", [C])
    graph.execute("insert into revoked values (?,'2020-06-15')", [C])
    add(graph, C, A)
    add(graph, C, B)
    add(graph, C, None, n=70)
    add(graph, C, C)
    results = run(graph)
    for case in results.values():
        assert case["direct_counterparties"] == case["shared_connections"] == 1
        assert case["direct_oig"] == case["direct_medicare"] == 1
        assert case["later_actions"] == 1
        assert case["relationships"][0]["missing_lines"] == 70
        assert "missing_roles" in case["coverage_exceptions"]
        assert case["single_month"]
        assert not any(x in json.dumps(case) for x in (A, B, C))
    limited = run(graph, scope={A, C})["L1"]
    assert limited["shared_connections"] is None
    assert "restricted" in limited["coverage_exceptions"]


def test_reciprocal_codes_and_caps(graph):
    add(graph, B, A, "U0003")
    add(graph, B, A, "U0005")
    add(graph, C, A)
    add(graph, C, B)
    add(graph, B, C)
    case = run(graph)["L1"]
    assert case["reciprocal_pairs"] == 1
    assert case["paired_codes"] == [dict(left_code="U0003", right_code="U0005", pairs=1, same_counts=1)]
    case = run(graph, max_neighbors=1)["L1"]
    assert case["shared_connections"] is None
    assert "graph_cap" in case["coverage_exceptions"]


def test_date_split_decline_and_controls(graph):
    add(graph, A, B, mo="2020-05", n=60)
    add(graph, A, B, mo="2020-06", n=30)
    add(graph, A, B, n=15, amt=0)
    add(graph, C, B, n=17, amt=0)
    add(graph, A, None, n=12, amt=0)
    case = run(graph)["L1"]
    assert case["zero_rows"] == 2 and case["post_lines"] == 27
    rel = case["relationships"][0]
    assert rel["months"] == 3 and rel["other_billers"] == 1
    change = rel["changes"][0]
    assert change["code"] == "99214" and change["change_pct"] == -75.0
    assert change["before_months"] == change["after_months"] == 1


def test_biller_change_and_positive_rates(graph):
    for s in (A, C):
        for mo in ("2020-07", "2020-08"):
            add(graph, B, s, "H2010", mo)
        add(graph, B, s, "99222", "2020-09")
        add(graph, B, s, "99232", "2020-10")
    case = run(graph)["L1"]
    shift = case["transitions"][0]
    assert shift["from_code"] == "H2010" and shift["to_codes"] == ["99222", "99232"]
    assert shift["prior_ids"] == shift["next_ids"] == shift["both"] == 2
    assert case["rate_comparisons"]["partner_compared"] == 0
    assert case["rate_comparisons"]["compared"] == 0


def test_prescriber_second_hop_and_later_action(graph):
    graph.execute("insert into ndc values (?,?,'12345678901','2020-08',22,14,0)", [B, A])
    graph.execute("insert into ndc values (?,?,'12345678901','2020-08',30,18,10)", [B, C])
    graph.execute("insert into oig values (?,'20201001')", [C])
    case = run(graph)["L1"]
    assert case["relationships"][0]["role"] == "prescribing" and case["later_actions"] == 1
    assert case["post_lines"] == 0


def test_single_directed_edge_is_not_reciprocal(graph):
    add(graph, B, A)
    add(graph, C, A)
    add(graph, B, C)
    assert run(graph)["L1"]["reciprocal_pairs"] == 0
    assert not run(graph, scope={C})
    with pytest.raises(ValueError):
        run(graph, max_neighbors=0)


def test_different_national_and_partner_rate_support(graph):
    add(graph, B, A, amt=200)
    for i in range(100):
        add(graph, f"outside{i}", f"different{i}", amt=20)
    for i in range(10):
        add(graph, B, f"local{i}", amt=202)
    rates = run(graph)["L1"]["rate_comparisons"]
    assert rates["high_only_national"] == 1 and rates["partner_top_five"] == 0
    graph.execute("update editions set known_at='2026-01-01' where source='hcpcs'")
    assert "unavailable_source" in run(graph)["L1"]["coverage_exceptions"]
