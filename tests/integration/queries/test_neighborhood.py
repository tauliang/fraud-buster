"""Real SQL/catalog/API R04/O02 bounded role-aware neighborhoods."""
from datetime import datetime,timezone
from copy import deepcopy
from pathlib import Path
import runpy
import pytest
from fiscal_sentry.curation.common import npi
from fiscal_sentry.features.relationships import build_edges
from fiscal_sentry.features.relationship_publication import publish_relationships
from fiscal_sentry.queries.neighborhood import neighborhood_context,select_neighborhood
from fiscal_sentry.api.catalog import CatalogReads
from fiscal_sentry.api.auth import Principal
from fiscal_sentry.catalog.revisions import register_revision
from fiscal_sentry.contracts.errors import Forbidden,IntegrityFailure
from fiscal_sentry.features.monthly import artifact_path


def graph_fixture(connection,root,count=105):
    helper=runpy.run_path('tests/integration/features/test_relationships.py')['relationship_input']
    providers=[]
    for i in range(count):
        stem=str(110000000+i)
        providers.append(next(stem+str(d) for d in range(10) if npi(stem+str(d))[1]=='structurally_valid'))
    base={'prescribing_npi':'1999999984','ndc':'00123456789','service_month':'2020-02','beneficiaries':11,'source_amount':1.0}
    rows=[base|{'billing_npi':provider,'released_lines':12+i} for i,provider in enumerate(providers)]
    rows.append(base|{'billing_npi':None,'released_lines':24})
    data,context=helper(root,rows)
    source=data['source'];raw=source['artifact'];adapter=source['adapter']
    register_revision(connection,{'dataset_id':adapter['dataset_id'],'artifact_hash':raw['sha256'],'artifact_uri':raw['uri'],
      'observed_bytes':raw['bytes'],'expected_bytes':raw['bytes'],'format':'parquet','release_label':'synthetic-v1',
      'schema_hash':'a'*64,'schema_version':'1','mapping_version':'1','manifest_uri':raw['uri'],'integrity_state':'verified',
      'source_dates':source['source_dates'],'observed_at':datetime.now(timezone.utc),
      'scope':{'program':'Medicaid','role':'billing','cohort':'fictional'}})
    manifest=build_edges(data,context);record=publish_relationships(connection,manifest,context)
    actor=Principal(sub='fictional-analyst',roles=['analyst'],data_scopes=[{'dataset':'ndc','program':'Medicaid','provider_role':role,'cohort':'fictional'} for role in ('billing','prescribing')])
    subject={'npi':'1999999984','role':'prescribing','raw_ndc':'00123456789','start_month':'2020-02','end_month':'2020-02'}
    return {'manifest':manifest,'record':record,'actor':actor,'subject':subject,'context':context,'data':data,'providers':providers}


def test_graph_limits_and_role_labels(db,tmp_path):
    fixture=graph_fixture(db,tmp_path)
    with neighborhood_context(CatalogReads(db),fixture['actor']):
        graph=select_neighborhood(fixture['manifest']['snapshot_id'],fixture['subject'],{'nodes':100,'edges':500})
    assert len(graph['nodes'])<=100 and len(graph['edges'])<=500
    assert graph['truncated'] is True and graph['hidden_nodes']==6 and graph['hidden_edges']==6
    assert {node['role'] for node in graph['nodes']}=={'prescribing','billing'}
    assert all(edge['meaning']=='observed role co-occurrence' for edge in graph['edges'])
    assert graph['coverage'][0]['unknown_counterparty_lines']==24
    assert graph['edges'][0]['known_denominator_lines']==sum(12+i for i in range(105))
    assert 'beneficiaries' not in graph['edges'][0]


def test_repeated_execution(db,tmp_path):
    f=graph_fixture(db,tmp_path,4)
    assert publish_relationships(db,f['manifest'],f['context'])==f['record']
    assert db.execute('SELECT count(*) FROM relationship_snapshot').fetchone()[0]==1
    with neighborhood_context(CatalogReads(db),f['actor']):
        first=select_neighborhood(f['manifest']['snapshot_id'],f['subject'],{'nodes':3,'edges':1})
        assert first==select_neighborhood(f['manifest']['snapshot_id'],f['subject'],{'nodes':3,'edges':1})
        expand=f['subject']|{'role':'billing','npi':first['nodes'][1]['npi']}
        next_graph=select_neighborhood(f['manifest']['snapshot_id'],expand,{'nodes':3,'edges':1})
        assert next_graph['snapshot_id']==first['snapshot_id'] and len(next_graph['nodes'])<=3
        disconnected=select_neighborhood(f['manifest']['snapshot_id'],f['subject']|{'npi':'1234567893'},{'nodes':100,'edges':500})
        assert disconnected['disconnected'] and len(disconnected['nodes'])==1 and disconnected['edges']==[]


def test_changed_input_version(db,tmp_path):
    first=graph_fixture(db,tmp_path/'first',3);newer=graph_fixture(db,tmp_path/'newer',4)
    assert first['manifest']['snapshot_id']!=newer['manifest']['snapshot_id']
    with neighborhood_context(CatalogReads(db),first['actor']):
        old=select_neighborhood(first['manifest']['snapshot_id'],first['subject'],{'nodes':100,'edges':500})
        new=select_neighborhood(newer['manifest']['snapshot_id'],newer['subject'],{'nodes':100,'edges':500})
        assert len(old['edges'])==3 and len(new['edges'])==4
    bad=deepcopy(first['manifest']);bad['edge_lines']+=1
    with pytest.raises(IntegrityFailure):publish_relationships(db,bad,first['context'])


def test_partial_failure_is_visible(db,tmp_path):
    f=graph_fixture(db,tmp_path,3)
    path=artifact_path(f['manifest']['outputs'][0]);path.chmod(0o644);path.write_bytes(b'corrupt edges')
    with neighborhood_context(CatalogReads(db),f['actor']):
        with pytest.raises(IntegrityFailure):select_neighborhood(f['manifest']['snapshot_id'],f['subject'],{'nodes':100,'edges':500})


def test_authorization_and_invalid_bounds(db,tmp_path):
    f=graph_fixture(db,tmp_path,3)
    denied=Principal(sub='fictional',roles=['analyst'],data_scopes=[f['actor'].data_scopes[0]])
    with neighborhood_context(CatalogReads(db),denied):
        with pytest.raises(Forbidden):select_neighborhood(f['manifest']['snapshot_id'],f['subject'],{'nodes':100,'edges':500})
    with neighborhood_context(CatalogReads(db),f['actor']):
        for limits in ({'nodes':101,'edges':500},{'nodes':0,'edges':500},{'nodes':2,'edges':501},{'nodes':True,'edges':1}):
            with pytest.raises(ValueError):select_neighborhood(f['manifest']['snapshot_id'],f['subject'],limits)
        with pytest.raises(ValueError):select_neighborhood(f['manifest']['snapshot_id'],f['subject']|{'role':'servicing'},{'nodes':100,'edges':500})
    with pytest.raises(RuntimeError):select_neighborhood(f['manifest']['snapshot_id'],f['subject'],{'nodes':100,'edges':500})

from api_fixture import api_env,api_publication,api_clean,signing_key


def test_http_authorization_scopes_and_inaccessible_evidence(api_env,tmp_path):
    env=api_env;f=graph_fixture(env['db'],tmp_path,5);client=env['client'];snapshot=f['manifest']['snapshot_id']
    assert client.get('/v1/relationship-snapshots').json()['qualification_status']=='unavailable'
    url=f'/v1/relationship-snapshots/{snapshot}/neighborhood'
    assert client.get(url,params=f['subject']).status_code==403
    client.headers['Authorization']='Bearer '+env['token'](data_scopes=[scope.model_dump() for scope in f['actor'].data_scopes])
    listing=client.get('/v1/relationship-snapshots');assert listing.status_code==200,listing.text
    assert listing.json()['items'][0]['snapshot_id']==snapshot
    graph=client.get(url,params=f['subject']|{'nodes':3,'edges':1});assert graph.status_code==200,graph.text
    body=graph.json();assert body['hidden_edges']==4 and body['truncated']
    assert 'file:' not in graph.text and 'artifact_root' not in graph.text
    assert client.get(url,params=f['subject']|{'nodes':101}).status_code==400
    assert client.get(url,params=f['subject']|{'npi':'invalid'}).status_code==400
    path=artifact_path(f['data']['source']['artifact']);path.chmod(0o644);path.write_bytes(b'lost source')
    failure=client.get(url,params=f['subject']);assert failure.status_code==409
    assert 'nodes' not in failure.json() and failure.json()['code']=='integrity_failure'


def test_query_capacity_failure_is_not_a_partial_graph(db,tmp_path):
    from fiscal_sentry.jobs.query_worker import Capacity
    f=graph_fixture(db,tmp_path,3)
    with neighborhood_context(CatalogReads(db,{'query_row_limit':1}),f['actor']):
        with pytest.raises(Capacity):select_neighborhood(f['manifest']['snapshot_id'],f['subject'],{'nodes':100,'edges':500})


def test_connected_subject_with_all_edges_hidden_is_not_disconnected(db,tmp_path):
    f=graph_fixture(db,tmp_path,3)
    with neighborhood_context(CatalogReads(db),f['actor']):
        graph=select_neighborhood(f['manifest']['snapshot_id'],f['subject'],{'nodes':1,'edges':500})
    assert graph['edges']==[] and len(graph['nodes'])==1
    assert graph['hidden_nodes']==3 and graph['hidden_edges']==3 and graph['truncated']
    assert graph['disconnected'] is False
    assert graph['coverage'][0]['known_denominator_lines']==39
