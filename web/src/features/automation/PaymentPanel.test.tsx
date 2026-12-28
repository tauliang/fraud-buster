import {render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {request} from '../../api/client';
import {PaymentPanel} from './PaymentPanel';
vi.mock('../../api/client',()=>({request:vi.fn()}));
const root={id:'ref-a',program:'Program 1',payer:'Payer 1',code:'97110',month:'2022-12',
  status:'paid',reason:null,net_paid_cents:8000,service_date:'2022-12-01',units:4,covered_units:4,
  modifiers:['GP'],linkage:'linked',encounter:'service',events:[{id:'event',kind:'replaced',
    sequence:3,code:'97110',decided_on:'2023-04-01',units:4,amount_cents:8000,
    policy_version:'v1',effective_start:'2022-01-01',end_exclusive:'2023-01-01'}]};
const group={id:'ref',code:'97110',payer:'Payer 1',month:'2022-12',reason:'possible_repeat',
  roots:['ref-a','ref-b'],can_confirm:true,decision:null,payer_evidence_id:'payerref'};
const payments={status:'review_required',classification:'synthetic',gap:'Obtain payer records.',
  verified_cents:null,confirmed_error_cents:null,recovered_cents:null,potential_exposure_cents:8000,
  groups:[group],roots:[root,{...root,id:'ref-b',reason:'incomplete',encounter:null,modifiers:[],
    events:[{...root.events[0],policy_version:null,effective_start:null,end_exclusive:null}]}]};
const view={version:1,editable:true,payments};
it('links each root and saves a reasoned decision against the current edition',async()=>{
  vi.mocked(request).mockResolvedValueOnce(view).mockResolvedValueOnce({version:2,editable:false,
    payments:{...payments,groups:[{...group,decision:'confirmed_duplicate'}],confirmed_error_cents:8000}});
  render(<PaymentPanel caseId="abc"/>);
  await screen.findByText(/possible repeat/i);
  expect(screen.getAllByText(/replaced/i)).toHaveLength(2);
  expect(screen.getAllByRole('link')).toHaveLength(2);
  const user=userEvent.setup();
  await user.selectOptions(screen.getByRole('combobox'),'confirmed_duplicate');
  await user.type(screen.getByRole('textbox'),'Reviewed payer evidence');
  await user.click(screen.getByRole('button',{name:/record decision/i}));
  expect(await screen.findByText(/confirmed duplicate/i)).toBeInTheDocument();
  expect(request).toHaveBeenCalledWith('/v1/cases/abc/payments',expect.anything(),
    expect.objectContaining({method:'POST',body:JSON.stringify({version:1,group_id:'ref',
      decision:'confirmed_duplicate',reason:'Reviewed payer evidence'})}));
});
it('prevents an unsupported confirmation and suppresses stale amounts on error',async()=>{
  vi.mocked(request).mockResolvedValueOnce({...view,payments:{...payments,groups:[
    {...group,can_confirm:false,payer_evidence_id:null}]}}).mockRejectedValueOnce(new Error('stale'));
  render(<PaymentPanel caseId="other"/>);
  await screen.findByRole('combobox');
  expect(screen.queryByRole('option',{name:/confirm duplicate/i})).toBeNull();
  await userEvent.type(screen.getByRole('textbox'),'Need payer evidence');
  await userEvent.click(screen.getByRole('button',{name:/record decision/i}));
  expect(await screen.findByText(/refresh/i)).toBeInTheDocument();
  expect(screen.queryByText(/possible repeat/i)).toBeNull();
});
it('does not carry a trace across cases',async()=>{
  vi.mocked(request).mockResolvedValueOnce({version:1,editable:false,payments:{...payments,
    status:'unavailable',groups:[],roots:[]}}).mockRejectedValueOnce(new Error('forbidden'));
  const {rerender}=render(<PaymentPanel caseId="none"/>);
  expect(await screen.findByText(/obtain payer records/i)).toBeInTheDocument();
  rerender(<PaymentPanel caseId="blocked"/>);
  expect(await screen.findByText(/unavailable/i)).toBeInTheDocument();
});
