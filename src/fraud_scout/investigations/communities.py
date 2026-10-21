"""Complete declared one-hop observed neighborhoods with bounded graph analysis."""
from pathlib import Path
from tempfile import TemporaryDirectory
from math import sqrt
import networkx as nx
from importlib.metadata import version
from fraud_scout.contracts.identity import canonical_id
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.investigations.io import config,require_inputs,parquet_sql,engine,literal,load_json,store_json
from fraud_scout.investigations.graph_stability import partition,sensitivities
from fraud_scout.detection.growth import month_index


def discover_communities(features,scores,references,protocol,settings):
    cfg=config(protocol);require_inputs(protocol,features,scores,references)
    if version('networkx')!='3.6':raise ValueError('Graph runtime does not match lock')
    graphs=[];memberships=[];stability=[];history={}
    with TemporaryDirectory(dir=settings['build_root']) as folder:
        with engine(settings,Path(folder)) as db:
            db.execute(f'CREATE VIEW all_edges AS SELECT * FROM {parquet_sql(features["payload"]["edge_partitions"])}')
            selections=sorted((load_json(a) for a in scores['payload']['selection']),key=lambda s:(s['family'],s['service_month']))
            for selection in selections:
                family=selection['family'];month=selection['service_month'];scope=dict(family=family,service_month=month)
                seeds=sorted({r['billing_npi'] for r in selection['seeds']})
                ids=','.join(literal(n) for n in seeds) or "''"
                db.execute(f'CREATE OR REPLACE VIEW scoped AS SELECT * FROM all_edges WHERE family={literal(family)} AND service_month={literal(month)}')
                db.execute(f'''CREATE OR REPLACE TEMP TABLE nodes AS SELECT source_npi AS npi FROM scoped WHERE source_npi IN ({ids}) OR target_npi IN ({ids})
                    UNION SELECT target_npi FROM scoped WHERE source_npi IN ({ids}) OR target_npi IN ({ids})''')
                db.execute('CREATE OR REPLACE VIEW induced AS SELECT * FROM scoped WHERE source_npi IN (SELECT npi FROM nodes) AND target_npi IN (SELECT npi FROM nodes)')
                size=db.execute('SELECT (SELECT count(*) FROM nodes),(SELECT count(*) FROM induced)').fetchone()
                if size[0]>cfg['max_graph_nodes'] or size[1]>cfg['max_graph_edges']:
                    return make_manifest('communities',protocol,None,dict(scope='requested_complete_one_hop_neighborhood',metrics=dict(requested_nodes=size[0],requested_edges=size[1])),state='blocked',reasons=['blocked_graph_budget'])
                rows=db.execute('SELECT * FROM induced ORDER BY source_npi,target_npi,hcpcs,service_month').to_arrow_table().to_pylist()
                nodes=[r[0] for r in db.execute('SELECT npi FROM nodes ORDER BY npi').fetchall()]
                boundary={n:dict(external_neighbors=0,global_neighbors=0) for n in nodes}
                for n,total,external in db.execute('''WITH incident AS(SELECT source_npi AS n,target_npi AS other FROM scoped UNION SELECT target_npi,source_npi FROM scoped)
                    SELECT n,count(DISTINCT other),count(DISTINCT other) FILTER(WHERE other NOT IN (SELECT npi FROM nodes)) FROM incident WHERE n IN (SELECT npi FROM nodes) GROUP BY n''').fetchall():
                    boundary[n]=dict(external_neighbors=external,global_neighbors=total)
                external=db.execute('SELECT count(*) FROM scoped WHERE (source_npi IN (SELECT npi FROM nodes)) != (target_npi IN (SELECT npi FROM nodes))').fetchone()[0]
                graph=nx.Graph();graph.add_nodes_from(nodes)
                weights={}
                for row in rows:
                    a,b=row['source_npi'],row['target_npi']
                    if a==b:continue
                    key=tuple(sorted((a,b)));weight=row['released_lines']/sqrt(max(1,row['source_global_strength'])*max(1,row['target_global_strength']))
                    weights[key]=weights.get(key,0.)+weight
                for (a,b),weight in sorted(weights.items()):graph.add_edge(a,b,weight=weight)
                descriptor=dict(scope=scope,seeds=seeds,nodes=nodes,directed_edges=rows,boundary=boundary,external_edges=external,
                    analytical_self_loops=nx.number_of_selfloops(graph),analytical_edges=[dict(source=a,target=b,weight=d['weight']) for a,b,d in graph.edges(data=True)],
                    source_feature_manifest=features['manifest_id'],interpretation='observed_relationship_context_only',complete_one_hop=True)
                graph_id=canonical_id('observed_graph',descriptor);descriptor['graph_id']=graph_id;graphs.append(store_json(descriptor,settings))
                groups=partition(graph,cfg['seed']);previous=history.get(family,[])
                if previous and month_index(month)!=previous[-1][0]+1:previous=[]
                member_rows=[];stable_rows=[]
                for group in groups:
                    member_list=sorted(group);group_id=canonical_id('relationship_community',dict(graph_id=graph_id,members=member_list,config_hash=protocol['config_hash']))
                    member_rows.append(dict(community_id=group_id,members=member_list,graph_id=graph_id,scope=scope))
                    stable_rows.append(dict(community_id=group_id,members=member_list,**sensitivities(graph,group,[h[1] for h in previous])))
                memberships.append(store_json(dict(graph_id=graph_id,scope=scope,communities=member_rows),settings))
                stability.append(store_json(dict(graph_id=graph_id,scope=scope,communities=stable_rows),settings))
                history[family]=(previous+[(month_index(month),groups)])[-2:]
    payload=dict(graphs=graphs,memberships=memberships,stability=stability)
    return make_manifest('communities',protocol,payload,inputs=[features['manifest_id'],scores['manifest_id'],references['manifest_id']],artifacts=graphs+memberships+stability)
