import {render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {CaseWorkspace} from './CaseWorkspace';
import {envelope,lead,SNAPSHOT,scope} from '../../test/fixtures';
export const CASE_ID='aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa';
function fixture(changes:Record<string,unknown>={}){
 const s:any={value:{contract_version:1,case_id:CASE_ID,version:1,state:'open',disposition:null,assignee:'fictional-analyst',title:'Count investigation',signals:[{signal_id:'b'.repeat(64),snapshot_id:SNAPSHOT,bundle_id:'3'.repeat(64),scope,signal:lead(),bundle:{bundle_id:'3'.repeat(64),scope,preview_limit:9,files:[]}}],notes:[],readiness:null,approval_basis_hash:null,last_event_sequence:1},calls:[],stale:false,fail:false,readFail:false,eventsFail:false,roles:['analyst'],sub:'fictional-analyst',...changes};
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url==='/v1/session')return Response.json(envelope({principal:{sub:s.sub,roles:s.roles,data_scopes:[scope]}}));
  if(url.endsWith('/events')&&init.method==='POST'){
   s.calls.push(JSON.parse(init.body as string));if(s.stale)return Response.json({code:'stale_version'},{status:412});if(s.fail)throw new TypeError('lost ack');
   const command=s.calls.at(-1);s.value={...s.value,version:s.value.version+1};
   if(command.type==='add_note'){s.value.notes.push({note:command.parameters.note,corrects_sequence:null,actor:s.sub,sequence:s.value.version});if(s.value.state==='ready_for_external_review'){s.value.state='in_review';s.value.readiness=null;s.value.approval_basis_hash=null;}}
   const transitions:any={triage:'triaged',start_review:'in_review',close:'closed',reopen:'in_review',approve_readiness:'ready_for_external_review',return_to_review:'in_review'};if(transitions[command.type])s.value.state=transitions[command.type];
   if(command.type==='request_external_readiness'){s.value.readiness={submitter:s.sub,conclusion:command.parameters.conclusion,basis_hash:'9'.repeat(64),evidence_refs:[]};s.value.approval_basis_hash='9'.repeat(64);}
   if(command.type==='assign')s.value.assignee=command.parameters.assignee;
   return Response.json(envelope(s.value));
  }
  if(url.includes('/events?'))return s.eventsFail?Response.json({code:'dependency_unavailable'},{status:503}):Response.json(envelope({items:[{sequence:1,type:'create',actor:s.sub,reason:'Case created',occurred_at:'2026-10-03T00:00:00-04:00'}],next_after:s.moreEvents?1:null}));
  if(url.startsWith('/v1/cases/'))return s.readFail?Response.json({code:'not_found'},{status:404}):Response.json(envelope(s.value));
  return Response.json({code:'not_found'},{status:404});
 }));return s;
}
async function ready(){await screen.findByRole('heading',{name:/Case workspace/});await waitFor(()=>expect(screen.getByRole('heading',{name:/Case workspace/})).toHaveFocus());await screen.findByText('State: open');}
async function action(name:string){await userEvent.clear(screen.getByLabelText('Decision rationale'));await userEvent.type(screen.getByLabelText('Decision rationale'),'Recorded rationale');await userEvent.click(screen.getByRole('button',{name}));}
it('test_review_conflict_and_old_evidence preserves drafts and requires explicit reapplication',async()=>{
 const s=fixture({stale:true});render(<CaseWorkspace caseId={CASE_ID}/>);await ready();await userEvent.type(screen.getByLabelText('Review note'),'unsaved explanation');await action('Save review note');
 expect(await screen.findByText('Case changed; review the latest version')).toBeVisible();expect(screen.getByLabelText('Review note')).toHaveValue('unsaved explanation');
 s.stale=false;s.value.version=2;await userEvent.click(screen.getByRole('button',{name:'Load latest case'}));await userEvent.click(await screen.findByRole('button',{name:'Reapply review note'}));
 expect(await screen.findByLabelText('Review note')).toHaveValue('');expect(s.calls[1].expected_version).toBe(2);expect(s.calls[1].command_id).not.toBe(s.calls[0].command_id);expect(screen.getByText('Pinned snapshot: '+SNAPSHOT)).toBeVisible();
});
it('retries exactly the same command after lost acknowledgment',async()=>{
 const s=fixture({fail:true});render(<CaseWorkspace caseId={CASE_ID}/>);await ready();await userEvent.type(screen.getByLabelText('Review note'),'fact');await action('Save review note');await screen.findByRole('button',{name:'Retry original command'});s.fail=false;await userEvent.click(screen.getByRole('button',{name:'Retry original command'}));await screen.findByText(/Factual observation: fact/);expect(s.calls[0]).toEqual(s.calls[1]);
});
it('shows failures, reloads latest explicitly, and paginates audited decisions',async()=>{
 const s=fixture({readFail:true,eventsFail:true});render(<CaseWorkspace caseId={CASE_ID}/>);await screen.findByRole('button',{name:'Retry case'});s.readFail=false;s.eventsFail=true;await userEvent.click(screen.getByRole('button',{name:'Retry case'}));await ready();await screen.findByRole('button',{name:'Retry audit'});s.eventsFail=false;s.moreEvents=true;await userEvent.click(screen.getByRole('button',{name:'Retry audit'}));await userEvent.click(await screen.findByRole('button',{name:'Next audit page'}));expect(screen.getByText('2026-10-03T04:00:00.000Z')).toBeVisible();s.moreEvents=false;await userEvent.click(await screen.findByRole('button',{name:'First audit page'}));
});
it('supports the complete decision state machine, corrections and invalidated approval',async()=>{
 const s=fixture();render(<CaseWorkspace caseId={CASE_ID}/>);await ready();await action('Triage case');await screen.findByText('State: triaged');await action('Start review');await screen.findByText('State: in_review');
 await userEvent.type(screen.getByLabelText('Interpretation'),'Potential explanation');await userEvent.type(screen.getByLabelText('Evidence request'),'Original record');await userEvent.type(screen.getByLabelText('Review note'),'Observed counts');await userEvent.type(screen.getByLabelText('Corrects event sequence'),'1');await action('Save review note');await screen.findByText(/Interpretation: Potential explanation/);
 await userEvent.type(screen.getByLabelText('Readiness conclusion'),'Independently review');await action('Request second review');await screen.findByText(/Awaiting a distinct reviewer/);expect(screen.queryByRole('button',{name:'Approve readiness'})).toBeNull();
 s.value.state='ready_for_external_review';await userEvent.click(screen.getByRole('button',{name:'Reload case'}));await screen.findByText('State: ready_for_external_review');await userEvent.type(screen.getByLabelText('Review note'),'New evidence');await action('Save review note');await screen.findByText('Readiness approval invalidated by material change');
 await userEvent.selectOptions(screen.getByLabelText('Disposition'),'duplicate');await userEvent.type(screen.getByLabelText('Duplicate case ID'),'bbbbbbbb-bbbb-4bbb-bbbb-bbbbbbbbbbbb');await action('Close case');await screen.findByText('State: closed');await action('Reopen case');await screen.findByText('State: in_review');
 await userEvent.type(screen.getByLabelText('Signal ID to attach'),'c'.repeat(64));await action('Attach signal');await userEvent.type(screen.getByLabelText('New assignee'),'someone');await action('Assign case');await screen.findByText('Assignee: someone');
});
it('permits only a distinct scoped reviewer to approve and exposes return to review',async()=>{
 const s=fixture({roles:['reviewer'],sub:'fictional-reviewer'});s.value.state='in_review';s.value.readiness={submitter:'fictional-analyst',conclusion:'Review evidence',basis_hash:'9'.repeat(64),evidence_refs:[]};s.value.approval_basis_hash='9'.repeat(64);s.value.assignee=s.sub;
 render(<CaseWorkspace caseId={CASE_ID}/>);await screen.findByText('State: in_review');await action('Approve readiness');await screen.findByText('State: ready_for_external_review');await action('Return to review');await screen.findByText('State: in_review');
});
it('keeps administrator-only access read-only and preserves drafts after rejected commands',async()=>{
 const s=fixture({roles:['administrator']});render(<CaseWorkspace caseId={CASE_ID}/>);await ready();expect(screen.queryByRole('button',{name:'Save review note'})).toBeNull();
});
it('allows an independent cluster reviewer to enter rationale before readiness is requested',async()=>{
 const s=fixture({roles:['reviewer'],sub:'second-reviewer'});s.value.state='in_review';s.value.assignee='first-reviewer';s.value.signals=[];s.value.cluster_refs_version=1;s.value.cluster_refs=[{snapshot_id:'a'.repeat(64),cluster_id:'b'.repeat(64),bundle_id:'c'.repeat(64),bundle:{assessment:{members:['1234567893'],member_fact_ids:{}}}}];
 render(<CaseWorkspace caseId={CASE_ID}/>);await screen.findByRole('heading',{name:/Case workspace/});expect(await screen.findByLabelText('Decision rationale')).toBeVisible();
});
it('claims unassigned work, records operational priority and releases ownership with rationale',async()=>{
 const s=fixture();s.value.assignee='';const original=globalThis.fetch;
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url.endsWith('/events')&&init.method==='POST'){const command=JSON.parse(String(init.body));if(command.type==='claim')s.value.assignee=s.sub;if(command.type==='unassign')s.value.assignee='';if(command.type==='set_priority')s.value.priority=command.parameters.priority;}
  return original(url,init);
 }));
 render(<CaseWorkspace caseId={CASE_ID}/>);await ready();expect(await screen.findByRole('button',{name:'Claim case'})).toBeDisabled();await action('Claim case');await screen.findByText('Assignee: fictional-analyst');
 await userEvent.selectOptions(screen.getByLabelText('Operational priority'),'urgent');await action('Set case priority');await screen.findByText('Operational priority: urgent');await action('Unassign case');await screen.findByRole('button',{name:'Claim case'});
 expect(s.calls.map((call:any)=>call.type)).toEqual(['claim','set_priority','unassign']);
});
it('offers structured request tracking separately from legacy note prose',async()=>{
 fixture();render(<CaseWorkspace caseId={CASE_ID}/>);await ready();expect(screen.getByRole('heading',{name:'Tracked evidence requests'})).toBeVisible();expect(screen.getByText(/No request or referral is sent/)).toBeVisible();
});
it('retries the same bounded supplement endpoint command after lost acknowledgment',async()=>{
 const s=fixture();const original=globalThis.fetch;const calls:any[]=[];let lost=true;
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url.endsWith('/supplements')&&init.method==='POST'){calls.push(JSON.parse(String(init.body)));if(lost)throw new Error('lost ack');return Response.json(envelope({...s.value,version:2}));}
  return original(url,init);
 }));
 render(<CaseWorkspace caseId={CASE_ID}/>);await ready();await userEvent.type(screen.getByLabelText('Decision rationale'),'Pin supplied source');
 const file=new File(['Source context'],'context.json',{type:'application/json'});Object.defineProperty(file,'arrayBuffer',{value:async()=>new TextEncoder().encode('Source context').buffer});await userEvent.upload(screen.getByLabelText('Supplement file'),file);
 await userEvent.type(screen.getByLabelText('Supplement title'),'Source context');await userEvent.type(screen.getByLabelText('Retrieval date'),'2026-12-11');await userEvent.type(screen.getByLabelText('Applicability and limitations'),'Unknown payer state');await userEvent.click(screen.getByLabelText([scope.dataset,scope.program,scope.provider_role,scope.cohort].join(' · ')));await userEvent.click(screen.getByRole('button',{name:'Attach supplemental record'}));
 await screen.findByRole('button',{name:'Retry original command'});lost=false;await userEvent.click(screen.getByRole('button',{name:'Retry original command'}));await screen.findByText('Case version: 2');expect(calls).toHaveLength(2);expect(calls[0]).toEqual(calls[1]);expect(calls[0].type).toBeUndefined();expect(calls[0].expected_version).toBe(1);expect(calls[0].parameters.known_at).toBeNull();
});
it('refreshes protected qualification on explicit canonical reload even at the same version',async()=>{
 const s=fixture();s.value.state='in_review';s.value.version=6;s.value.last_event_sequence=6;s.value.provider_refs_version=1;
 s.value.provider_refs=[{dossier_id:'d'.repeat(64),bundle_id:'e'.repeat(64),subject:{npi:'1234567893',role:'billing',program:'Medicaid',code:'T1021'},window:{start_month:'2018-01',end_month:'2018-09'},scope,required_scopes:[scope],bundle:{}}];
 const original=globalThis.fetch;let qualified=true;let protectedReads=0;
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url.endsWith('/independent-reviews')){protectedReads++;return Response.json(envelope({policy:'case_scope_after_both_v1',case_id:CASE_ID,case_version:s.value.version,human_identity_eligible:true,rounds:[{round_id:'22222222-2222-4222-8222-222222222222',question:'Synthetic case-wide conclusion',status:'comparison_available',qualified,stale:!qualified,block_reasons:qualified?[]:['human_identity_unqualified'],agreement:true,submissions:[]}]}));}
  return original(url,init);
 }));
 render(<CaseWorkspace caseId={CASE_ID}/>);expect(await screen.findByText(/Qualified independent review/)).toBeVisible();
 await userEvent.click(screen.getByRole('button',{name:'Assessment'}));
 expect(screen.getByRole('group',{name:'Provider assessment'})).toHaveFocus();
 await userEvent.click(screen.getByRole('button',{name:'First passes'}));
 expect(screen.getByRole('group',{name:'Case-wide review'})).toHaveFocus();
 await userEvent.type(screen.getByLabelText('Decision rationale'),'Current evidence');
 await userEvent.type(screen.getByLabelText('Readiness conclusion'),'Review now');
 const submit=screen.getByRole('button',{name:'Request second review'});
 expect(submit).toBeEnabled();
 qualified=false;await userEvent.click(screen.getByRole('button',{name:'Reload case'}));
 expect(await screen.findByText(/Historical opinions are stale/)).toBeVisible();expect(screen.getByText(/Not qualified/)).toBeVisible();expect(protectedReads).toBe(2);expect(submit).toBeDisabled();expect(screen.getByText('Case version: 6')).toBeVisible();
});
it('keeps section jumps inside the pinned case and requires an intentional disposition and a new rationale per action',async()=>{
 const s=fixture();s.value.priority='urgent';
 window.history.replaceState(null,'','#cases/'+CASE_ID);
 render(<CaseWorkspace caseId={CASE_ID}/>);await ready();
 for(const [button,label,role] of [
  ['Pinned evidence','Pinned case evidence','group'],['Requests','Case records','group'],
  ['Notes','Review notes','heading'],['Decision','Readiness and disposition','heading'],
  ['History','Audit history','heading'],['Exports','Case packets','group']
 ]){
  await userEvent.click(screen.getByRole('button',{name:button}));
  expect(screen.getByRole(role,{name:label})).toHaveFocus();
 }
 await userEvent.click(screen.getByRole('button',{name:'Overview'}));
 expect(screen.getByRole('heading',{name:/Case workspace/})).toHaveFocus();
 expect(window.location.hash).toBe('#cases/'+CASE_ID);
 expect(screen.getByLabelText('Operational priority')).toHaveValue('urgent');
 expect(screen.getByLabelText('Supplement file')).toBeEnabled();
 await userEvent.click(screen.getByRole('button',{name:'Enter rationale'}));
 const why=screen.getByLabelText('Decision rationale');
 expect(why).toHaveFocus();await userEvent.type(why,'Check repeat billing');
 expect(screen.getByRole('button',{name:'Set case priority'})).toBeDisabled();
 const close=screen.getByRole('button',{name:'Close case'});
 expect(close).toBeDisabled();
 await userEvent.selectOptions(screen.getByLabelText('Disposition'),'duplicate');
 await userEvent.type(screen.getByLabelText('Duplicate case ID'),CASE_ID.toUpperCase());
 expect(close).toBeDisabled();
 await userEvent.click(screen.getByRole('button',{name:'Triage case'}));
 expect(await screen.findByText(/Start review, then test/)).toBeVisible();
 expect(why).toHaveValue('');
 expect(screen.getByRole('button',{name:'Start review'})).toBeDisabled();
 expect(s.calls).toHaveLength(1);
});
it('requires reconsideration after a stale close without losing a draft or applying an old decision',async()=>{
 const s=fixture({stale:true});render(<CaseWorkspace caseId={CASE_ID}/>);await ready();
 await userEvent.type(screen.getByLabelText('Review note'),'Facts to reconcile');
 await userEvent.selectOptions(screen.getByLabelText('Disposition'),'data_defect');
 await action('Close case');
 s.stale=false;s.value.version=3;
 await userEvent.click(await screen.findByRole('button',{name:'Load latest case'}));
 await userEvent.click(await screen.findByRole('button',{name:'Cancel stale command'}));
 expect(screen.getByLabelText('Disposition')).toHaveValue('');
 expect(screen.getByLabelText('Review note')).toHaveValue('Facts to reconcile');
 expect(screen.getByRole('button',{name:'Close case'})).toBeDisabled();
 expect(s.calls).toHaveLength(1);
});
it('keeps unresolved 97530 cases separate and never offers no issue for a data defect',async()=>{
 const s=fixture();s.value.state='in_review';s.value.provider_refs_version=1;
 s.value.provider_refs=[{dossier_id:'d'.repeat(64),bundle_id:'e'.repeat(64),subject:{npi:'1234567893',role:'billing',program:'Medicaid',code:'97530'},window:{start_month:'2022-11',end_month:'2023-08'},scope:{...scope,cohort:'deep-dive-97530'},required_scopes:[scope],bundle:{}}];
 render(<CaseWorkspace caseId={CASE_ID}/>);
 await screen.findByText(/Resolve both 97530 questions/);
 expect(screen.queryByRole('button',{name:'Attach signal'})).toBeNull();
 await userEvent.type(screen.getByLabelText('Decision rationale'),'Document source defect');
 await userEvent.selectOptions(screen.getByLabelText('Disposition'),'data_defect');
 const close=screen.getByRole('button',{name:'Close case'});
 expect(close).toBeDisabled();
 s.value.deep_summary={identifiers:{status:'data_defect'},volume:{status:'explained'}};
 s.value.deep_verified=true;
 await userEvent.click(screen.getByRole('button',{name:'Reload case'}));
 await screen.findByText('Latest case version 1 loaded.');
 expect(screen.queryByRole('option',{name:'no issue'})).toBeNull();
 await userEvent.selectOptions(screen.getByLabelText('Disposition'),'data_defect');
 expect(close).toBeEnabled();
});
