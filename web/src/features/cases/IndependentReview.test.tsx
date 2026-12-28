import {render,screen,waitFor,cleanup} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi,beforeEach,afterEach} from 'vitest';
import {IndependentReview,independentSchema} from './IndependentReview';
import {request,APIError} from '../../api/client';
vi.mock('../../api/client',async original=>({...await original<typeof import('../../api/client')>(),request:vi.fn()}));
const cid='11111111-1111-4111-8111-111111111111',rid='22222222-2222-4222-8222-222222222222',rec='33333333-3333-4333-8333-333333333333';
const value:any={case_id:cid,version:4,state:'in_review',assignee:'r1',signals:[],provider_refs:[{bundle_id:'b'.repeat(64),subject:{npi:'1234567893',code:'T1021'}}],supplements:[{supplement_id:'c'.repeat(64),title:'Synthetic record'}]};
const person:any={sub:'r1',roles:['reviewer'],data_scopes:[]};
const pending={round_id:rid,question:'Case-wide conclusion',status:'awaiting_submissions',qualified:false,stale:false,block_reasons:['awaiting_independent_submissions']};
let view:any;const post=vi.fn(async(..._args:unknown[])=>ack);const reload=vi.fn().mockResolvedValue(undefined);
const ack={contract_version:1,case_id:cid,round_id:rid,record_id:rec,case_version:5,status:'awaiting_submissions'};
beforeEach(()=>{view={contract_version:1,policy:'case_scope_after_both_v1',case_id:cid,case_version:4,human_identity_eligible:true,rounds:[{...pending,viewer_action:'submit'}]};post.mockReset().mockResolvedValue(ack);vi.mocked(request).mockReset().mockImplementation(async(path,_schema,init)=>init?.method==='POST'?post(path,JSON.parse(init.body as string)):view);reload.mockClear();});
afterEach(()=>{cleanup();vi.clearAllMocks();});
function mount(props:any={}){return render(<IndependentReview value={value} person={person} onReload={reload} {...props}/>);}
async function draft(){await screen.findByText(/Pending comparison/);await userEvent.type(screen.getByLabelText('Private independent rationale'),'PRIVATE-DRAFT-CANARY');await userEvent.selectOptions(screen.getByLabelText('Independent outcome'),'explained');await userEvent.click(screen.getByLabelText('Independent evidence: 1234567893 T1021'));}
it('conceals pending saved opinions and starts a separately parsed fresh round',async()=>{
 mount();expect(await screen.findByText(/including your own saved first pass/)).toBeVisible();expect(screen.queryByText('PRIVATE-SAVED-CANARY')).toBeNull();
 await userEvent.type(screen.getByLabelText('First reviewer account'),'r1');await userEvent.type(screen.getByLabelText('Second reviewer account'),'r2');await userEvent.click(screen.getByRole('button',{name:'Start fresh independent round'}));
 await waitFor(()=>expect(reload).toHaveBeenCalled());expect(post).toHaveBeenCalledWith(expect.stringContaining('/independent-reviews'),expect.objectContaining({reviewers:['r1','r2'],expected_version:4}));
});
it('uses private submission endpoint and clears drafts only after receipt then reloads canonical case',async()=>{
 mount();await draft();await userEvent.click(screen.getByRole('button',{name:'Submit concealed first pass'}));
 await waitFor(()=>expect(post).toHaveBeenCalledWith(expect.stringContaining('/submissions'),expect.objectContaining({rationale:'PRIVATE-DRAFT-CANARY',outcome:'explained',evidence_refs:['b'.repeat(64)]})));
 expect(reload).toHaveBeenCalled();expect(screen.getByLabelText('Private independent rationale')).toHaveValue('');expect(screen.getByLabelText('Independent evidence: 1234567893 T1021')).not.toBeChecked();
});
it('preserves draft on 412 and requires latest reload before explicit reapplication',async()=>{
 post.mockRejectedValueOnce(new APIError('stale_version',412));const {rerender}=mount();await draft();await userEvent.click(screen.getByRole('button',{name:'Submit concealed first pass'}));
 expect(await screen.findByText(/private draft remains in memory/)).toBeVisible();expect(screen.getByLabelText('Private independent rationale')).toHaveValue('PRIVATE-DRAFT-CANARY');expect(screen.queryByRole('button',{name:'Reapply private draft'})).toBeNull();
 view={...view,case_version:6};await userEvent.click(screen.getByRole('button',{name:'Load latest review basis'}));rerender(<IndependentReview value={{...value,version:6}} person={person} onReload={reload}/>);await userEvent.click(await screen.findByRole('button',{name:'Reapply private draft'}));
 await waitFor(()=>expect(post).toHaveBeenLastCalledWith(expect.any(String),expect.objectContaining({expected_version:6,rationale:'PRIVATE-DRAFT-CANARY'})));
});
it('retries exact protected request on transient failure and handles definitive denial',async()=>{
 post.mockRejectedValueOnce(new APIError('dependency_unavailable',503)).mockRejectedValueOnce(new APIError('forbidden',403));mount();await draft();await userEvent.click(screen.getByRole('button',{name:'Submit concealed first pass'}));await userEvent.click(await screen.findByRole('button',{name:'Retry protected command'}));await screen.findByRole('alert');expect(post.mock.calls[0]).toEqual(post.mock.calls[1]);await waitFor(()=>expect(screen.queryByRole('button',{name:'Retry protected command'})).toBeNull());
});
it('preserves both differing opinions and unresolved adjudications with a third-person form',async()=>{
 view.rounds=[{...pending,status:'resolution_recorded',viewer_action:'adjudicate',agreement:false,submissions:[{record_id:rec,slot:0,outcome:'explained',rationale:'First original opinion',evidence_refs:['b'.repeat(64)]},{record_id:rid,slot:1,outcome:'data_defect',rationale:'Second original opinion',evidence_refs:['c'.repeat(64)]}],resolutions:[{record_id:cid,status:'unresolved',outcome:'unresolved',rationale:'Still unresolved',evidence_refs:[]}]}];mount();
 expect(await screen.findByText('First original opinion')).toBeVisible();expect(screen.getByText('Second original opinion')).toBeVisible();expect(screen.getByText('Still unresolved')).toBeVisible();
 await userEvent.type(screen.getByLabelText('Private independent rationale'),'Third-person rationale');await userEvent.click(screen.getByLabelText('Independent evidence: Synthetic record'));await userEvent.click(screen.getByLabelText('Independent evidence: Synthetic record'));await userEvent.click(screen.getByLabelText('Independent evidence: 1234567893 T1021'));await userEvent.selectOptions(screen.getByLabelText('Adjudication status'),'resolved');expect(screen.getByRole('button',{name:'Record third-person adjudication'})).toBeDisabled();await userEvent.selectOptions(screen.getByLabelText('Independent outcome'),'data_defect');await userEvent.click(screen.getByRole('button',{name:'Record third-person adjudication'}));await waitFor(()=>expect(post).toHaveBeenCalledWith(expect.stringContaining('/resolutions'),expect.objectContaining({status:'resolved',outcome:'data_defect'})));
});
it('distinguishes blocked identity and stale history from reviewer availability',async()=>{
 view.human_identity_eligible=false;view.rounds=[{...pending,status:'invalidated',stale:true,agreement:true,submissions:[{record_id:rec,slot:0,outcome:'unresolved',rationale:'Historical insufficient evidence',evidence_refs:[]}]}];mount({person:undefined});expect(await screen.findByText(/Human identity blocked/)).toBeVisible();expect(screen.getByText(/does not establish reviewer availability/)).toBeVisible();expect(screen.getByText(/Historical opinions are stale/)).toBeVisible();expect(screen.getByText(/Agreement on declared outcome/)).toBeVisible();expect(screen.queryByLabelText('Private independent rationale')).toBeNull();
});
it('shows qualified agreement and retries unavailable view',async()=>{
 vi.mocked(request).mockRejectedValueOnce(new APIError('dependency_unavailable',503));view.rounds=[{...pending,qualified:true,agreement:true}];mount({value:{...value,state:'closed'}});await userEvent.click(await screen.findByRole('button',{name:'Retry protected review'}));expect(await screen.findByText(/Qualified independent review/)).toBeVisible();
});

it('refreshes after canonical material changes and suppresses old qualification while loading',async()=>{
 const canonical={...value,version:6,notes:[],independent_review:{contract_version:1,round_id:rid,status:'comparison_available'}};
 const qualified={...view,case_version:6,rounds:[{...pending,status:'comparison_available',qualified:true,agreement:true,submissions:[]}]};
 let complete!:(v:any)=>void;const next=new Promise<any>(resolve=>{complete=resolve;});
 vi.mocked(request).mockReset().mockResolvedValueOnce(qualified).mockReturnValueOnce(next);
 const {rerender}=mount({value:canonical});await screen.findByText(/Qualified independent review/);
 rerender(<IndependentReview value={{...canonical,version:7,notes:[{note:'Material correction'}],independent_review:{...canonical.independent_review,status:'invalidated'}}} person={person} onReload={reload}/>);
 expect(screen.queryByText(/Qualified independent review/)).toBeNull();expect(screen.queryByLabelText('Private independent rationale')).toBeNull();
 await waitFor(()=>expect(request).toHaveBeenCalledTimes(2));
 complete({...qualified,case_version:7,rounds:[{...qualified.rounds[0],status:'invalidated',qualified:false,stale:true,block_reasons:['material_basis_stale']}]});
 expect(await screen.findByText(/Historical opinions are stale/)).toBeVisible();expect(screen.getByText(/Not qualified/)).toBeVisible();
});
it('refreshes on explicit same-version parent reload and retains the private draft',async()=>{
 const {rerender}=mount({refreshKey:0});await draft();
 rerender(<IndependentReview value={value} person={person} onReload={reload} refreshKey={1}/>);
 await waitFor(()=>expect(request).toHaveBeenCalledTimes(2));
 expect(await screen.findByLabelText('Private independent rationale')).toHaveValue('PRIVATE-DRAFT-CANARY');
 expect(screen.getByLabelText('Independent outcome')).toHaveValue('explained');expect(screen.getByLabelText('Independent evidence: 1234567893 T1021')).toBeChecked();
});

it('requires active review time for a neutral packet and keeps the selection concealed',async()=>{
 const packet={...value,provider_refs:[{...value.provider_refs[0],bundle:{origin:'review_observation'}}]};
 mount({value:packet});await draft();
 const button=screen.getByRole('button',{name:'Submit concealed first pass'});
 expect(button).toBeDisabled();
 const seconds=screen.getByLabelText('Active review time in seconds');
 await userEvent.type(seconds,'0');expect(button).toBeDisabled();
 await userEvent.clear(seconds);await userEvent.type(seconds,'125');
 await userEvent.click(screen.getByLabelText('Independent evidence: Synthetic record'));
 await userEvent.click(screen.getByLabelText('Independent evidence: 1234567893 T1021'));
 expect(button).toBeDisabled();
 expect(screen.getByText(/Cite the selected review observation/)).toBeVisible();
 await userEvent.click(screen.getByLabelText('Independent evidence: 1234567893 T1021'));
 await userEvent.click(button);
 await waitFor(()=>expect(post).toHaveBeenCalledWith(expect.stringContaining('/submissions'),expect.objectContaining({review_seconds:125})));
 expect(screen.queryByText(/model-only|borderline|unflagged|selection rank|PRIVATE-DRAFT-CANARY/i)).toBeNull();
});


it('keeps the server action through parsing and defaults older responses to read-only',async()=>{
 expect(independentSchema.parse(view).rounds[0].viewer_action).toBe('submit');
 view.rounds=[pending];
 mount({value:{...value,assignee:'owner'}});
 expect(await screen.findByText(/No independent decision is available/)).toBeVisible();
 expect(screen.queryByLabelText('First reviewer account')).toBeNull();
 expect(screen.queryByLabelText('Independent outcome')).toBeNull();
 expect(screen.queryByRole('button',{name:'Submit concealed first pass'})).toBeNull();
});

it('hides the decision after the protected view confirms that the first pass is sealed',async()=>{
 mount();await draft();
 view={...view,rounds:[pending]};
 await userEvent.click(screen.getByRole('button',{name:'Submit concealed first pass'}));
 expect(await screen.findByText(/No independent decision is available/)).toBeVisible();
 expect(screen.queryByLabelText('Private independent rationale')).toBeNull();
 expect(screen.queryByText('PRIVATE-DRAFT-CANARY')).toBeNull();
});

it.each([
 ['participant',undefined,false,'unresolved'],
 ['agreement',undefined,true,undefined],
 ['resolved disagreement',undefined,false,'resolved'],
 ['stale adjudication hint','adjudicate',false,'resolved']
] as const)('shows comparison without a decision form for %s',async(_,viewer_action,agreement,status)=>{
 view.rounds=[{...pending,viewer_action,agreement,status:'comparison_available',submissions:[],
   resolutions:status?[{record_id:rec,status,rationale:'Recorded',outcome:'explained',evidence_refs:[]}]:[]}];
 mount({person:{...person,sub:'r2'}});
 expect(await screen.findByText(agreement?'Agreement on declared outcome':status==='resolved'?'Disagreement resolved by adjudication':'Disagreement remains until supported adjudication')).toBeVisible();
 expect(screen.queryByLabelText('Independent outcome')).toBeNull();
 expect(screen.queryByRole('button',{name:'Record third-person adjudication'})).toBeNull();
});

it('allows an assigned analyst to start a round without offering reviewer controls',async()=>{
 view.human_identity_eligible=false;
 mount({person:{...person,roles:['analyst']}});
 await screen.findByText(/Human identity blocked/);
 expect(screen.getByLabelText('First reviewer account')).toBeVisible();
 expect(screen.queryByLabelText('Independent outcome')).toBeNull();
});

it('does not reapply a conflicting first pass when the refreshed review no longer permits it',async()=>{
 post.mockRejectedValueOnce(new APIError('stale_version',412));mount();await draft();
 await userEvent.click(screen.getByRole('button',{name:'Submit concealed first pass'}));
 view={...view,rounds:[pending]};
 await userEvent.click(await screen.findByRole('button',{name:'Load latest review basis'}));
 await screen.findByText(/No independent decision is available/);
 expect(screen.queryByRole('button',{name:'Reapply private draft'})).toBeNull();
 await userEvent.click(screen.getByRole('button',{name:'Discard private draft'}));
 expect(screen.queryByRole('alert')).toBeNull();
 expect(post).toHaveBeenCalledTimes(1);
});

it('reports readiness only for a verified caller and current qualified results, including refresh and failure',async()=>{
 const onQualification=vi.fn();
 const current={...view,human_identity_eligible:true,rounds:[{...pending,qualified:true,agreement:true,submissions:[]}]};
 view=current;
 const {rerender}=mount({onQualification});
 await waitFor(()=>expect(onQualification).toHaveBeenLastCalledWith(true));
 expect(onQualification).toHaveBeenNthCalledWith(1,false);
 const refresh=(key:number)=>rerender(<IndependentReview value={value} person={person} onReload={reload} onQualification={onQualification} refreshKey={key}/>);
 view={...current,human_identity_eligible:false};refresh(3);
 await screen.findByText(/Human identity blocked/);
 expect(onQualification).toHaveBeenLastCalledWith(false);
 view={...current,rounds:[{...current.rounds[0],stale:true}]};refresh(1);
 await screen.findByText(/Historical opinions are stale/);
 expect(onQualification).toHaveBeenLastCalledWith(false);
 view={...current,case_version:5};refresh(2);
 await screen.findByText(/Reload the case/);
 expect(onQualification).toHaveBeenLastCalledWith(false);
 expect(screen.queryByText(/Qualified independent review/)).toBeNull();
 view=current;await userEvent.click(screen.getByRole('button',{name:'Refresh case and review'}));
 await waitFor(()=>expect(onQualification).toHaveBeenLastCalledWith(true));
 vi.mocked(request).mockRejectedValueOnce(new APIError('dependency_unavailable',503));
 refresh(4);await screen.findByRole('button',{name:'Retry protected review'});
 expect(onQualification).toHaveBeenLastCalledWith(false);
});


it('clears the prior account’s draft on identity change, even for another eligible reviewer',async()=>{
 const {rerender}=mount();await draft();
 rerender(<IndependentReview value={value} person={{...person,sub:'r2'}} onReload={reload}/>);
 expect(await screen.findByLabelText('Private independent rationale')).toHaveValue('');
 expect(screen.getByLabelText('Independent evidence: 1234567893 T1021')).not.toBeChecked();
 expect(screen.queryByLabelText('First reviewer account')).toBeNull();
});

it('describes who can start a round when the unassigned reviewer has no task',async()=>{
 view.rounds=[];mount({person:{...person,sub:'r2'}});
 expect(await screen.findByText(/case owner can start a round/)).toBeVisible();
 expect(screen.queryByLabelText('Private independent rationale')).toBeNull();
});
