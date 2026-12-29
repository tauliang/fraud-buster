import {render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {expect,it,vi} from 'vitest';
import {DemoSignIn} from './DemoSignIn';
import {envelope} from './test/fixtures';
it('offers two fictional identities and keeps tokens out of storage',async()=>{
 const signIn=vi.fn();const calls:RequestInit[]=[];
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{calls.push(init);return Response.json(envelope(url.endsWith('config')?{enabled:true,personas:['analyst','reviewer']}:{access_token:'signed-demo-token',expires_at:'2026-10-03T00:10:00Z'}));}));
 render(<DemoSignIn onToken={signIn}/>);
 await userEvent.click(await screen.findByRole('button',{name:'Try fictional analyst'}));expect(signIn).toHaveBeenCalledWith('signed-demo-token');
 await userEvent.click(screen.getByRole('button',{name:'Try fictional reviewer'}));expect(JSON.parse(calls.at(-1)!.body as string)).toEqual({persona:'reviewer'});
 expect(localStorage.length).toBe(0);expect(sessionStorage.length).toBe(0);
});
it('hides local controls on shared deployment and reports session failures',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json({code:'not_found'},{status:404})));
 const view=render(<DemoSignIn onToken={vi.fn()}/>);await new Promise(resolve=>setTimeout(resolve,10));expect(screen.queryByText('Try fictional analyst')).toBeNull();view.unmount();
 vi.stubGlobal('fetch',vi.fn(async(url:string)=>url.endsWith('config')?Response.json(envelope({enabled:true,personas:['analyst','reviewer']})):Response.json({code:'dependency_unavailable'},{status:503})));
 render(<DemoSignIn onToken={vi.fn()}/>);await userEvent.click(await screen.findByRole('button',{name:'Try fictional analyst'}));expect(await screen.findByRole('alert')).toHaveTextContent('Service temporarily unavailable');
});

it('shows bounded fictional starting points for a signed-in demo',async()=>{
 const {DemoScenario}=await import('./DemoSignIn');
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json(envelope({enabled:true,starting_points:{proposal_id:'a'.repeat(64),snapshot_id:'b'.repeat(64)}}))));
 render(<DemoScenario/>);expect(await screen.findByText('Proposal ID: '+'a'.repeat(64))).toBeVisible();
});

it('distinguishes actual historical public data from demonstration identities and blocked independent review',async()=>{
 const config={enabled:true,personas:['analyst','reviewer'],data_provenance:'actual_public_hhs',workflow_mode:'demonstration',independent_human_review:false,fictional:false,seeded:false,starting_points:null};
 vi.stubGlobal('fetch',vi.fn(async(url:string)=>Response.json(envelope(url.endsWith('config')?config:{access_token:'actual-token',expires_at:'2026-12-12T12:00:00Z'}))));
 const signIn=vi.fn();render(<DemoSignIn onToken={signIn}/>);
 expect(await screen.findByRole('region',{name:'Actual public data demonstration sign-in'})).toHaveTextContent('Historical service-month data');
 expect(screen.getByText(/No qualified independent human review/)).toBeVisible();
 expect(screen.queryByText(/Fictional data/)).toBeNull();
 await userEvent.click(screen.getByRole('button',{name:'Try demonstration analyst'}));expect(signIn).toHaveBeenCalledWith('actual-token','actual_public_hhs');
 const {DemoScenario}=await import('./DemoSignIn');render(<DemoScenario/>);
 expect(await screen.findByRole('complementary',{name:'Actual public data demonstration'})).toHaveTextContent('Payer state, adjudication, service units and current billing remain unknown');
});
it('rejects a contradictory actual-data profile and does not offer sign-in',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json(envelope({enabled:true,personas:['analyst','reviewer'],data_provenance:'actual_public_hhs',workflow_mode:'demonstration',independent_human_review:true}))));
 render(<DemoSignIn onToken={vi.fn()}/>);await new Promise(resolve=>setTimeout(resolve,20));expect(screen.queryByRole('button')).toBeNull();
});

const cohort={
 enabled:true,fictional:false,seeded:false,personas:['analyst','reviewer'],
 starting_points:{snapshot_id:'a'.repeat(64),proposal_id:null},
 real_data:{cohort_rows:72,signals:4,
   screening:{pairs_screened:1024,lead_pairs:4,control_pairs:4,period_start:'2024-04',period_end:'2024-12'},
   sources:[{title:'Medicaid provider spending',rows:238015729,release:'2026-02-09'}]}
};
it('labels the count demo and starts on leads without fictional graph suggestions',async()=>{
 const {DemoScenario}=await import('./DemoSignIn');
 vi.stubGlobal('fetch',vi.fn(async(url:string)=>Response.json(envelope(url.endsWith('config')?cohort:{access_token:'cohort-token',expires_at:'2026-12-12T12:00:00Z'}))));
 const signIn=vi.fn();render(<><DemoSignIn onToken={signIn}/><DemoScenario/></>);
 await userEvent.click(await screen.findByRole('button',{name:'Explore HHS data as analyst'}));
 expect(signIn).toHaveBeenCalledWith('cohort-token');
 expect(screen.getByRole('button',{name:'Explore HHS data as reviewer'})).toBeVisible();
 const summary=await screen.findByRole('complementary',{name:'Real HHS data demonstration'});
 expect(summary).toHaveTextContent('72 original source cells');
 expect(summary).toHaveTextContent('4 unflagged controls');
 expect(summary).toHaveTextContent('Medicaid provider spending');
 expect(screen.queryByText(/Product graph:/)).toBeNull();
 expect(screen.queryByText(/Fictional local evaluation/)).toBeNull();
});
it.each([{real_data:null},{seeded:true},{fictional:true},{independent_human_review:true}])('fails closed on incomplete or contradictory HHS settings %j',async patch=>{
 const {DemoScenario}=await import('./DemoSignIn');
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json(envelope({...cohort,...patch}))));
 render(<><DemoSignIn onToken={vi.fn()}/><DemoScenario/></>);
 await new Promise(resolve=>setTimeout(resolve,20));
 expect(screen.queryByRole('button')).toBeNull();
 expect(screen.queryByRole('complementary')).toBeNull();
});
