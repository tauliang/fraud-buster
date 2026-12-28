import {render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {TaskInbox} from './TaskInbox';
import {envelope,reviewCase} from '../../test/fixtures';

const base={case_id:reviewCase().case_id,title:'Unit check',version:3,priority:'high',status:'pending',owner:'Ana'};
const handoff={...base,task_id:'a'.repeat(64),kind:'handoff',reason:'Cover a shift',due_at:'2026-12-22',
  next_step:'Inspect evidence',questions:[{question:'What changed?',due_date:'2026-12-20'}],
  source_version:2,evidence_refs:['b'.repeat(64)]};

it('shows only requested tasks, remembers the case, and submits a versioned response',async()=>{
 const open=vi.fn();
 const fetch=vi.fn().mockResolvedValueOnce(Response.json(envelope({items:[handoff,
   {...base,kind:'line_opinion',question:'line-2',round_id:'R1',title:'Another'},
   {...base,status:'completed',kind:'checkpoint',title:'Closed item',last_action:'resolved'}]})))
   .mockResolvedValueOnce(Response.json(envelope({status:'declined'})))
   .mockResolvedValueOnce(Response.json(envelope({items:[]})));
 vi.stubGlobal('fetch',fetch);
 render(<TaskInbox onCaseOpened={open} currentId={base.case_id}/>);
 expect(fetch).not.toHaveBeenCalled();
 await userEvent.click(screen.getByText('Review tasks'));
 const link=await screen.findByRole('link',{name:'Unit check'});
 expect(link).toHaveAttribute('aria-current','location');
 await userEvent.click(link);expect(open).toHaveBeenCalledWith(base.case_id);
 expect(screen.getByText(/line-2/)).toBeVisible();
 await userEvent.selectOptions(screen.getByLabelText('Task status'),'completed');
 expect(screen.queryByText('Another')).toBeNull();
 await userEvent.selectOptions(screen.getByLabelText('Task status'),'');
 await userEvent.selectOptions(screen.getByLabelText('Task type'),'handoff');
 expect(screen.getByText(/What changed/)).toBeVisible();
 expect(screen.getByRole('button',{name:'Decline'})).toBeDisabled();
 await userEvent.type(screen.getByLabelText('Reason for declining'),'Unavailable');
 await userEvent.click(screen.getByRole('button',{name:'Decline'}));
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({version:3,action:'decline',reason:'Unavailable'});
 expect(await screen.findByText('No matching tasks.')).toBeVisible();
 await userEvent.click(screen.getByText('Review tasks'));
 expect(screen.queryByText('No matching tasks.')).toBeNull();
});

it('lets the analyst retry, accept and acknowledge without editing a decision',async()=>{
 const failure=()=>Response.json({code:'forbidden'},{status:403});
 const fetch=vi.fn().mockResolvedValueOnce(failure())
  .mockResolvedValueOnce(Response.json(envelope({items:[handoff]}))).mockResolvedValueOnce(failure())
  .mockResolvedValueOnce(Response.json(envelope({status:'accepted'})))
  .mockResolvedValueOnce(Response.json(envelope({items:[{...base,kind:'reminder',task_id:'b'.repeat(64),
    question:'Late record',custodian:'Internal team',age_days:3,deadline_state:'overdue',change:'Revision 2',
    dependency:'Claim to decision',next_step:'Check again'}]})))
  .mockResolvedValueOnce(Response.json(envelope({status:'acknowledged'})))
  .mockResolvedValueOnce(Response.json(envelope({items:[]})));
 vi.stubGlobal('fetch',fetch);render(<TaskInbox/>);
 await userEvent.click(screen.getByText('Review tasks'));
 await screen.findByRole('alert');
 await userEvent.click(screen.getByText('Refresh tasks'));
 await userEvent.click(await screen.findByText('Accept'));
 await screen.findByRole('alert');
 await userEvent.click(screen.getByText('Accept'));
 await userEvent.click(await screen.findByText('Acknowledge'));
 expect(await screen.findByText('No matching tasks.')).toBeVisible();
});

it('requires an explicit reassessment reason for changed evidence',async()=>{
 const fetch=vi.fn().mockResolvedValueOnce(Response.json(envelope({items:[{...handoff,kind:'reassessment'}]})))
  .mockResolvedValueOnce(Response.json(envelope({status:'completed'})))
  .mockResolvedValueOnce(Response.json(envelope({items:[]})));
 vi.stubGlobal('fetch',fetch);
 render(<TaskInbox/>);
 await userEvent.click(screen.getByText('Review tasks'));
 const save=await screen.findByText('Record reassessment');
 expect(save).toBeDisabled();
 await userEvent.type(screen.getByLabelText('Verification rationale'),'New evidence checked');
 await userEvent.click(save);
 expect(fetch.mock.calls[1][0]).toContain('/reassess');
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({version:3,reason:'New evidence checked'});
 expect(await screen.findByText('No matching tasks.')).toBeVisible();
});
