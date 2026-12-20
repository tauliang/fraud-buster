import {render, screen, within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {expect, it, vi} from 'vitest';
import {Evidence, evidenceSchema} from './Evidence';

const draft={
  question_id:'identifiers',program:'Medicaid',custodian:null,payer:null,owner:'analyst',
  service_start:'2022-06-01',service_end:'2023-02-28',records:'Check submission layouts',
  due_date:null,access_basis:null,status:'draft',reason:null,next_step:null,history:[],conflict:false,
};
const volume={...draft,question_id:'volume',records:'Check claim histories'};
const original={evidence_id:'a'.repeat(64),question_id:'identifiers',source_type:'handoff',
  source_version:'v1',available_at:'2023-05-01T00:00:00Z'};
const corrected={...original,evidence_id:'b'.repeat(64),source_version:'v2',available_at:'2024-01-01T00:00:00Z'};
const receipt={...original,version:'v1',supersedes:null,custodian:'source-A',payer:'plan-A',
  effective_start:'2022-06-01',effective_end:'2023-02-28',received_at:'2023-05-03T00:00:00Z',
  outcome:null,source_record:'private-reference',scope:{dataset:'private-dataset'}};
const received={...draft,status:'received',custodian:'source-A',payer:'plan-A',due_date:'2023-05-31',
  access_basis:'Training agreement',history:[receipt]};

async function open(request:object=draft, catalog:object[]=[], editable=true){
  const data=evidenceSchema.parse({requests:[request,volume],catalog});
  const user=userEvent.setup(),apply=vi.fn();
  render(<Evidence data={data} apply={apply} editable={editable}/>);
  await user.click(screen.getByText(/Servicing ID request/));
  return {user,apply,data,form:within(screen.getByRole('form',{name:'Servicing ID request'}))};
}

it('saves an unsent draft and requires external request details',async()=>{
  const {user,apply,form}=await open();
  expect(screen.getByText('Check submission layouts')).toBeVisible();
  expect(screen.getAllByText(/Payer unknown/)[0]).toBeVisible();
  expect(screen.getAllByText(/No approved response/)[0]).toBeVisible();
  await user.click(form.getByText('Save request'));
  expect(apply).toHaveBeenCalledWith('request',{question_id:'identifiers',status:'draft',owner:'analyst'});
  await user.selectOptions(form.getByLabelText('Request status'),'requested');
  await user.click(form.getByText('Save request'));
  expect(apply).toHaveBeenCalledTimes(1);
  await user.type(form.getByLabelText('Custodian alias'),'Source-A');
  await user.type(form.getByLabelText('Due date'),'2026-08-01');
  await user.type(form.getByLabelText('Access basis'),'Case approval');
  await user.click(form.getByText('Save request'));
  expect(apply).toHaveBeenLastCalledWith('request',{question_id:'identifiers',status:'requested',
    owner:'analyst',custodian:'Source-A',due_date:'2026-08-01',access_basis:'Case approval'});
});

it('captures the owner, reason and follow-up for blocked or unavailable evidence',async()=>{
  const {user,apply,form}=await open({...draft,status:'blocked',reason:'Access blocked',next_step:'Review scope'});
  await user.selectOptions(form.getByLabelText('Request status'),'unavailable');
  await user.clear(form.getByLabelText('Responsible analyst'));
  await user.type(form.getByLabelText('Responsible analyst'),'analyst-b');
  await user.click(form.getByText('Save request'));
  expect(apply).toHaveBeenCalledWith('request',{question_id:'identifiers',status:'unavailable',
    owner:'analyst-b',reason:'Access blocked',next_step:'Review scope'});
});

it('links a correction by its approved ID only, omitting other questions and prior receipts',async()=>{
  const claims={...original,question_id:'volume',source_type:'claims',evidence_id:'c'.repeat(64)};
  const {user,apply,data,form}=await open(received,[original,corrected,claims]);
  expect(JSON.stringify(data)).not.toContain('private-');
  const options=form.getByLabelText('Approved evidence');
  expect(within(options).getAllByRole('option')).toHaveLength(2);
  await user.selectOptions(options,corrected.evidence_id);
  await user.click(form.getByText('Save request'));
  expect(apply).toHaveBeenCalledWith('request',{question_id:'identifiers',owner:'analyst',
    access_basis:'Training agreement',due_date:'2023-05-31',custodian:'source-A',
    status:'received',evidence_id:corrected.evidence_id});
  await user.selectOptions(form.getByLabelText('Request status'),'resolved');
  await user.type(form.getByLabelText('Reason'),'All items received');
  await user.click(form.getByText('Save request'));
  expect(apply).toHaveBeenLastCalledWith('request',expect.objectContaining({status:'resolved',reason:'All items received'}));
});

it('retains conflicting versions and blocks resolution until they are reconciled',async()=>{
  const revision={...receipt,...corrected,version:'v2',supersedes:'v1',outcome:'data_defect',payer:null,
    received_at:'2024-01-04T00:00:00Z'};
  const {form}=await open({...received,conflict:true,history:[receipt,revision]});
  expect(screen.getByRole('alert')).toHaveTextContent('disagree');
  expect(screen.getByText(/replaces v1/)).toHaveTextContent('data defect');
  expect(screen.getByText(/Received 2024-01-04/)).toBeVisible();
  expect(form.getByRole('option',{name:'Resolved'})).toBeDisabled();
  expect(form.getByText('Save request')).toBeDisabled();
});

it('shows the recorded status and next step without edit controls to a reader',async()=>{
  const request={...received,status:'unavailable',reason:'Permission pending',next_step:'Review access'};
  render(<Evidence data={evidenceSchema.parse({requests:[request,{...volume,owner:''}],catalog:[corrected]})}
    editable={false} apply={vi.fn()}/>);
  await userEvent.click(screen.getByText(/Servicing ID request/));
  expect(screen.getByText(/Permission pending/)).toHaveTextContent('Review access');
  expect(screen.getByText(/Training agreement/)).toBeVisible();
  expect(screen.queryByText('Save request')).toBeNull();
});

it('reopens a resolved request for another approved receipt',async()=>{
  const {form}=await open({...received,status:'resolved',reason:'Received'},[corrected]);
  expect(form.getByLabelText('Request status')).toHaveValue('received');
  expect(form.getByLabelText('Approved evidence')).toBeRequired();
});

it('requires an access basis to receive an initial response without sending a draft',async()=>{
  const {user,apply,form}=await open(draft,[original]);
  await user.selectOptions(form.getByLabelText('Request status'),'received');
  await user.selectOptions(form.getByLabelText('Approved evidence'),original.evidence_id);
  await user.click(form.getByText('Save request'));
  expect(apply).not.toHaveBeenCalled();
  await user.type(form.getByLabelText('Access basis'),'Training agreement');
  await user.click(form.getByText('Save request'));
  expect(apply).toHaveBeenCalledWith('request',{question_id:'identifiers',owner:'analyst',
    access_basis:'Training agreement',status:'received',evidence_id:original.evidence_id});
  expect(window.localStorage.length).toBe(0);
  expect(window.sessionStorage.length).toBe(0);
});

it('requires a next step before blocking a new draft',async()=>{
  const {user,apply,form}=await open();
  await user.selectOptions(form.getByLabelText('Request status'),'blocked');
  await user.type(form.getByLabelText('Reason'),'Permission pending');
  await user.click(form.getByText('Save request'));
  expect(apply).not.toHaveBeenCalled();
  await user.type(form.getByLabelText('Next step'),'Review scope');
  await user.click(form.getByText('Save request'));
  expect(apply).toHaveBeenCalledWith('request',expect.objectContaining({status:'blocked',next_step:'Review scope'}));
});
