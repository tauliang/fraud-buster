import {render,screen,act} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {ClusterWorkspace} from './ClusterWorkspace';
import {envelope} from '../../test/fixtures';
const id='a'.repeat(64),bundle='b'.repeat(64),caseId='aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa';
export function clusterFixture(){
 return {snapshot_id:id,cluster_id:id,assessment:{status:'provisional',members:['1234567893','1999999984'],affected_members:[] as string[],contextual_members:['1234567893'],reasons:['independent_review_missing'],scope:{family:'A',service_month:'2022-03'},stability:{persistent_months:3,parameter_stability:1}},graph:{nodes:['1234567893','1999999984'],complete_one_hop:true,external_edges:2,directed_edges:[{source_npi:'1234567893',target_npi:'1999999984',source_role:'billing',target_role:'servicing',hcpcs:'A0001',service_month:'2022-03',released_lines:120,edge_type:'observed_role_cooccurrence'}]},similarity:[],source_cells:[{source_row_id:id,billing_npi:'1234567893',servicing_npi:'1999999984',hcpcs:'A0001',service_month:'2022-03',released_lines:120,row_group:2,row_in_group:4}],source_cells_total:300,source_preview_truncated:true,evidence:{bundle_id:bundle,sources:[{sha256:id}]}};
}
function fixture(){
 const state={empty:false,listFail:false,detailFail:false,createFail:false,more:false,value:clusterFixture(),calls:[] as RequestInit[]};
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url.startsWith('/v1/investigation-clusters?'))return state.listFail?Response.json({code:'dependency_unavailable'},{status:503}):Response.json(envelope({items:state.empty?[]:[{snapshot_id:id,cluster_id:id,status:'provisional',scope:{family:'A',service_month:'2022-03'}}],next_after:state.more?id:null}));
  if(url.startsWith('/v1/investigation-clusters/'))return state.detailFail?Response.json({code:'dependency_unavailable'},{status:503}):Response.json(envelope(state.value));
  if(url==='/v1/cluster-cases'){state.calls.push(init);if(state.createFail)throw new TypeError('lost ack');return Response.json(envelope({case_id:caseId,version:1,state:'open',disposition:null,assignee:'analyst',title:'Cluster',signals:[],cluster_refs_version:1,cluster_refs:[{snapshot_id:id,cluster_id:id,bundle_id:bundle,bundle:{assessment:{members:['1234567893'],member_fact_ids:{}}}}],notes:[],readiness:null,approval_basis_hash:null,last_event_sequence:1}));}
  return Response.json({}, {status:404});
 }));return state;
}
it('shows actual edges, provisional reasons, source coordinates and creates a pinned ML-only case',async()=>{
 const s=fixture(),created=vi.fn();render(<ClusterWorkspace canCreate onCaseCreated={created}/>);
 await userEvent.selectOptions(await screen.findByLabelText('Family and service month'),id);
 await screen.findByText(/Status: provisional/);expect(screen.getByRole('img',{name:'Observed billing and servicing connections'})).toBeVisible();expect(screen.getByText('independent review missing')).toBeVisible();expect(screen.getByText('2 / 4')).toBeVisible();expect(screen.getByText(/preview truncated/)).toBeVisible();
 s.createFail=true;await userEvent.click(screen.getByRole('button',{name:'Create cluster case'}));await screen.findByRole('alert');s.createFail=false;await userEvent.click(screen.getByRole('button',{name:'Create cluster case'}));expect(created).toHaveBeenCalledWith(caseId);expect(s.calls[0].headers).toEqual(s.calls[1].headers);
});
it('handles empty and failed lists with explicit retry',async()=>{
 const s=fixture();s.listFail=true;render(<ClusterWorkspace/>);await screen.findByRole('button',{name:'Retry clusters'});s.listFail=false;s.empty=true;await userEvent.click(screen.getByRole('button',{name:'Retry clusters'}));await screen.findByText('No authorized cluster dossiers are published.');
});
it('preserves pinned scope, retries detail, and separates density from observed relationships',async()=>{
 const s=fixture();s.detailFail=true;render(<ClusterWorkspace pinnedSnapshot={id}/>);await screen.findByRole('button',{name:'Retry dossier'});s.detailFail=false;s.value.similarity=[{memberships:[{observation_id:'row',similarity_group_id:null,noise:true,membership_strength:0}]}] as any;s.value.source_cells[0].servicing_npi=null as any;s.value.assessment.affected_members=['1234567893'];s.value.assessment.contextual_members=[];s.value.graph.complete_one_hop=false;s.value.source_preview_truncated=false;
 await userEvent.click(screen.getByRole('button',{name:'Retry dossier'}));await screen.findByText('1 observations · 1 noise observations');expect(screen.getByText(/Incomplete neighborhood/)).toBeVisible();expect(screen.queryByRole('button',{name:'Create cluster case'})).toBeNull();
});
it('paginates authorized cluster releases',async()=>{
 const s=fixture();s.more=true;render(<ClusterWorkspace/>);await userEvent.click(await screen.findByRole('button',{name:'Next cluster page'}));await userEvent.click(await screen.findByRole('button',{name:'First cluster page'}));expect(screen.getByLabelText('Family and service month')).toBeVisible();
});

it('discards a late creation response after leaving the authenticated workspace',async()=>{
 fixture();const original=globalThis.fetch,created=vi.fn();let release!:(value:Response)=>void;
 vi.stubGlobal('fetch',vi.fn((url:string,init:RequestInit)=>url==='/v1/cluster-cases'?new Promise<Response>(resolve=>{release=resolve;}):original(url,init)));
 const view=render(<ClusterWorkspace pinnedSnapshot={id} canCreate onCaseCreated={created}/>);await userEvent.click(await screen.findByRole('button',{name:'Create cluster case'}));
 const response=await original('/v1/cluster-cases',{method:'POST'});view.unmount();await act(async()=>release(response));expect(created).not.toHaveBeenCalled();
});
