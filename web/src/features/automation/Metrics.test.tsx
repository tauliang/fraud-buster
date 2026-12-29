import {fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {Metrics} from './Metrics';

afterEach(()=>vi.unstubAllGlobals());

function response(masked:boolean){
  const count=masked?null:4;
  return Response.json({contract_version:1,request_id:'r',dashboard:{
    snapshot:'12345',leadership:masked,as_of:'2026-01-01',
    work:{open:count,overdue:count,blocked:count,teams:{Unit:count},outcomes:{no_issue:count}},
    tasks:masked?[]:[{case_id:'a',stage:'in_review',age_hours:2,team:'Team',overdue:true,owned:false,blocked:true}],
    cohorts:{historical:count,synthetic:count},quality:{overturned:count},runs:{last_success:null,partial:0,retries:0,stale:true,failures:1,lag_hours:null},
    targets:{effort:{title:'Routine time',goal:'70–85%',status:'unmeasured',done:null,eligible:null,excluded:null,
       reason:'Missing pilot',owner:'Evaluation lead'}},
    finance:{improper:null,recovered:100},evaluation:null,
  }});
}
it('switches projection on the server and removes operational links',async()=>{
  const call=vi.fn().mockResolvedValueOnce(response(false)).mockResolvedValueOnce(response(true));
  vi.stubGlobal('fetch',call);
  render(<Metrics/>);
  expect(await screen.findByRole('link')).toHaveAttribute('href','#cases/a');
  expect(screen.getByText('Routine time')).toBeVisible();
  fireEvent.click(screen.getByRole('checkbox'));
  expect(await screen.findByText(/Small cells/)).toBeVisible();
  expect(screen.queryByRole('link')).toBeNull();
  expect(call.mock.calls[1][0]).toContain('leadership=true');
});
it('recovers after a failed dashboard request',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockRejectedValueOnce(new Error('private')).mockResolvedValueOnce(response(false)));
  render(<Metrics/>);
  fireEvent.click(await screen.findByRole('button',{name:/Retry/}));
  expect(await screen.findByRole('link')).toBeVisible();
});
