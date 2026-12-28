import {render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {request} from '../../api/client';
import {RequestPanel} from './RequestPanel';
vi.mock('../../api/client',()=>({request:vi.fn()}));
const row={request_id:'d',question:'volume',records:'Service dates',purpose:'Compare usage',
  codes:['97530'],owner:'sam',custodian:'payer',start_month:'2022-06',end_month:'2023-02',
  due_date:'2026-02-03',status:'draft',action:'Review',exceptions:[],channel:'ordinary',usable:true};
it('saves an internal draft only on explicit action',async()=>{
  const onSaved=vi.fn();
  vi.mocked(request).mockResolvedValue({version:2});
  render(<RequestPanel requests={[row]} caseId="abc" onSaved={onSaved}/>);
  expect(request).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole('button'));
  expect(onSaved).toHaveBeenCalled();
  expect(await screen.findByText(/draft saved/i)).toBeInTheDocument();
});
it('keeps rejected and blocked requests unsent',async()=>{
  vi.mocked(request).mockRejectedValue(new Error());
  render(<RequestPanel requests={[row,{...row,owner:null,custodian:null,request_id:'b',channel:'restricted',
    usable:false,exceptions:['unknown_owner']}]} caseId="abc"/>);
  await userEvent.click(screen.getByRole('button'));
  expect(await screen.findByText(/refresh/i)).toBeInTheDocument();
  expect(screen.getByText(/unknown owner/i)).toBeInTheDocument();
});
it('shows the empty state',()=>{
  render(<RequestPanel requests={[]}/>);
  expect(screen.getByText(/no drafts/i)).toBeInTheDocument();
});
