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

it('labels real HHS sign-in and does not show fabricated graph suggestions',async()=>{
 const {DemoScenario}=await import('./DemoSignIn');
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json(envelope({enabled:true,fictional:false,personas:['analyst','reviewer'],starting_points:{snapshot_id:'a'.repeat(64),proposal_id:null},real_data:{cohort_rows:72,signals:4,screening:{pairs_screened:1024,lead_pairs:4,control_pairs:4,period_start:'2024-04',period_end:'2024-12'},sources:[{title:'Medicaid provider spending',rows:238015729,release:'2026-02-09'}]}}))));
 render(<><DemoSignIn onToken={vi.fn()}/><DemoScenario/></>);
 expect(await screen.findByRole('button',{name:'Explore HHS data as analyst'})).toBeVisible();
 expect(await screen.findByText(/72 original source cells/)).toBeVisible();
 expect(screen.queryByText(/Product graph:/)).toBeNull();
 expect(screen.queryByText(/Fictional local evaluation/)).toBeNull();
});
