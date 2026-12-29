import {render, screen, within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach, expect, it, vi} from 'vitest';
import {Reports, reportsSchema} from './Reports';
import {envelope} from '../../test/fixtures';

const path='/v1/cases/private-case/deep-dive';
const recommendation={
  action:'seek_records',question_id:'both',owner:'private-owner',
  rationale:'private-rationale',procedure:'private-procedure',
};
const summary={
  classification:'historical', action:'seek_records',questions:{identifiers:'open',volume:'blocked'},
  verified_difference_cents:null,verified_lines:0,unresolved_requests:2,renewed_review:false,
};
const snapshot={digest:'a'.repeat(64),version:3,created_at:'2026-10-23T00:00:00Z',summary};
const latest={digest:'b'.repeat(64),version:6,created_at:'2026-12-20T00:00:00Z',
  summary:{...summary,classification:'synthetic',action:'continue_review',verified_difference_cents:2000,
    verified_lines:1,renewed_review:true,questions:{identifiers:'data_defect',volume:'contested'}}};
const due={days:90,due_at:'2026-12-20T12:00:00Z',cutoff:'2026-12-20T12:00:00Z',
  status:'completed',editions:['claims v1'],corrections:0};
const followup=[{line_id:'private-line',disclosed_at:'2026-09-21T12:00:00Z',checkpoints:[
  due,{...due,days:180,status:'pending',due_at:'2027-03-20T12:00:00Z',cutoff:'2026-12-21T12:00:00Z',
    editions:['claims v2','notes v1','private-edition'],corrections:1},
  {...due,days:null,due_at:null,status:'open',cutoff:'2026-12-21T12:00:00Z',editions:[],corrections:1},
]}];

function mount(changes:object={},editable=true){
  const data=reportsSchema.parse({recommendation:null,followup:[],exports:[],...changes});
  const apply=vi.fn();
  render(<Reports {...{data,path,apply,editable}} version={7}/>);
  return {apply,user:userEvent.setup()};
}

afterEach(()=>vi.unstubAllGlobals());

it('requires a human choice and saves the scoped draft without initiating an export',async()=>{
  const {apply,user}=mount();
  expect(screen.getByText(/Awaiting disclosure/)).toBeVisible();
  expect(screen.queryByText('Create draft export')).toBeNull();
  await user.click(screen.getByText('Save recommendation'));
  expect(apply).not.toHaveBeenCalled();
  await user.selectOptions(screen.getByLabelText('Recommended action'),'seek_records');
  await user.selectOptions(screen.getByLabelText('Recommendation scope'),'both');
  await user.type(screen.getByLabelText('Decision owner'),'Program lead');
  await user.type(screen.getByLabelText('Recommendation rationale'),'Request the missing conversion logs');
  await user.click(screen.getByText('Save recommendation'));
  expect(apply).toHaveBeenCalledExactlyOnceWith('recommend',{
    action:'seek_records',question_id:'both',owner:'Program lead',
    rationale:'Request the missing conversion logs',procedure:'',
  });
});

it('requires procedure and scope for an escalation and keeps it a draft',async()=>{
  const {apply,user}=mount();
  await user.selectOptions(screen.getByLabelText('Recommended action'),'prepare_escalation');
  await user.selectOptions(screen.getByLabelText('Recommendation scope'),'volume');
  expect(screen.getByText(/contrary evidence/)).toBeVisible();
  await user.type(screen.getByLabelText('Decision owner'),'Integrity lead');
  await user.type(screen.getByLabelText('Recommendation rationale'),'Independent review needed');
  await user.click(screen.getByText('Save recommendation'));
  expect(apply).not.toHaveBeenCalled();
  await user.type(screen.getByLabelText('Program procedure'),'Program integrity review');
  await user.click(screen.getByText('Save recommendation'));
  expect(apply).toHaveBeenCalledExactlyOnceWith('recommend',expect.objectContaining({
    action:'prepare_escalation',question_id:'volume',procedure:'Program integrity review',
  }));
});

it('creates a snapshot only from a saved recommendation and shows no invented amount',async()=>{
  const {apply,user}=mount({recommendation,exports:[snapshot]});
  await user.click(screen.getByText('Create draft export'));
  expect(apply).toHaveBeenCalledExactlyOnceWith('export',{});
  const view=within(screen.getByRole('region',{name:'Leadership summary'}));
  expect(view.getByText(/Historical/)).toBeVisible();
  expect(view.getByText('Unavailable')).toBeVisible();
  expect(view.queryByText(/\$/)).toBeNull();
  expect(document.body.textContent).not.toContain('private-');
});

it('keeps dated editions and counts separate and selects the newest summary by version',()=>{
  mount({recommendation,followup,exports:[latest,snapshot]},false);
  expect(screen.queryByText('Save recommendation')).toBeNull();
  expect(screen.queryByText('Create draft export')).toBeNull();
  const view=within(screen.getByRole('region',{name:'Leadership summary'}));
  expect(view.getByText(/Synthetic/)).toBeVisible();
  expect(view.getByText('$20.00')).toBeVisible();
  expect(view.getByText(/renewed review/i)).toBeVisible();
  const day90=screen.getByText('Day 90').closest('tr')!;
  const day180=screen.getByText('Day 180').closest('tr')!;
  expect(day90).toHaveTextContent('claims v1');
  expect(day90).not.toHaveTextContent('claims v2');
  expect(day180).toHaveTextContent('claims v2');
  expect(day180).toHaveTextContent('Pending');
  expect(screen.getByText('Current').closest('tr')).toHaveTextContent('Open');
  expect(document.body.textContent).not.toContain('private-');
  expect(document.body.innerHTML).not.toContain(snapshot.digest);
});

function downloadMocks(){
  const create=vi.fn(()=> 'blob:artifact'),revoke=vi.fn();
  vi.stubGlobal('URL',{createObjectURL:create,revokeObjectURL:revoke});
  const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
  const fetch=vi.fn();
  vi.stubGlobal('fetch',fetch);
  return {fetch,create,revoke,click};
}

it('reauthorizes each selected download and releases blob URLs with fixed filenames',async()=>{
  const {user}=mount({recommendation,exports:[snapshot,latest]});
  const {fetch,revoke,create,click}=downloadMocks();
  fetch.mockImplementation(async()=>Response.json(envelope({artifact:{private:'private-content'}})));
  await user.click(screen.getAllByText('Download summary')[1]);
  expect(fetch).toHaveBeenLastCalledWith(path+'/exports/'+snapshot.digest+'/summary',expect.objectContaining({cache:'no-store'}));
  await user.click(screen.getAllByText('Download record')[0]);
  expect(fetch).toHaveBeenLastCalledWith(path+'/exports/'+latest.digest+'/record',expect.anything());
  expect(click.mock.instances.map(a=>(a as unknown as HTMLAnchorElement).download)).toEqual([
    '97530-leadership-summary.json','97530-investigation-record.json',
  ]);
  expect(create).toHaveBeenCalledTimes(2);
  expect(revoke).toHaveBeenCalledTimes(2);
  expect(document.body.textContent).not.toContain('private-');
});

it('withholds downloads on a failed response and clears the view on revocation',async()=>{
  const {user}=mount({recommendation,exports:[latest]});
  const {fetch,create}=downloadMocks();
  fetch.mockResolvedValueOnce(Response.json(envelope({artifact:null})))
       .mockResolvedValueOnce(Response.json({code:'forbidden',message:'private-identity'},{status:403}));
  await user.click(screen.getByText('Download record'));
  expect(screen.getByRole('alert')).toHaveTextContent(/unavailable/i);
  await user.click(screen.getByText('Download summary'));
  expect(screen.getByRole('alert')).toHaveTextContent(/access/i);
  expect(screen.queryByText('$20.00')).toBeNull();
  expect(create).not.toHaveBeenCalled();
  expect(document.body.textContent).not.toContain('private-');
});

it('preserves signed differences and masks unknown labels, dates and editions',()=>{
  const redacted={
    ...latest,created_at:'private-date',summary:{...latest.summary,
      questions:{identifiers:'private-reference',volume:'billing_error'},verified_difference_cents:-125,
      action:'private-action',renewed_review:false},
  };
  mount({exports:[redacted],followup:[{...followup[0],checkpoints:[
    {...due,status:'due',editions:['claims v2','private-edition']},
  ]}]},false);
  expect(screen.getByText('-$1.25')).toBeVisible();
  expect(screen.getByText('Unverified')).toBeVisible();
  expect(screen.getByText('Billing error')).toBeVisible();
  expect(screen.getByText('claims v2, Restricted edition')).toBeVisible();
  expect(document.body.textContent).not.toContain('private-');
});

it('does not display zero dollars when no line has a completed amount check',()=>{
  mount({exports:[{...snapshot,summary:{...summary,verified_difference_cents:0}}]},false);
  expect(screen.getByText('Unavailable')).toBeVisible();
  expect(screen.queryByText('$0.00')).toBeNull();
});

it('reads the paired public totals from the selected dated snapshot',()=>{
  const paired={results:[{code:'97110',lines:2924,missing:2876}],next_step:'Request dated logs',
    interpretation:'Check volume.',network:'incomplete'};
  mount({exports:[{...snapshot,summary:{...summary,paired}}]});
  expect(screen.getByText(/97110 · 2876 of 2924/)).toBeVisible();
});
