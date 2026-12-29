"""Two labeled examples and conservative network evidence checks. All data fictional."""

import duckdb
import pytest

from fraud_buster.investigations import network_context as nc

A, B, C = "1234567893", "1000000004", "1999999984"


def edge(a, b, lines=20):
    return dict(
        source_npi=a,
        target_npi=b,
        released_lines=lines,
        hcpcs="A0001",
        service_month="2022-01",
        edge_type="observed_role_cooccurrence",
        original_cells=1,
    )


@pytest.fixture
def legitimate_shared_service_hub():
    # A single shared laboratory serves a hundred independent billing practices.
    return [edge(f"clinic {i}", "shared lab", 200 - i) for i in range(100)]


@pytest.fixture
def stable_connected_group():
    return [edge(A, B, 30), edge(A, C), edge(B, C, 12)]


def test_legitimate_shared_service_hub(legitimate_shared_service_hub):
    edges = legitimate_shared_service_hub
    members = {e["source_npi"] for e in edges} | {"shared lab"}
    test = nc.volume_test(
        members, edges + [edge("outside", "clinic 1", 50000), edge("clinic 2", "clinic 2", 50000)]
    )
    assert test == dict(
        hub="shared lab", share=1.0, ties=1, largest_before=101, largest_after=1, remaining_pairs=0
    )


def test_stable_connected_group_and_permuted_partition_labels(stable_connected_group):
    members = {A, B, C}
    unchanged = nc.membership_change(members, [{"other"}, members])
    assert unchanged == nc.membership_change(members, [members, {"other"}])
    assert unchanged["jaccard"] == 1 and unchanged["retained"] == sorted(members)
    test = nc.volume_test(members, stable_connected_group)
    assert test["hub"] == A and test["remaining_pairs"] == 1 and test["largest_after"] == 2
    assert test["share"] == pytest.approx(50 / 62)
    changed = nc.membership_change(members, [{A, B, "former"}])
    assert changed == dict(entered=[C], left=["former"], retained=sorted([A, B]), jaccard=0.5)


def test_isolated_nodes_self_billing_and_unmatched_months():
    assert nc.volume_test({A}, []) is None
    assert nc.volume_test({A, B, C}, [edge(A, A)]) is None
    assert nc.volume_test({A, B}, [edge(A, B)]) is None
    for previous in ([], [{"different"}], [{A}, {B}]):
        assert nc.membership_change({A, B, C}, previous) is None


def test_affiliation_dates_conflicts_and_indirect_evidence(monkeypatch):
    fact = dict(
        npi_a=A,
        npi_b=B,
        relationship="common_control",
        status="documented",
        known_at="2022-01-01",
        start="2021-01-01",
        end=None,
        match_basis="exact_npi",
        fact_id="direct",
        roles=["billing"],
        program="Medicaid",
        publisher="Fictional",
        document={"sha256": "b" * 64},
        quote="restricted",
    )
    facts = [
        fact | changes
        for changes in (
            {},
            {"end": "2022-01-01"},
            {"start": "2022-02-01"},
            {"start": "2022-01-15"},
            {"status": "disputed"},
            {"fact_id": "unresolved"},
            {"match_basis": "shared_address"},
            {"npi_b": C},
            {"npi_a": None},
            {"known_at": "2024-01-01"},
            {"roles": ["prescribing"]},
            {"program": "Other"},
        )
    ]
    artifact = dict(
        bytes=200,
        version=2,
        scope="retrospective_study_window_grouping",
        curator_key_fingerprint="x",
        groups=[dict(evidence_ids=["direct"])],
        evidence=facts,
    )
    refs = dict(stage="references", payload=dict(identity_facts=[artifact]), artifacts=[artifact])
    cfg = dict(as_of="2022-12-31", references=[dict(kind="organization")])
    bundle = dict(lineage=dict(bytes=100, protocol=dict(payload=dict(config=cfg)), inputs=[refs]))
    monkeypatch.setattr(nc, "load_json", lambda a: a)
    pair = frozenset((B, A))
    records = nc._affiliations(nc._references(bundle), "2022-01", {pair})
    assert set(records) == {pair} and "restricted" not in str(records)
    assert [r["status"] for r in records[pair]] == [
        "verified_for_month",
        "expired",
        "not_yet_effective",
        "partial_month",
        "disputed_or_unresolved",
        "disputed_or_unresolved",
    ]
    artifact["curator_key_fingerprint"] = None
    assert nc._references(bundle) is None
    refs["artifacts"] = []
    assert nc._references(bundle) is None
    assert nc._references({"lineage": {"bytes": 9 * 1024**2}}) is None
    assert nc._references({}) is None


def test_shared_code_and_surge_alone_cannot_create_edges(monkeypatch):
    calls = []

    def adjacent(conn, item, month):
        calls.append(month)
        return []

    monkeypatch.setattr(nc, "_adjacent", adjacent)
    graph = dict(nodes=[A, B, C], complete_one_hop=True, directed_edges=[], analytical_edges=[])
    assessment = dict(scope=dict(service_month="2022-01"), members=[A, B, C])
    item = dict(
        bundle=dict(
            scope=dict(program="Medicaid"),
            assessment=assessment,
            graph=graph,
            sources=[dict(sha256="a" * 64)],
        )
    )
    with duckdb.connect() as db:
        db.execute(
            """CREATE TABLE cells AS SELECT * FROM (VALUES
          (?,NULL,'2022-01','A0001',500,'a'),(?,NULL,'2022-01','A0001',500,'b'),
          (?,?,'2021-12','A0001',12,'c')) t(billing_npi,servicing_npi,service_month,hcpcs,released_lines,source_row_id)""",
            [A, B, A, B],
        )

        def check():
            return nc.network_context(None, item, db, "cells")

        gap = check()
        assert gap["blocked"] == "no_usable_servicing_lines" and gap["total_lines"] == 1000
        assert gap["connections"] == [] and gap["usable_lines"] == 0
        graph["complete_one_hop"] = False
        assert check()["blocked"] == "incomplete_one_hop_graph"
        graph["complete_one_hop"] = True
        db.execute("UPDATE cells SET servicing_npi=billing_npi WHERE service_month='2022-01'")
        graph["directed_edges"] = [edge(A, A, 500), edge(B, B, 500)]
        self_only = check()
        assert calls == ["2021-12"] and self_only["change"] is None and self_only["hub_test"] is None
        assert all(c["weight"] is None and c["affiliations"] == [] for c in self_only["connections"])
        graph["directed_edges"].append(edge(A, B, 500))
        conflict = check()
        assert conflict["blocked"] == "unreconciled_connection"
        assert conflict["connections"][-1]["reconciled"] is False
        assert conflict["hub_test"] is None and calls == ["2021-12"]
