from copy import deepcopy
import pytest
from provider_fixture import provider_input
from fraud_buster.evidence.provider import build_provider_dossier, verify_provider_dossier


def test_versioned_exhibit_replays_source_and_preserves_legacy(provider_input):
    old = build_provider_dossier(**provider_input)
    enriched = build_provider_dossier(**provider_input, include_exhibits=True)
    assert enriched['calculation'] == old['calculation']
    assert enriched['contract_version'] == 2
    assert enriched['peer_context']['complete'] == 0
    assert enriched['peer_context']['incomplete'] == 0  # unrelated row fails source qualification
    assert enriched['peer_context']['above_four'] == 0
    assert enriched['episode']['windows'][0]['end_month'] == '2018-09'
    assert enriched['episode']['windows'][0]['first_row']['physical_ordinal'] == 1
    assert verify_provider_dossier(old) and verify_provider_dossier(enriched)
    changed = deepcopy(enriched)
    changed['peer_context']['complete'] = 100
    assert not verify_provider_dossier(changed)
    assert not verify_provider_dossier(enriched | {'contract_version': 1})


def test_missing_and_repeated_servicing_ids_use_different_denominators():
    from fraud_buster.playbook.exhibits import concentration
    def cell(n, identifier=None):
        return dict(released_lines=n, servicing_npi=identifier)
    result = concentration([cell(900), cell(50,'1234567893'), cell(30,'1999999984'), cell(20,'1999999984')])
    assert result == dict(largest_cell_share=0.9, known_concentration=0.5, coverage=0.1)
    assert concentration([cell(50,'0000000000')])['known_concentration'] is None
    assert concentration([cell(0)])['coverage'] is None


def test_calendar_runs_split_on_every_identity_boundary_and_gap():
    from fraud_buster.playbook.exhibits import episodes
    def flag(end, **changes):
        return dict(billing_npi='a',hcpcs='X',source_revision_id='r',rule_hash='p',
                    end_month=end) | changes
    rows = [flag('2022-01'),flag('2021-12'),flag('2022-03'),flag('2022-02',hcpcs='Y'),
            flag('2022-02',billing_npi='b'),flag('2022-02',source_revision_id='s'),
            flag('2022-02',rule_hash='q'),flag('2023-12'),flag('2024-01')]
    groups = episodes(rows)
    assert len(groups) == 8
    assert [x['end_month'] for group in groups if len(group)==2 for x in group] == ['2021-12','2022-01']
    assert sum(map(len,groups)) == 9
    with pytest.raises(ValueError):
        episodes(rows + [rows[0]])


def test_peer_exhibit_counts_any_month_and_uses_strict_ratio_without_floor(tmp_path):
    from fraud_buster.playbook.exhibits import peers
    import pyarrow as pa
    import pyarrow.parquet as pq
    rows = []
    for code, biller, counts in [('X','1234567893',[12]*6+[60]*3),('X','1999999984',[12]*6+[48]*3),
                                 ('X','1003000126',[12]),('X','0000000000',[12]),
                                 ('Y','1003000126',[12]*6+[55]*3)]:
        for i,v in enumerate(counts):
            rows.append(dict(BILLING_PROVIDER_NPI_NUM=biller,SERVICING_PROVIDER_NPI_NUM=biller,
                             HCPCS_CODE=code,CLAIM_FROM_MONTH=f'2020-{i+1:02d}',TOTAL_CLAIM_LINES=v,TOTAL_PATIENTS=12))
    path=tmp_path/'peers.parquet'
    pq.write_table(pa.Table.from_pylist(rows),path)
    result=peers(path,dict(npi='1999999984',code='X'),dict(start_month='2020-01',end_month='2020-09'),'r')
    assert (result['complete'],result['above_four'],result['incomplete'])==(1,1,1)
    result=peers(path,dict(npi='1234567893',code='X'),dict(start_month='2020-01',end_month='2020-09'),'r')
    assert result['above_four']==0


def test_frozen_pair_of_models_reports_unchanged_and_unscorable():
    from fraud_buster.playbook.ranks import compare_ranks
    train = [dict(observation_id=str(i),log_lines=i,known_provider_concentration=.5,
                  counterparty_concentration=.5,service_month='2019-01') for i in range(256)]
    held = [train[0] | dict(observation_id='new', service_month='2020-01')]
    assert compare_ranks(train,held,seed=42)['changed'] == 0
    assert compare_ranks([],held,seed=42)['missing_scores'] == 1
    with pytest.raises(ValueError):
        compare_ranks(train,train[:1],seed=42)


def test_shadow_cohort_combines_observed_links_without_inventing_ids():
    import duckdb
    from fraud_buster.playbook.ranks import paired_cohort
    with duckdb.connect() as db:
        db.execute("""create table feature_source as select * from (values
            ('X','code:X','a','2019-02','evaluable','train', 10.,'a'),
            ('X','code:X','b','2020-02','evaluable','test', 10.,'b'),
            ('X','code:X','c','2020-03','evaluable','test', 10.,'c'))
            t(hcpcs,family,billing_npi,service_month,eligibility,kind,log_lines,observation_id)""")
        db.execute("""create table observed_links as select * from (values
            ('X','b','2020-02','s', 9), ('X','b','2020-02','r', 1))
            t(hcpcs,source_npi,service_month,target_npi,released_lines)""")
        train, test=paired_cohort(db,'X',dict(seed=7,training_end='2019-12',max_training_rows=10),'2020-12')
        assert len(train)==1 and train[0]['known_provider_concentration'] is None
        assert [r['known_provider_concentration'] for r in test]==[.9,None]
