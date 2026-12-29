import {render,screen,act} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {ProviderDossiers} from './ProviderDossiers';
import {envelope} from '../../test/fixtures';
const id='a'.repeat(64),bundle='b'.repeat(64),caseId='aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa';
const subject={npi:'1234567893',role:'billing',program:'Medicaid',code:'A0001'},window={start_month:'2018-01',end_month:'2018-09'};
function fixture(){
 const dossier={dossier_id:id,bundle_id:bundle,origin:'standalone_provider',review_status:'unreviewed',subject,window,hypothesis:'Persistent growth requires investigation',calculation:{baseline_months:['2018-01','2018-02','2018-03','2018-04','2018-05','2018-06'],baseline_counts:[20,22,24,26,28,30],scoring_months:['2018-07','2018-08','2018-09'],scoring_counts:[101,120,150],baseline_median:{display:'25.00'},outcome:'completed_with_signals'},model_context:{status:'unsupported',reason:'No qualified model supplied'},peer_context:{status:'unavailable',reason:'No qualified peer context supplied'},limitations:['National aggregate does not establish payer state'],coverage:{source:'complete_declared_provider_code_window'},source:{sha256:id},rows:201};
 const c={case_id:caseId,version:1,state:'open',disposition:null,assignee:'analyst',title:'Provider',signals:[],provider_refs_version:1,provider_refs:[{dossier_id:id,bundle_id:bundle,subject,window,scope:{dataset:'hcpcs',program:'Medicaid',provider_role:'billing',cohort:'fictional',revision_ids:[]},required_scopes:[],bundle:{}}],notes:[],readiness:null,approval_basis_hash:null,last_event_sequence:1};
 const state={targetsFail:false,targetsMore:false,empty:false,listFail:false,detailFail:false,writeFail:false,more:false,dossier,truncated:true,calls:[] as {url:string,init:RequestInit}[]};
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url.startsWith('/v1/cases?'))return state.targetsFail?Response.json({code:'dependency_unavailable'},{status:503}):Response.json(envelope({items:[{...c,priority:'normal'}],total:1,next_cursor:state.targetsMore?'next-target':null}));
  if(url.startsWith('/v1/related-cases?'))return Response.json(envelope({items:[{...c,priority:'normal'}],total:1,next_cursor:null}));
  if(url.startsWith('/v1/provider-dossiers?'))return state.listFail?Response.json({code:'dependency_unavailable'},{status:503}):Response.json(envelope({items:state.empty?[]:[{dossier_id:id,bundle_id:bundle,subject,window,review_status:'unreviewed'}],next_after:state.more?id:null}));
  if(url.startsWith('/v1/provider-dossiers/'))return state.detailFail?Response.json({code:'dependency_unavailable'},{status:503}):Response.json(envelope({dossier,source_cells:[{source_row_id:id,physical_ordinal:987654,row_group:34,row_in_group:9,billing_npi:subject.npi,servicing_npi:null,hcpcs:'A0001',service_month:'2018-09',released_lines:150}],source_cells_total:201,source_preview_truncated:state.truncated}));
  if(url==='/v1/cases/'+caseId)return Response.json(envelope(c));
  if(url==='/v1/provider-cases'||url.endsWith('/events')){state.calls.push({url,init});if(state.writeFail)throw new TypeError('lost ack');return Response.json(envelope(c));}
  return Response.json({}, {status:404});
 }));return state;
}
it('opens an unreviewed standalone source dossier with exact months and no invented model, then retries creation',async()=>{
 const s=fixture(),opened=vi.fn();render(<ProviderDossiers canCreate onCaseOpened={opened}/>);
 await userEvent.selectOptions(await screen.findByLabelText('Provider dossier'),id);
 await screen.findByText('Persistent growth requires investigation');expect(screen.getByText(/Model: unsupported/)).toBeVisible();expect(screen.getByText('34 / 9 / 987654')).not.toBeVisible();await userEvent.click(screen.getByText('Publisher source coordinates'));expect(screen.getByText('34 / 9 / 987654')).toBeVisible();expect(screen.getByText(/preview truncated/)).toBeVisible();expect(screen.getByText('25.00')).toBeVisible();expect(screen.getByText('2018-07')).toBeVisible();
 s.writeFail=true;await userEvent.click(screen.getByRole('button',{name:'Create provider case'}));await screen.findByRole('alert');s.writeFail=false;await userEvent.click(screen.getByRole('button',{name:'Retry dossier action'}));expect(opened).toHaveBeenCalledWith(caseId);expect(s.calls[0].init.headers).toEqual(s.calls[1].init.headers);
});
it('attaches using the fetched case version and opens its case link',async()=>{
 const s=fixture(),opened=vi.fn();render(<ProviderDossiers pinnedDossier={id} canCreate onCaseOpened={opened}/>);
 await userEvent.type(await screen.findByLabelText('Existing case ID'),caseId);await userEvent.click(screen.getByRole('button',{name:'Attach dossier to case'}));
 await screen.findByRole('button',{name:'Open attached case'});expect(JSON.parse(s.calls[0].init.body as string)).toMatchObject({type:'attach_provider',expected_version:1,parameters:{dossier_id:id}});await userEvent.click(screen.getByRole('button',{name:'Open attached case'}));expect(opened).toHaveBeenCalledWith(caseId);
});
it('retries failed and empty listings and paginates authorized results',async()=>{
 const s=fixture();s.listFail=true;render(<ProviderDossiers/>);await screen.findByRole('button',{name:'Retry dossiers'});s.listFail=false;s.empty=true;await userEvent.click(screen.getByRole('button',{name:'Retry dossiers'}));await screen.findByText('No authorized provider dossiers are registered.');s.empty=false;s.more=true;await userEvent.click(screen.getByRole('button',{name:'Retry dossiers'}));await userEvent.click(await screen.findByRole('button',{name:'Next dossier page'}));await userEvent.click(await screen.findByRole('button',{name:'First dossier page'}));
});
it('retries detail reads and keeps read-only pinned dossiers without intake controls',async()=>{
 const s=fixture();s.detailFail=true;render(<ProviderDossiers pinnedDossier={id}/>);await screen.findByRole('button',{name:'Retry provider dossier'});s.detailFail=false;s.truncated=false;s.dossier.calculation.baseline_median=null as any;s.dossier.calculation.baseline_counts[0]=null as any;
 await userEvent.click(screen.getByRole('button',{name:'Retry provider dossier'}));await screen.findByText('Unknown');expect(screen.queryByRole('button',{name:'Create provider case'})).toBeNull();
});
it('discards late creation responses after the workspace unmounts',async()=>{
 fixture();const original=globalThis.fetch,opened=vi.fn();let release!:(value:Response)=>void;
 vi.stubGlobal('fetch',vi.fn((url:string,init:RequestInit)=>url==='/v1/provider-cases'?new Promise<Response>(resolve=>{release=resolve;}):original(url,init)));
 const view=render(<ProviderDossiers pinnedDossier={id} canCreate onCaseOpened={opened}/>);await userEvent.click(await screen.findByRole('button',{name:'Create provider case'}));const response=await original('/v1/provider-cases',{method:'POST'});view.unmount();await act(async()=>release(response));expect(opened).not.toHaveBeenCalled();
});
it('preserves an attachment draft after 412 and explicitly reapplies using a fresh command and latest version',async()=>{
 const s=fixture(),original=globalThis.fetch;let version=1,stale=true;
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url==='/v1/cases/'+caseId){const response=await original(url,init);return Response.json({...await response.json(),version});}
  if(url.endsWith('/events')&&stale){s.calls.push({url,init});return Response.json({code:'stale_version'},{status:412});}
  return original(url,init);
 }));
 render(<ProviderDossiers pinnedDossier={id} canCreate/>);await userEvent.type(await screen.findByLabelText('Existing case ID'),caseId);await userEvent.click(screen.getByRole('button',{name:'Attach dossier to case'}));
 await screen.findByRole('button',{name:'Load latest attachment case'});expect(screen.queryByRole('button',{name:'Retry dossier action'})).toBeNull();version=4;stale=false;
 await userEvent.click(screen.getByRole('button',{name:'Load latest attachment case'}));await userEvent.click(await screen.findByRole('button',{name:'Reapply dossier attachment'}));await screen.findByRole('button',{name:'Open attached case'});
 const [before,after]=s.calls.map(call=>JSON.parse(String(call.init.body)));expect(after.parameters).toEqual(before.parameters);expect(after.expected_version).toBe(4);expect(after.command_id).not.toBe(before.command_id);
});
it('creates explicitly unassigned work and chooses authorized attachment cases without copying UUIDs',async()=>{
 const s=fixture();s.targetsFail=true;render(<ProviderDossiers pinnedDossier={id} canCreate/>);await screen.findByRole('button',{name:'Retry attachment cases'});s.targetsFail=false;s.targetsMore=true;
 await userEvent.click(screen.getByRole('button',{name:'Retry attachment cases'}));await userEvent.click(await screen.findByRole('button',{name:'More attachment cases'}));s.targetsMore=false;await userEvent.click(await screen.findByRole('button',{name:'First attachment cases'}));
 await userEvent.selectOptions(screen.getByLabelText('Attach to authorized case'),caseId);expect(screen.getByLabelText('Existing case ID')).toHaveValue(caseId);expect(screen.getByRole('link',{name:'Provider'})).toHaveAttribute('href','#cases/'+caseId);
 await userEvent.click(screen.getByLabelText('Create unassigned case'));await userEvent.click(screen.getByRole('button',{name:'Create provider case'}));await screen.findByRole('button',{name:'Open attached case'});expect(JSON.parse(String(s.calls[0].init.body)).unassigned).toBe(true);
});
it('keeps a stale attachment draft when loading the latest case fails, then retries the original reapply after a lost acknowledgment',async()=>{
 const s=fixture(),original=globalThis.fetch;let stale=true,readFail=false,lost=false,reads=0;
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url==='/v1/cases/'+caseId){reads++;if(readFail)return Response.json({code:'forbidden'},{status:403});const response=await original(url,init);return Response.json({...await response.json(),version:reads>1?5:1,notes:[{note:'Latest case observation',corrects_sequence:null,actor:'analyst',sequence:2}]});}
  if(url.endsWith('/events')&&stale){s.calls.push({url,init});return Response.json({code:'stale_version'},{status:412});}
  if(url.endsWith('/events')&&lost){s.calls.push({url,init});throw new TypeError('lost acknowledgment');}
  return original(url,init);
 }));
 render(<ProviderDossiers pinnedDossier={id} canCreate/>);await userEvent.selectOptions(await screen.findByLabelText('Attach to authorized case'),caseId);await userEvent.click(screen.getByRole('button',{name:'Attach dossier to case'}));await screen.findByRole('button',{name:'Load latest attachment case'});
 readFail=true;await userEvent.click(screen.getByRole('button',{name:'Load latest attachment case'}));await screen.findByText('You do not have access to this scope or action');expect(screen.queryByRole('button',{name:'Reapply dossier attachment'})).toBeNull();readFail=false;stale=false;
 await userEvent.click(screen.getByRole('button',{name:'Load latest attachment case'}));await screen.findByText('Latest case observation');readFail=true;await userEvent.click(screen.getByRole('button',{name:'Load latest attachment case'}));await screen.findByText('You do not have access to this scope or action');expect(screen.queryByRole('button',{name:'Reapply dossier attachment'})).toBeNull();expect(screen.queryByText('Latest case observation')).toBeNull();readFail=false;await userEvent.click(screen.getByRole('button',{name:'Load latest attachment case'}));await screen.findByText('Latest case observation');lost=true;await userEvent.click(screen.getByRole('button',{name:'Reapply dossier attachment'}));await screen.findByRole('button',{name:'Retry dossier action'});lost=false;await userEvent.click(screen.getByRole('button',{name:'Retry dossier action'}));await screen.findByRole('button',{name:'Open attached case'});expect(s.calls[2].init.body).toBe(s.calls[1].init.body);
});

it('keeps the nine-month calculation and limitations visible while technical evidence is folded',async()=>{
 fixture();render(<ProviderDossiers pinnedDossier={id}/>);await screen.findByText('Persistent growth requires investigation');
 expect(screen.getByRole('table',{name:'Original released-line calculation'})).toBeVisible();
 expect(screen.getByText('National aggregate does not establish payer state')).toBeVisible();
 expect(screen.getByText('Original source SHA-256: '+id)).not.toBeVisible();
 await userEvent.click(screen.getByText('Technical coverage and provenance'));expect(screen.getByText('Original source SHA-256: '+id)).toBeVisible();
});
it('presents a neutral observation without implying a trigger or a model selection',async()=>{
 const s=fixture();
 s.dossier.calculation.outcome='unclassified';
 s.dossier.hypothesis='Inspect nine released counts';
 render(<ProviderDossiers pinnedDossier={id}/>);
 await screen.findByText('Inspect nine released counts');
 expect(screen.queryByText(/Rule evaluation|anomaly is a lead/i)).toBeNull();
 expect(screen.getByText('Selection details are withheld during independent review.')).toBeVisible();
});
