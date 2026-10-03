import {render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach,describe,it,expect,vi} from 'vitest';
import {LinkReview} from './LinkReview';
const id='a'.repeat(64);
const proposal={contract_version:1,request_id:'fictional-request',proposal_id:id,proposal_hash:'b'.repeat(64),current_view_version:0,activation:'fixture',evidence_hash:'c'.repeat(64),scope:{dataset:'hcpcs',program:'Medicaid',provider_role:'billing',cohort:'fictional'},observations:[{record_id:'d'.repeat(64),observed_at:'2024-01-01',npi_raw:'1234567893',name:'Fictional A',address:null},{record_id:'e'.repeat(64),observed_at:'2024-02-01',npi_raw:null,name:'Fictional B',address:'Fictional address'}]};
const success={contract_version:1,request_id:'decision',proposal_id:id,choice:'accept',view_version:1,view_hash:'f'.repeat(64),activation:'fixture'};
afterEach(()=>vi.restoreAllMocks());
async function open(){await userEvent.type(screen.getByLabelText('Proposal ID'),id);await userEvent.click(screen.getByRole('button',{name:'Open proposal'}));await screen.findByText('Fictional A');}
describe('link review',()=>{
 it('keeps unavailable enrichment visible and missing NPIs unknown',async()=>{
  vi.spyOn(globalThis,'fetch').mockResolvedValue(new Response(JSON.stringify(proposal)));
  render(<LinkReview canReview={false}/>);await open();
  expect(screen.getByText(/Live candidate generation is blocked/)).toBeVisible();
  expect(screen.getByText('Missing source NPI')).toBeVisible();
  expect(screen.getByRole('button',{name:'Accept link'})).toBeDisabled();
  expect(screen.getByText('2024-02-01')).toBeVisible();
 });
 it('submits a pinned version and requires a reason before review',async()=>{
  const calls:string[]=[];
  vi.spyOn(globalThis,'fetch').mockImplementation(async(_path,init)=>{if(init?.method==='POST'){calls.push(String(init.body));return new Response(JSON.stringify(success));}return new Response(JSON.stringify(proposal));});
  render(<LinkReview canReview/>);await open();
  expect(screen.getByRole('button',{name:'Accept link'})).toBeDisabled();
  await userEvent.type(screen.getByLabelText('Review reason'),'Fictional independent review');
  await userEvent.click(screen.getByRole('button',{name:'Accept link'}));
  expect(await screen.findByText(/Recorded accept at identity view version 1/)).toBeVisible();
  const body=JSON.parse(calls[0]);expect(body.proposal_hash).toBe('b'.repeat(64));expect(body.decision.expected_view_version).toBe(0);expect(body.decision.choice).toBe('accept');
  expect(screen.getByRole('button',{name:'Accept link'})).toBeDisabled();
 });
 it('retries an uncertain request with its original command and frozen reason',async()=>{
  const calls:string[]=[];
  vi.spyOn(globalThis,'fetch').mockImplementation(async(_path,init)=>{if(init?.method==='POST'){calls.push(String(init.body));return calls.length===1?new Response(JSON.stringify({code:'dependency_unavailable'}),{status:503}):new Response(JSON.stringify(success));}return new Response(JSON.stringify(proposal));});
  render(<LinkReview canReview/>);await open();await userEvent.type(screen.getByLabelText('Review reason'),'Original reason');await userEvent.click(screen.getByRole('button',{name:'Accept link'}));
  await screen.findByRole('alert');await userEvent.click(screen.getByRole('button',{name:'Retry decision'}));
  await screen.findByText(/Recorded accept/);expect(calls[1]).toBe(calls[0]);
 });
 it('shows read failure and can retry the same proposal',async()=>{
  vi.spyOn(globalThis,'fetch').mockRejectedValueOnce(new Error('offline')).mockResolvedValue(new Response(JSON.stringify(proposal)));
  render(<LinkReview canReview/>);await userEvent.type(screen.getByLabelText('Proposal ID'),id);await userEvent.click(screen.getByRole('button',{name:'Open proposal'}));
  await screen.findByRole('alert');await userEvent.click(screen.getByRole('button',{name:'Retry proposal'}));await screen.findByText('Fictional A');
 });
 it('rejects response mixing before showing evidence or decision success',async()=>{
  vi.spyOn(globalThis,'fetch').mockResolvedValue(new Response(JSON.stringify({...proposal,proposal_id:'9'.repeat(64)})));
  render(<LinkReview canReview/>);await userEvent.type(screen.getByLabelText('Proposal ID'),id);await userEvent.click(screen.getByRole('button',{name:'Open proposal'}));
  await screen.findByRole('alert');expect(screen.queryByText('Fictional A')).not.toBeInTheDocument();
 });
 it('records rejection with the same reason and evidence boundary',async()=>{
  vi.spyOn(globalThis,'fetch').mockImplementation(async(_path,init)=>new Response(JSON.stringify(init?.method==='POST'?{...success,choice:'reject'}:proposal)));
  render(<LinkReview canReview/>);await open();await userEvent.type(screen.getByLabelText('Review reason'),'Insufficient independent evidence');await userEvent.click(screen.getByRole('button',{name:'Reject link'}));
  expect(await screen.findByText(/Recorded reject/)).toBeVisible();
 });
});

it('cannot discard a committed but unacknowledged command by reopening',async()=>{
 const calls:string[]=[];let reads=0;
 vi.spyOn(globalThis,'fetch').mockImplementation(async(_path,init)=>{if(init?.method==='POST'){calls.push(String(init.body));return calls.length===1?Promise.reject(new Error('lost acknowledgment')):new Response(JSON.stringify(success));}reads++;return new Response(JSON.stringify({...proposal,current_view_version:reads===1?0:1}));});
 render(<LinkReview canReview/>);await open();await userEvent.type(screen.getByLabelText('Review reason'),'Original pinned reason');await userEvent.click(screen.getByRole('button',{name:'Accept link'}));await screen.findByRole('alert');
 expect(screen.getByRole('button',{name:'Open proposal'})).toBeDisabled();
 await userEvent.click(screen.getByRole('button',{name:'Open proposal'}));expect(reads).toBe(1);
 await userEvent.click(screen.getByRole('button',{name:'Retry decision'}));await screen.findByText(/Recorded accept at identity view version 1/);expect(calls[1]).toBe(calls[0]);
});
it('allows loading the latest view after a definitive stale-version rejection',async()=>{
 vi.spyOn(globalThis,'fetch').mockImplementation(async(_path,init)=>new Response(JSON.stringify(init?.method==='POST'?{code:'stale_version'}:proposal),{status:init?.method==='POST'?409:200}));
 render(<LinkReview canReview/>);await open();await userEvent.type(screen.getByLabelText('Review reason'),'Original reason');await userEvent.click(screen.getByRole('button',{name:'Accept link'}));await screen.findByRole('alert');
 expect(screen.getByRole('button',{name:'Open proposal'})).toBeEnabled();expect(screen.queryByRole('button',{name:'Retry decision'})).toBeNull();
});
