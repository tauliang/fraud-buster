"""The browser discovers only authorized releases and verified session claims."""
def test_workspace_snapshot_discovery_and_identity(api_env):
    e=api_env;c=e['client']
    response=c.get('/v1/session')
    assert response.status_code==200
    assert response.json()['principal']['sub']=='fictional-analyst'
    assert response.json()['principal']['roles']==['analyst']
    response=c.get('/v1/snapshots')
    assert response.status_code==200
    items=response.json()['items']
    assert {x['snapshot_id'] for x in items}=={e['publication']['snapshot_id'],e['clean']['snapshot_id']}
    assert all(x['scope']['program']=='Medicaid' for x in items)
    assert 'root' not in str(items) and 'uri' not in str(items)
    denied={'Authorization':'Bearer '+e['token'](data_scopes=[])}
    assert c.get('/v1/snapshots',headers=denied).json()['items']==[]
    assert c.get('/v1/snapshots?limit=101').status_code==400
    assert c.get('/v1/session',headers={'Authorization':'Bearer invalid'}).status_code==401


def test_source_preview_is_bounded_pinned_and_scoped(api_env):
    e=api_env;c=e['client'];snapshot=e['publication']['snapshot_id']
    identity=c.get('/v1/signals',params={'snapshot':snapshot}).json()['items'][0]['signal_id']
    path=f'/v1/signals/{identity}/preview'
    response=c.get(path,params={'limit':2})
    assert response.status_code==200
    data=response.json()
    assert data['snapshot_id']==snapshot and len(data['original'])==2
    assert len(data['normalized'])==2 and data['truncated']
    assert 'source_row_id' in data['original'][0]
    assert 'physical_ordinal' in data['normalized'][0]
    assert 'root' not in data and 'uri' not in data
    assert c.get(path,params={'limit':1001}).status_code==400
    assert c.get(path,headers={'Authorization':'Bearer '+e['token'](data_scopes=[])}).status_code==403
