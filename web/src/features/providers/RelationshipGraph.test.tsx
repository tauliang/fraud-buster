import {render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {beforeEach,it,expect,vi} from 'vitest';
import {RelationshipGraph} from './RelationshipGraph';
import {SNAPSHOT,envelope,scope} from '../../test/fixtures';
const renderer=vi.fn(()=>({destroy:vi.fn()}));
beforeEach(()=>{
 renderer.mockClear();
 vi.doMock('cytoscape',()=>({default:renderer}));
});
const graphScope={...scope,dataset:'ndc'};
const nodes=[{node_id:'b'.repeat(64),npi:'1999999984',role:'prescribing',label:'prescribing · 1999999984'},{node_id:'c'.repeat(64),npi:'1234567893',role:'billing',label:'billing · 1234567893'}];
const graph={snapshot_id:SNAPSHOT,scope:graphScope,status:'exploratory',nodes,edges:[{edge_id:'d'.repeat(64),source:nodes[0].node_id,target:nodes[1].node_id,prescribing_npi:nodes[0].npi,billing_npi:nodes[1].npi,raw_ndc:'00123456789',product_id:'fixture',month:'2020-02',released_lines:12,known_denominator_lines:12,concentration:{numerator:12,denominator:12},meaning:'observed role co-occurrence'}],coverage:[{known_denominator_lines:12,unknown_counterparty_lines:24,qualified_product_lines:36,month:'2020-02',unknown_fraction:{numerator:24,denominator:36}}],hidden_nodes:4,hidden_edges:4,truncated:true,disconnected:false,source_observed:'2026-07-24',reference_observed:'2026-03-02',limitations:['Edges do not establish ownership or referrals.'],edge_meaning:'observed role co-occurrence'};
function mock(changes:Record<string,unknown>={}){const state:any={graph,listEmpty:false,fail:false,urls:[],...changes};vi.stubGlobal('fetch',vi.fn(async(input:string)=>{state.urls.push(input);if(input==='/v1/relationship-snapshots')return Response.json(envelope({items:state.listEmpty?[]:[{snapshot_id:SNAPSHOT,scope:graphScope,status:'exploratory',source_observed:'2026-07-24',reference_observed:'2026-03-02'}],qualification_status:state.listEmpty?'unavailable':'available'}));return state.fail?Response.json({code:'integrity_failure'},{status:409}):Response.json(envelope(state.graph));}));return state;}
async function query(){await screen.findByLabelText('Relationship snapshot');await userEvent.type(screen.getByLabelText('Relationship NPI'),'1999999984');await userEvent.type(screen.getByLabelText('Raw NDC'),'00123456789');await userEvent.type(screen.getByLabelText('From month'),'2020-02');await userEvent.type(screen.getByLabelText('Through month'),'2020-02');await userEvent.click(screen.getByRole('button',{name:'Load bounded relationships'}));}
it('displays qualified roles, full denominator, hidden coverage and accessible table',async()=>{
 const destroy=vi.fn();
 renderer.mockReturnValueOnce({destroy});
 mock();
 const view=render(<RelationshipGraph/>);
 await query();
 expect(await screen.findByRole('table',{name:'Observed role co-occurrence'})).toBeVisible();
 expect(screen.getByText('12/12')).toBeVisible();
 expect(screen.getByText(/Unknown fraction: 24\/36/)).toBeVisible();
 expect(screen.getByText(/4 hidden nodes · 4 hidden edges/)).toBeVisible();
 await waitFor(()=>expect(renderer).toHaveBeenCalledOnce());
 view.unmount();
 expect(destroy).toHaveBeenCalledOnce();
});
it('defers the graph module until results arrive and skips rendering after navigation',async()=>{
 let finish!:()=>void;
 const loading=new Promise<void>(resolve=>{finish=resolve;});
 const load=vi.fn(async()=>{await loading;return {default:renderer};});
 vi.doMock('cytoscape',load);
 mock();
 const view=render(<RelationshipGraph/>);
 await screen.findByLabelText('Relationship snapshot');
 expect(load).not.toHaveBeenCalled();
 await query();
 expect(await screen.findByRole('table',{name:'Observed role co-occurrence'})).toBeVisible();
 await waitFor(()=>expect(load).toHaveBeenCalledOnce());
 view.unmount();
 finish();
 await vi.dynamicImportSettled();
 expect(renderer).not.toHaveBeenCalled();
});
it('keeps evidence available when the graph module cannot load',async()=>{
 vi.doMock('cytoscape',()=>{throw new Error('module unavailable');});
 mock();
 render(<RelationshipGraph/>);
 await query();
 expect(await screen.findByRole('alert')).toHaveTextContent('Graph rendering unavailable');
 expect(screen.getByRole('table',{name:'Observed role co-occurrence'})).toBeVisible();
 expect(screen.getByText('12/12')).toBeVisible();
 expect(screen.queryByRole('img')).toBeNull();
});
it('retries visible failures and expands explicitly within limits',async()=>{const state=mock({fail:true});render(<RelationshipGraph/>);await query();expect(await screen.findByRole('alert')).toHaveTextContent('Evidence unavailable');state.fail=false;await userEvent.click(screen.getByRole('button',{name:'Retry relationships'}));await screen.findByRole('table',{name:'Observed role co-occurrence'});await userEvent.click(screen.getByRole('button',{name:'Explore billing 1234567893'}));await waitFor(()=>expect(state.urls.at(-1)).toContain('role=billing'));expect(state.urls.at(-1)).toContain('nodes=100');expect(state.urls.at(-1)).toContain('edges=500');});
it('preserves unavailable product qualification',async()=>{mock({listEmpty:true});render(<RelationshipGraph/>);expect(await screen.findByText(/Dated product qualification unavailable/)).toBeVisible();expect(screen.queryByText('No relationships found')).toBeNull();});
it('shows disconnected scopes and null fractions without zero substitution',async()=>{mock({graph:{...graph,nodes:[nodes[0]],edges:[],coverage:[{...graph.coverage[0],known_denominator_lines:0,unknown_fraction:null}],hidden_nodes:0,hidden_edges:0,truncated:false,disconnected:true}});render(<RelationshipGraph/>);await query();expect(await screen.findByText(/No known observed edges/)).toBeVisible();expect(screen.getByText(/Unknown fraction: Unavailable/)).toBeVisible();});
it('keeps the table when canvas rendering fails',async()=>{renderer.mockImplementationOnce(()=>{throw new Error('canvas');});mock();render(<RelationshipGraph/>);await query();expect(await screen.findByText(/Graph rendering unavailable/)).toBeVisible();expect(screen.getByRole('table',{name:'Observed role co-occurrence'})).toBeVisible();});

it('keeps fully truncated connected subjects distinct from disconnected scopes',async()=>{mock({graph:{...graph,nodes:[nodes[0]],edges:[],hidden_nodes:4,hidden_edges:4,truncated:true,disconnected:false}});render(<RelationshipGraph/>);await query();expect(await screen.findByText(/4 hidden nodes · 4 hidden edges/)).toBeVisible();expect(screen.queryByText(/No known observed edges/)).toBeNull();expect(screen.getByText(/Unknown fraction: 24\/36/)).toBeVisible();});
