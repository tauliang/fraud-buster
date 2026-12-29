import { act,render,screen,waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect,it,vi } from 'vitest';
import { App } from './App';
import { mockApi,reviewCase,envelope } from './test/fixtures';
it('signs in with verified claims, selects a release and signs out',async()=>{
 mockApi({});render(<App/>);
 await userEvent.type(screen.getByLabelText('Access token'),'fictional-token');
 await userEvent.click(screen.getByRole('button',{name:'Sign in'}));
 expect(await screen.findByText('Signed in as fictional-analyst')).toBeVisible();
 await screen.findByRole('button',{name:/Inspect/});
 await userEvent.click(screen.getByRole('button',{name:'Data health'}));
 await userEvent.click(screen.getByRole('button',{name:'Providers'}));
 expect(screen.getByText(/Select a signal to inspect/)).toBeVisible();
 await userEvent.click(screen.getByRole('button',{name:'Runs'}));
 await userEvent.type(screen.getByLabelText('Run ID'),'fictional-run');await userEvent.click(screen.getByRole('button',{name:'Open run'}));
 expect(await screen.findByText('Stage: complete')).toBeVisible();
 await userEvent.click(screen.getByRole('button',{name:'Sign out'}));
 expect(screen.getByLabelText('Access token')).toHaveValue('');
});
it('shows sign-in failures and empty authorized releases',async()=>{
 const state=mockApi({sessionFails:true});render(<App/>);await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));
 expect(await screen.findByRole('alert')).toHaveTextContent('Sign in again');state.sessionFails=false;state.noSnapshots=true;
 await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));
 expect(await screen.findByText('No authorized published snapshots are available for count analysis')).toBeVisible();
});
it('offers retry for failed snapshot discovery and rejects failed run reads',async()=>{
 const state=mockApi({snapshotsFail:true});render(<App/>);await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));
 await screen.findByRole('alert');state.snapshotsFail=false;await userEvent.click(screen.getByRole('button',{name:'Retry snapshots'}));
 await screen.findByRole('button',{name:/Inspect/});await userEvent.click(screen.getByRole('button',{name:'Runs'}));
 state.runFail=true;await userEvent.type(screen.getByLabelText('Run ID'),'bad');await userEvent.click(screen.getByRole('button',{name:'Open run'}));
 expect(await screen.findByRole('alert')).toHaveTextContent('Request could not be completed');
});

it('creates an exact pinned case, retries lost acknowledgment and opens cases by ID',async()=>{
 const state=mockApi({caseCreationFails:true});render(<App/>);await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));await userEvent.click(await screen.findByRole('button',{name:/Inspect/}));await userEvent.click(await screen.findByRole('button',{name:'Create case with this signal'}));await screen.findByRole('button',{name:'Retry case creation'});state.caseCreationFails=false;await userEvent.click(screen.getByRole('button',{name:'Retry case creation'}));await screen.findByRole('heading',{name:/Case workspace/});expect(JSON.parse(state.caseRequests[0].body).title).toBe('Count review · A0001 · 2018-01 – 2018-09');expect(state.caseRequests[0].body).toBe(state.caseRequests[1].body);expect(state.caseRequests[0].headers).toEqual(state.caseRequests[1].headers);
 await userEvent.type(screen.getByLabelText('Review note'),'kept in memory');await userEvent.click(screen.getByRole('button',{name:'Leads'}));await userEvent.click(screen.getByRole('button',{name:'Cases'}));expect(screen.getByLabelText('Review note')).toHaveValue('kept in memory');await userEvent.type(screen.getByLabelText('Case ID'),reviewCase().case_id);await userEvent.click(screen.getByRole('button',{name:'Open case'}));
});
it('reports safe sign-in transport failures and fences late case creation after sign-out',async()=>{
 const state=mockApi({sessionError:true});const original=globalThis.fetch;render(<App/>);await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));expect(await screen.findByRole('alert')).toHaveTextContent('Service temporarily unavailable');state.sessionError=false;await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));await userEvent.click(await screen.findByRole('button',{name:/Inspect/}));
 let release!:(value:Response)=>void;vi.stubGlobal('fetch',vi.fn((url:string,init:RequestInit)=>url==='/v1/cases'?new Promise<Response>(resolve=>{release=resolve;}):original(url,init)));
 await userEvent.click(await screen.findByRole('button',{name:'Create case with this signal'}));await userEvent.click(screen.getByRole('button',{name:'Sign out'}));await act(async()=>release(Response.json(envelope(reviewCase()))));expect(screen.getByLabelText('Access token')).toBeVisible();expect(screen.queryByRole('heading',{name:/Case workspace/})).toBeNull();
});
it('recovers case creation after the creation request expires the verified session',async()=>{
 mockApi();const original=globalThis.fetch;let expired=true;vi.stubGlobal('fetch',vi.fn((url:string,init:RequestInit)=>url==='/v1/cases'&&expired?Promise.resolve(Response.json({code:'unauthenticated'},{status:401})):original(url,init)));
 render(<App/>);await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));await userEvent.click(await screen.findByRole('button',{name:/Inspect/}));await userEvent.click(await screen.findByRole('button',{name:'Create case with this signal'}));await screen.findByLabelText('Access token');expired=false;
 await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));await userEvent.click(await screen.findByRole('button',{name:/Inspect/}));await userEvent.click(await screen.findByRole('button',{name:'Create case with this signal'}));expect(await screen.findByTestId('case-id')).toHaveTextContent(reviewCase().case_id);expect(screen.queryByText('Creating pinned case…')).toBeNull();
});

it('opens relationship exploration when there is no authorized HCPCS snapshot',async()=>{
 mockApi({noSnapshots:true});render(<App/>);
 await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));
 await userEvent.click(await screen.findByRole('button',{name:'Providers'}));
 expect(await screen.findByRole('heading',{name:'Product relationship exploration'})).toBeVisible();
});

it('opens bounded link review with blocked live generation',async()=>{
 mockApi({noSnapshots:true});render(<App/>);
 await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));
 await userEvent.click(await screen.findByRole('button',{name:'Link review'}));
 expect(await screen.findByRole('heading',{name:'Link review'})).toBeVisible();
 expect(screen.getByText(/Live candidate generation is blocked/)).toBeVisible();
});

it('retains an uncertain link command across primary navigation',async()=>{
 mockApi({noSnapshots:true});const original=globalThis.fetch;const id='a'.repeat(64);const calls:string[]=[];
 const proposal={proposal_id:id,proposal_hash:'b'.repeat(64),current_view_version:0,activation:'fixture',evidence_hash:'c'.repeat(64),scope:{dataset:'hcpcs',program:'Medicaid',provider_role:'billing',cohort:'fictional'},observations:['d','e'].map(c=>({record_id:c.repeat(64),observed_at:'2024-01-01',npi_raw:null,name:'Fictional '+c,address:null}))};
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url==='/v1/session')return Response.json(envelope({principal:{sub:'fictional-reviewer',roles:['reviewer'],data_scopes:[proposal.scope]}}));
  if(url.startsWith('/v1/link-proposals/')){if(init?.method==='POST'){calls.push(String(init.body));if(calls.length===1)throw new Error('lost acknowledgment');return Response.json(envelope({proposal_id:id,choice:'accept',view_version:1,view_hash:'f'.repeat(64),activation:'fixture'}));}return Response.json(envelope(proposal));}
  return original(url,init);
 }));
 render(<App/>);await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));await userEvent.click(await screen.findByRole('button',{name:'Link review'}));await userEvent.type(screen.getByLabelText('Proposal ID'),id);await userEvent.click(screen.getByRole('button',{name:'Open proposal'}));await screen.findByText('Fictional d');await userEvent.type(screen.getByLabelText('Review reason'),'Original reason');await userEvent.click(screen.getByRole('button',{name:'Accept link'}));await screen.findByRole('button',{name:'Retry decision'});
 await userEvent.click(screen.getByRole('button',{name:'Runs'}));await userEvent.click(screen.getByRole('button',{name:'Link review'}));await userEvent.click(screen.getByRole('button',{name:'Retry decision'}));await screen.findByText(/Recorded accept at identity view version 1/);expect(calls[1]).toBe(calls[0]);
});
it('opens a direct case hash only after authentication and follows later related links',async()=>{
 const s=mockApi();window.location.hash='#cases/'+reviewCase().case_id;render(<App/>);
 expect(s.urls.some((url:string)=>url.startsWith('/v1/cases/'))).toBe(false);
 await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));await screen.findByTestId('case-id');
 expect(screen.getByRole('button',{name:'Cases'})).toHaveAttribute('aria-current','page');
 await userEvent.click(screen.getByRole('button',{name:'Leads'}));window.location.hash='#cases/bbbbbbbb-bbbb-4bbb-bbbb-bbbbbbbbbbbb';window.dispatchEvent(new HashChangeEvent('hashchange'));
 await screen.findByTestId('case-id');expect(s.urls.some((url:string)=>url.includes('/v1/cases/bbbbbbbb-bbbb-4bbb-bbbb-bbbbbbbbbbbb'))).toBe(true);
});
it('reopens the same related case after navigating from its workspace to Leads without reloading the page',async()=>{
 const state=mockApi(),original=globalThis.fetch,c=reviewCase();window.history.replaceState(null,'','#cases/'+c.case_id);
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>url.startsWith('/v1/related-cases?')?Response.json(envelope({items:[{...c,priority:'normal'}],total:1,next_cursor:null})):original(url,init)));
 render(<App/>);await userEvent.click(screen.getByRole('button',{name:'Use configured local identity'}));await screen.findByRole('heading',{name:/Case workspace/});await userEvent.type(screen.getByLabelText('Review note'),'Retained case A draft');
 await userEvent.click(screen.getByRole('button',{name:'Leads'}));expect(await screen.findByRole('heading',{name:'Leads'})).toBeVisible();await userEvent.click(await screen.findByRole('button',{name:/^Inspect 123/}));const link=await screen.findByRole('link',{name:c.title});expect(link).toHaveAttribute('href',window.location.hash);
 await userEvent.click(link);await waitFor(()=>expect(screen.getByRole('button',{name:'Cases'})).toHaveAttribute('aria-current','page'));expect(screen.getByRole('heading',{name:/Case workspace/})).toBeVisible();expect(screen.getByLabelText('Review note')).toHaveValue('Retained case A draft');expect(window.location.hash).toBe('#cases/'+c.case_id);expect(state.urls.filter((url:string)=>url==='/v1/cases/'+c.case_id)).toHaveLength(1);
});

it('starts an actual-data demonstration in the native case worklist',async()=>{
 mockApi({noSnapshots:true});const original=globalThis.fetch;
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{
  if(url==='/v1/demo/config')return Response.json(envelope({enabled:true,personas:['analyst','reviewer'],data_provenance:'actual_public_hhs',workflow_mode:'demonstration',independent_human_review:false,fictional:false,seeded:false,starting_points:null}));
  if(url==='/v1/demo/session')return Response.json(envelope({access_token:'actual-token',expires_at:'2026-12-12T12:00:00Z'}));
  return original(url,init);
 }));
 render(<App/>);await userEvent.click(await screen.findByRole('button',{name:'Try demonstration analyst'}));
 expect(await screen.findByRole('button',{name:'Cases'})).toHaveAttribute('aria-current','page');
 expect(await screen.findByRole('complementary',{name:'Actual public data demonstration'})).toBeVisible();
 await screen.findByRole('heading',{name:'Case worklist'});
 await waitFor(()=>expect(screen.queryByText('Loading authorized snapshots…')).toBeNull());
 expect(screen.queryByText('No authorized published snapshots are available for count analysis')).toBeNull();
 expect(screen.queryByText(/^0$/)).toBeNull();expect(screen.queryByLabelText('Analytical snapshot')).toBeNull();
 for(const view of ['Leads','Data health','Providers','Clusters']){
  await userEvent.click(screen.getByRole('button',{name:view}));
  expect(screen.getByText('No authorized published snapshots are available for count analysis')).toBeVisible();
  expect(screen.queryByText(/^0$/)).toBeNull();
 }
 for(const view of ['Cases','Provider dossiers','Runs','Link review']){
  await userEvent.click(screen.getByRole('button',{name:view}));
  expect(screen.queryByText('No authorized published snapshots are available for count analysis')).toBeNull();
 }
});

it('opens every authorized demo case, pages through claims and restores normal sign-in defaults', async () => {
  mockApi({noSnapshots: true});
  const original = globalThis.fetch;
  const worklistRequests: URLSearchParams[] = [];
  const unassigned = {...reviewCase(), title: 'Unassigned screening lead', priority: 'normal', assignee: ''};
  const claimed = {...reviewCase(), case_id: 'bbbbbbbb-bbbb-4bbb-bbbb-bbbbbbbbbbbb', title: 'Claimed screening lead', priority: 'high', assignee: 'other-analyst'};
  let actualDemo = true;

  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
    if (url === '/v1/demo/config') {
      const personas = ['analyst', 'reviewer'];
      return Response.json(envelope(actualDemo ? {
        enabled: true, personas, data_provenance: 'actual_public_hhs',
        workflow_mode: 'demonstration', independent_human_review: false,
        fictional: false, seeded: false, starting_points: null,
      } : {enabled: true, personas, fictional: true}));
    }
    if (url === '/v1/demo/session') {
      return Response.json(envelope({access_token: 'demo-token', expires_at: '2026-12-12T12:00:00Z'}));
    }
    if (url.startsWith('/v1/cases?')) {
      const params = new URL(url, 'http://localhost').searchParams;
      worklistRequests.push(params);
      if (params.get('view') === 'mine') {
        return Response.json(envelope({items: [], total: 0, next_cursor: null}));
      }
      if (params.get('view') === 'unassigned') {
        return Response.json(envelope({items: [unassigned], total: 1, next_cursor: null}));
      }
      const next = params.get('cursor') === 'next';
      return Response.json(envelope({items: [next ? claimed : unassigned], total: 2, next_cursor: next ? null : 'next'}));
    }
    return original(url, init);
  }));

  render(<App/>);
  await userEvent.click(await screen.findByRole('button', {name: 'Try demonstration analyst'}));
  expect(await screen.findByRole('link', {name: unassigned.title})).toBeVisible();
  expect(screen.getByLabelText('Worklist view')).toHaveDisplayValue('All authorized cases');
  expect(worklistRequests[0].has('view')).toBe(false);
  expect(screen.getByRole('table', {name: 'Authorized cases'})).toBeVisible();
  expect(screen.getByRole('columnheader', {name: 'Assignee'})).toBeVisible();
  expect(screen.getByRole('cell', {name: 'Unassigned'})).toBeVisible();
  await userEvent.click(screen.getByRole('button', {name: 'Next case page'}));
  expect(await screen.findByRole('link', {name: claimed.title})).toBeVisible();
  expect(worklistRequests.at(-1)?.get('cursor')).toBe('next');
  expect(screen.getByRole('cell', {name: 'other-analyst'})).toBeVisible();
  await userEvent.selectOptions(screen.getByLabelText('Worklist view'), 'unassigned');
  await userEvent.click(screen.getByRole('button', {name: 'Apply case filters'}));
  expect(await screen.findByRole('link', {name: unassigned.title})).toBeVisible();
  expect(worklistRequests.at(-1)?.get('view')).toBe('unassigned');
  expect(worklistRequests.at(-1)?.has('cursor')).toBe(false);
  expect(screen.getByText('1 authorized case')).toBeVisible();

  actualDemo = false;
  await userEvent.click(screen.getByRole('button', {name: 'Sign out'}));
  await userEvent.click(await screen.findByRole('button', {name: 'Try fictional analyst'}));
  await userEvent.click(await screen.findByRole('button', {name: 'Cases'}));
  expect(await screen.findByText('No authorized cases match these filters.')).toBeVisible();
  expect(screen.getByLabelText('Worklist view')).toHaveDisplayValue('Assigned to me');
  expect(worklistRequests.at(-1)?.get('view')).toBe('mine');
});

it('updates the filtered worklist after a claim without losing the open case', async () => {
  mockApi({noSnapshots: true});
  const original = globalThis.fetch;
  let item = {...reviewCase(), assignee: '', priority: 'normal'};
  const path = '/v1/cases/' + item.case_id;
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
    if (url.startsWith('/v1/cases?')) {
      const view = new URL(url, 'http://localhost').searchParams.get('view');
      const visible = view === 'mine' ? !!item.assignee : view === 'unassigned' ? !item.assignee : true;
      return Response.json(envelope({items: visible ? [item] : [], total: visible ? 1 : 0, next_cursor: null}));
    }
    if (url === path) return Response.json(envelope(item));
    if (url === path + '/events' && init.method === 'POST') {
      if (JSON.parse(String(init.body)).type === 'claim') {
        item = {...item, assignee: 'fictional-analyst', version: item.version + 1};
      }
      return Response.json(envelope(item));
    }
    return original(url, init);
  }));

  render(<App/>);
  await userEvent.click(screen.getByRole('button', {name: 'Use configured local identity'}));
  await userEvent.click(await screen.findByRole('button', {name: 'Cases'}));
  expect(screen.getByLabelText('Worklist view')).toHaveDisplayValue('Assigned to me');
  await userEvent.selectOptions(screen.getByLabelText('Worklist view'), 'unassigned');
  await userEvent.click(screen.getByRole('button', {name: 'Apply case filters'}));
  await userEvent.click(await screen.findByRole('link', {name: item.title}));
  expect(await screen.findByText('Assignee: Unassigned')).toBeVisible();
  await userEvent.click(screen.getByRole('button',{name:'Back to worklist'}));
  expect(screen.getByRole('heading',{name:'Case worklist'})).toHaveFocus();
  await userEvent.click(screen.getByRole('button',{name:'Leads'}));
  await userEvent.click(screen.getByRole('button',{name:'Cases'}));
  expect(screen.getByLabelText('Worklist view')).toHaveValue('unassigned');
  await userEvent.click(await screen.findByRole('link',{name:item.title}));
  expect(screen.getByRole('heading',{name:/Case workspace/})).toHaveFocus();
  await userEvent.type(await screen.findByLabelText('Decision rationale'), 'Demo review');
  await userEvent.click(screen.getByRole('button', {name: 'Claim case'}));

  expect(await screen.findByText('Assignee: fictional-analyst')).toBeVisible();
  expect(await screen.findByText('No authorized cases match these filters.')).toBeVisible();
  expect(screen.getByLabelText('Worklist view')).toHaveDisplayValue('Unassigned');
  expect(screen.queryByRole('link', {name: item.title})).toBeNull();
  await userEvent.selectOptions(screen.getByLabelText('Worklist view'), 'mine');
  await userEvent.click(screen.getByRole('button', {name: 'Apply case filters'}));
  expect(await screen.findByRole('cell', {name: 'fictional-analyst'})).toBeVisible();
  expect(screen.getByRole('cell', {name: '2'})).toBeVisible();
});
