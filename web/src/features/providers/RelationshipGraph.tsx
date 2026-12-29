import {useEffect,useRef,useState} from 'react';
import type {Core} from 'cytoscape';
import {z} from 'zod';
import {request,scopeSchema} from '../../api/client';
import {useResource} from '../../api/useResource';
const hash=z.string().regex(/^[0-9a-f]{64}$/),count=z.number().int().min(0).max(Number.MAX_SAFE_INTEGER);
const role=z.enum(['billing','prescribing']);
const fraction=z.object({numerator:count,denominator:count.min(1)}).nullable();
const node=z.object({node_id:hash,npi:z.string(),role,label:z.string()});
const graphSchema=z.object({snapshot_id:hash,scope:scopeSchema,status:z.literal('exploratory'),nodes:z.array(node).max(100),edges:z.array(z.object({edge_id:hash,source:hash,target:hash,prescribing_npi:z.string(),billing_npi:z.string(),raw_ndc:z.string(),product_id:z.string(),month:z.string(),released_lines:count,known_denominator_lines:count,concentration:fraction,meaning:z.literal('observed role co-occurrence')})).max(500),coverage:z.array(z.object({known_denominator_lines:count,unknown_counterparty_lines:count,qualified_product_lines:count,month:z.string(),unknown_fraction:fraction})),hidden_nodes:count,hidden_edges:count,truncated:z.boolean(),disconnected:z.boolean(),source_observed:z.string(),reference_observed:z.string(),limitations:z.array(z.string()),edge_meaning:z.literal('observed role co-occurrence')});
const snapshotsSchema=z.object({items:z.array(z.object({snapshot_id:hash,scope:scopeSchema,status:z.literal('exploratory'),source_observed:z.string(),reference_observed:z.string()})),qualification_status:z.enum(['available','unavailable'])});
type Graph=z.infer<typeof graphSchema>;
type Query={snapshot:string,npi:string,role:string,raw_ndc:string,start_month:string,end_month:string,nodes:string,edges:string};
function Canvas({graph}:{graph:Graph}){
 const container=useRef<HTMLDivElement>(null);
 const [status,setStatus]=useState<'loading'|'ready'|'failed'>('loading');
 useEffect(()=>{
  let active=true;
  let cy:Core|undefined;
  setStatus('loading');
  void import('cytoscape').then(({default:cytoscape})=>{
   if(!active||!container.current)return;
   cy=cytoscape({
    container:container.current,
    elements:[
     ...graph.nodes.map(n=>({data:{id:n.node_id,label:n.label}})),
     ...graph.edges.map(e=>({data:{id:e.edge_id,source:e.source,target:e.target,label:e.raw_ndc+' · '+e.month+' · '+e.released_lines}})),
    ],
    layout:{name:'grid'},
    style:[
     {selector:'node',style:{label:'data(label)','background-color':'#346b8a',width:100,height:35,'font-size':9}},
     {selector:'edge',style:{label:'data(label)','font-size':8,width:2,'curve-style':'bezier','line-color':'#7c8790'}},
    ],
   });
   setStatus('ready');
  }).catch(()=>{if(active)setStatus('failed');});
  return ()=>{active=false;cy?.destroy();};
 },[graph]);
 return <>
  {status==='loading'&&<p role="status">Loading graph. The relationship table is available below.</p>}
  {status==='failed'&&<p role="alert">Graph rendering unavailable. Use the relationship table below.</p>}
  <div ref={container} hidden={status==='failed'} role="img" aria-label="Bounded observed role co-occurrence graph" style={{height:360,width:'100%'}}/>
 </>;
}
export function RelationshipGraph(){
 const releases=useResource('relationship-snapshots',signal=>request('/v1/relationship-snapshots',snapshotsSchema,{signal}));
 const [snapshot,setSnapshot]=useState('');const [npi,setNpi]=useState('');const [providerRole,setRole]=useState('prescribing');const [raw,setRaw]=useState('');const [start,setStart]=useState('');const [end,setEnd]=useState('');const [nodes,setNodes]=useState('100');const [edges,setEdges]=useState('500');const [submitted,setSubmitted]=useState<Query>();
 useEffect(()=>{if(!snapshot&&releases.data?.items.length)setSnapshot(releases.data.items[0].snapshot_id);},[snapshot,releases.data]);
 const graph=useResource(JSON.stringify(submitted??null),signal=>submitted?request(`/v1/relationship-snapshots/${encodeURIComponent(submitted.snapshot)}/neighborhood?`+new URLSearchParams({npi:submitted.npi,role:submitted.role,raw_ndc:submitted.raw_ndc,start_month:submitted.start_month,end_month:submitted.end_month,nodes:submitted.nodes,edges:submitted.edges}),graphSchema,{signal},submitted.snapshot):Promise.resolve(null));
 return <section aria-label="Product relationship exploration"><h2>Product relationship exploration</h2><p>Known-subset exploration. Edges mean observed role co-occurrence and do not establish ownership, referrals, kickbacks or shared patients.</p>
 {releases.loading&&<p role="status">Loading authorized relationship snapshots…</p>}{releases.error&&<div role="alert">{releases.error.message}<button onClick={releases.retry}>Retry relationship snapshots</button></div>}
 {releases.data&&!releases.data.items.length&&<p>Dated product qualification unavailable for this identity. No complete relationship result is available.</p>}
 {snapshot&&<form onSubmit={event=>{event.preventDefault();setSubmitted({snapshot,npi,role:providerRole,raw_ndc:raw,start_month:start,end_month:end,nodes,edges});}}>
 <label>Relationship snapshot<select value={snapshot} onChange={event=>{setSnapshot(event.target.value);setSubmitted(undefined);}}>{releases.data?.items.map(item=><option key={item.snapshot_id} value={item.snapshot_id}>{item.scope.program} · {item.scope.cohort} · {item.snapshot_id}</option>)}</select></label>
 <label>Relationship NPI<input value={npi} onChange={event=>setNpi(event.target.value)} required/></label><label>Relationship role<select value={providerRole} onChange={event=>setRole(event.target.value)}><option value="prescribing">Prescribing</option><option value="billing">Billing</option></select></label>
 <label>Raw NDC<input value={raw} onChange={event=>setRaw(event.target.value)} required/></label><label>From month<input type="month" value={start} onChange={event=>setStart(event.target.value)} required/></label><label>Through month<input type="month" value={end} onChange={event=>setEnd(event.target.value)} required/></label>
 <label>Node limit<input type="number" min="1" max="100" value={nodes} onChange={event=>setNodes(event.target.value)} required/></label><label>Edge limit<input type="number" min="1" max="500" value={edges} onChange={event=>setEdges(event.target.value)} required/></label><button>Load bounded relationships</button></form>}
 {submitted&&graph.loading&&<p role="status">Loading bounded relationships…</p>}{graph.error&&<div role="alert">{graph.error.message}<button onClick={graph.retry}>Retry relationships</button></div>}
 {graph.data&&<><p>Snapshot: {graph.data.snapshot_id} · {graph.data.scope.program} · {graph.data.scope.cohort} · exploratory</p><p>Source observed: {graph.data.source_observed} · Product reference observed: {graph.data.reference_observed}</p>
 <p>{graph.data.nodes.length} visible nodes · {graph.data.edges.length} visible edges · {graph.data.hidden_nodes} hidden nodes · {graph.data.hidden_edges} hidden edges{graph.data.truncated?' · truncated':''}</p>
 {graph.data.disconnected&&<p>No known observed edges in this scope; missing relationships remain unknown.</p>}
 {graph.data.coverage.map((item,index)=><p key={index}>{item.month} · Known denominator: {item.known_denominator_lines.toLocaleString('en-US')} lines · Unknown counterparty: {item.unknown_counterparty_lines.toLocaleString('en-US')} lines · Unknown fraction: {item.unknown_fraction?item.unknown_fraction.numerator+'/'+item.unknown_fraction.denominator:'Unavailable'}</p>)}
 <Canvas graph={graph.data}/><table><caption>Observed role co-occurrence</caption><thead><tr><th>Prescribing provider</th><th>Billing provider</th><th>Product / raw NDC</th><th>Month</th><th>Released lines</th><th>Known denominator</th><th>Concentration: known subset</th><th>Meaning</th></tr></thead><tbody>{graph.data.edges.map(edge=><tr key={edge.edge_id}><td>{edge.prescribing_npi}</td><td>{edge.billing_npi}</td><td>{edge.product_id} / {edge.raw_ndc}</td><td>{edge.month}</td><td>{edge.released_lines.toLocaleString('en-US')}</td><td>{edge.known_denominator_lines.toLocaleString('en-US')}</td><td>{edge.concentration?edge.concentration.numerator+'/'+edge.concentration.denominator:'Unavailable'}</td><td>{edge.meaning}</td></tr>)}</tbody></table>
 <p>Choose a visible role node to make another bounded request on this snapshot.</p>{graph.data.nodes.map(item=><button key={item.node_id} onClick={()=>{setNpi(item.npi);setRole(item.role);setSubmitted({...submitted!,npi:item.npi,role:item.role});}}>Explore {item.role} {item.npi}</button>)}
 <ul>{graph.data.limitations.map(text=><li key={text}>{text}</li>)}</ul></>}
 </section>;
}
