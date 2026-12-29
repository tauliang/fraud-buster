from investigation_fixture import cluster_setup


def test_cluster_denies_unauthorized_member_or_hidden_count(api_env,investigation_chain):
    e=api_env;snapshot,actor=cluster_setup(e['db'],investigation_chain);client=e['client']
    client.headers['Authorization']='Bearer '+e['token'](data_scopes=actor['data_scopes'])
    assert client.get('/v1/investigation-clusters?limit=0').status_code==400
    assert client.get('/v1/investigation-clusters/bad').status_code==400
    result=client.get('/v1/investigation-clusters')
    assert result.status_code==200
    assert result.json()['items'][0]['snapshot_id']==snapshot
    detail=client.get('/v1/investigation-clusters/'+snapshot)
    assert detail.status_code==200 and detail.json()['graph']['complete_one_hop']
    payload=detail.json()
    context=payload['network_context']
    assert context['program']=='Medicaid' and context['total_lines']==context['usable_lines']
    assert context['source_sha256']==payload['evidence']['sources'][0]['sha256']
    assert context['blocked'] is None and not context['affiliations_available']
    assert len(context['connections'])==len(payload['graph']['directed_edges'])>0
    for proof in context['connections']:
        edge=payload['graph']['directed_edges'][proof['edge_index']]
        assert proof['reconciled'] and proof['source_lines']==edge['released_lines']
        assert proof['source_row_id'] in {r['source_row_id'] for r in payload['source_cells']}
        assert not proof['affiliations'] and proof['weight']>0
    assert 'file://' not in detail.text and 'artifact_root' not in detail.text
    client.headers['Authorization']='Bearer '+e['token'](data_scopes=actor['data_scopes'][:1])
    denied=client.get('/v1/investigation-clusters/'+snapshot)
    assert denied.status_code==403
    assert all(field not in denied.text for field in ('network_context','source_count','usable_lines','connections'))
    assert '1234567893' not in denied.text and 'members' not in denied.text
    assert client.get('/v1/investigation-clusters').json()['items']==[]


def test_cluster_response_envelopes_match_existing_web_client(api_env,investigation_chain):
    e=api_env;snapshot,actor=cluster_setup(e['db'],investigation_chain);client=e['client'];client.headers['Authorization']='Bearer '+e['token'](data_scopes=actor['data_scopes'])
    for path in ('/v1/investigation-clusters','/v1/investigation-clusters/'+snapshot):
        body=client.get(path).json();assert body['contract_version']==1 and body['request_id']
    response=client.post('/v1/cluster-cases',headers={'Idempotency-Key':'api-create'},json=dict(cluster_snapshot_id=snapshot,title='API cluster case'))
    assert response.status_code==201 and response.json()['request_id']
    assert response.json()['signals']==[]


def test_interactive_reads_do_not_reverify_full_population(api_env,investigation_chain,monkeypatch):
    from fraud_buster.cases.cluster_cases import pin_cluster
    from fraud_buster.api.auth import principal
    import fraud_buster.investigations.evidence as evidence
    e=api_env;snapshot,actor=cluster_setup(e['db'],investigation_chain)
    monkeypatch.setattr(evidence,'verify_cluster_bundle',lambda *args:(_ for _ in ()).throw(AssertionError('Population reconstruction must not run during interactive reads')))
    assert pin_cluster(e['db'],snapshot,principal(actor))['snapshot_id']==snapshot
