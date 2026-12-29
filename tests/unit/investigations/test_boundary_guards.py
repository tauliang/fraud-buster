"""Adversarial protocol and evidence boundaries; no fabricated fraud labels."""
from copy import deepcopy
import pytest
from tests.unit.investigations.test_protocol import inputs


def test_protocol_rejects_unsafe_sources_and_invalid_temporal_policies(tmp_path):
    from fraud_buster.investigations.protocol import freeze_protocol
    cfg,settings=inputs(tmp_path)
    for name in ('../raw.parquet','/raw.parquet','C:raw.parquet',''):
        with pytest.raises(ValueError):freeze_protocol(cfg|dict(sources=[cfg['sources'][0]|dict(filename=name)]),settings)
    for patch in (dict(sources=cfg['sources']*2),dict(training_end='2022-12'),dict(as_of='20261020')):
        with pytest.raises(ValueError):freeze_protocol(cfg|patch,settings)


def test_isolated_and_changing_graphs_do_not_qualify_as_stable():
    import networkx as nx
    from fraud_buster.investigations.graph_stability import partition,sensitivities
    graph=nx.Graph();graph.add_nodes_from(['a','b'])
    assert partition(graph)==[{'a'},{'b'}]
    result=sensitivities(graph,[],[[{'a'}]])
    assert not result['stable'] and result['removed_hub'] is None
    assert result['persistent_months']==1


def test_case_benchmark_requires_primary_document_identity_and_valid_conduct(tmp_path):
    from fraud_buster.investigations.benchmarks import qualify_cases
    from fraud_buster.investigations.io import store
    document=tmp_path/'judgment.txt';document.write_text('Convicted provider NPI 1234567893')
    root=tmp_path/'artifacts';root.mkdir();artifact=store(document,root)
    row=dict(id='documented',npi='1234567893',identity_basis='exact_npi',disposition='convicted',document=artifact,
        conduct_start='2018-01-01',conduct_end='2018-12-31',program='Medicaid',roles=['billing'],hcpcs_codes=['A0001'])
    records=qualify_cases([row,row|dict(npi='1999999984'),row|dict(conduct_end='2017-12-31')],'2026-10-20',77)
    assert records[0]['eligible'] and records[0]['split']=='test'
    assert 'npi_not_in_document' in records[1]['reasons']
    assert 'conduct_interval_unverified' in records[2]['reasons']
