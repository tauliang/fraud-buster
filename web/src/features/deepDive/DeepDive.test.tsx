import {ledger} from "../../test/ledger";
import {render,screen,within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {setup} from '../../test/deep';
import {DeepDive} from './DeepDive';
import {envelope} from '../../test/fixtures';

export function fixture(){
 const counts=[74,83,109,50,48,147,569,1065,805];
 return envelope({version:1,restricted:false,reviews:{rounds:[],eligible_lines:[],sources:[],decisions:{},urgent:[],totals:null},handoffs:null,payments:null,volume:null,clinical:null,reports:null,evidence:{requests:[],catalog:[]},today:'2026-12-20',editable:true,investigation:setup,choices:{identifiers:[],volume:[]},source:{classification:'synthetic',release:null,first_affected_month:'2022-12',first_window_end:'2023-02',
 baseline_median:78.5,strict_cutoff:314,minimum_lines:100,scoring_mean:813,mean_over_baseline:813/78.5,
 before:{released_lines:511,identified_lines:511},after:{released_lines:2439,identified_lines:0},
 months:counts.map((n,i)=>({month:new Date(Date.UTC(2022,5+i)).toISOString().slice(0,7),released_lines:n,identified_lines:i<6?n:0,coverage:i<6?1:0,missing_id_lines:i<6?0:n,invalid_lines:0,source_cells:i===5?3:1,over_prior_month:i?n/counts[i-1]:null}))}});
}
it('distinguishes a ratio to the baseline median from growth over November',async()=>{
 const user=userEvent.setup();
 vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(Response.json(fixture())));
 render(<DeepDive caseId="one" version={1}/>);
 expect(await screen.findByText('10.36×')).toBeVisible();
 expect(screen.getByText('3.87×')).toBeVisible();
 expect(screen.getByText('Dec 2022 · 1 source row')).toBeVisible();
 await user.click(screen.getByRole('button',{name:'Source for Nov 2022'}));
 expect(screen.getByText('Nov 2022 · 3 source rows')).toBeVisible();
});
it('retries failed reads, labels the public release and rejects malformed evidence',async()=>{
 const data=fixture() as any;
 data.source.classification='historical'; data.source.release='2026-02-09';
 vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(Response.json({})).mockResolvedValueOnce(Response.json(data)));
 render(<DeepDive caseId="two" version={2}/>);
 await userEvent.click(await screen.findByText('Retry episode'));
 expect(await screen.findByText('HHS Medicaid · 2026-02-09')).toBeVisible();
});
it('retains the form after an unsuccessful command and refreshes on success',async()=>{
 const user=userEvent.setup(), changed=vi.fn();
 vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(Response.json(fixture())).mockResolvedValueOnce(Response.json({code:'stale_version'},{status:412})).mockImplementation(async()=>Response.json(fixture())));
 render(<DeepDive caseId="one" version={1} onChange={changed}/>);
 await user.click(await screen.findByText(/Where did/));
 await user.click(screen.getAllByRole('button',{name:'Save finding'})[0]);
 expect(await screen.findByRole('alert')).toHaveTextContent('Case changed');
 await user.click(screen.getAllByRole('button',{name:'Save finding'})[0]);
 expect(changed).toHaveBeenCalledOnce();
});
it('keeps simulated denominators separate until matching growth evidence is linked',async()=>{
 const data={...fixture(),payments:ledger};
 vi.stubGlobal('fetch',vi.fn().mockImplementation(async()=>Response.json(data)));
 render(<DeepDive caseId="three" version={1}/>);
 expect(await screen.findByText('Simulated payments and reviews')).toBeVisible();
 expect(screen.getByText(/needs growth evidence/)).toBeVisible();
});

const related={
  digest:'v1',latest:'v1',linked:null,superseded:false,pairs:[],
  provider:{status:'unavailable',cutoff:'2026-12-20',requests:[],limitations:[],events:[],comparisons:[]},
};
const reports={recommendation:null,exports:[],followup:[]};
it('moves keyboard focus only to available steps and preserves the case route and unsaved work',async()=>{
  const user=userEvent.setup();
  window.history.replaceState(null,'','/#cases/one');
  const data={...fixture(),related,payments:ledger,clinical:{sample:null,outcomes:[],summary:null},reports};
  vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(Response.json(data)));
  render(<DeepDive caseId="one" version={1}/>);
  const nav=await screen.findByRole('navigation',{name:'97530 investigation steps'});
  expect(nav).toHaveTextContent(/case controls for assignment and closure/);
  expect(screen.getByText(/No additional code/)).toBeVisible();
  const steps=within(nav).getAllByRole('button');
  expect(steps.map(b=>b.textContent)).toEqual([
    'Published lines','Questions','Evidence requests','Payments','Clinical sample','Line review','Drafts and follow-up',
  ]);
  await user.click(screen.getByText(/Where did/));
  const note=screen.getAllByLabelText('Reason and next step')[0];
  await user.clear(note);
  await user.type(note,'Check the source.');
  for(const step of steps){
    step.focus();
    await user.keyboard('{Enter}');
    expect(screen.getByRole('group',{name:step.textContent!})).toHaveFocus();
    expect(step.getAttribute('aria-controls')).toBe(document.activeElement?.id);
  }
  expect(screen.getAllByLabelText('Reason and next step')[0]).toHaveValue('Check the source.');
  expect(window.location.hash).toBe('#cases/one');
  expect(fetch).toHaveBeenCalledTimes(1);
});
it('opens the code comparison and does not advertise unavailable question or report panels',async()=>{
  const data=fixture() as any;
  const months=data.source.months.map((month:object)=>({...month,follow_up:false}));
  const pair={episode:'first',series:['97530','97110'].map(code=>({code,months,median:78.5,pattern:'partial_loss',recovery:null})),
    comparison:{peers:{both_complete:null,both_growth:null,suppressed:true},published_codes:2,complete_codes:2,
      controls:{complete:0,full_surge:0,surge_lines:0,surge_usable:0,incomplete_codes:0,incomplete_surge_missing:0}}};
  vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(Response.json({...data,investigation:null,related:{...related,pairs:[pair]}})));
  render(<DeepDive caseId="one" version={1}/>);
  const nav=await screen.findByRole('navigation',{name:'97530 investigation steps'});
  expect(within(nav).getAllByRole('button').map(b=>b.textContent)).toEqual(['Published lines','Compare codes','Line review']);
  await userEvent.click(within(nav).getByRole('button',{name:'Compare codes'}));
  expect(screen.getByRole('group',{name:'Compare codes'})).toHaveFocus();
  expect(screen.getByRole('region',{name:'Related billing changes'})).toBeVisible();
});
it('exposes only independent review when restricted, even if other data is populated',async()=>{
  const data={...fixture(),restricted:true,related,payments:ledger,reports};
  vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(Response.json(data)));
  render(<DeepDive caseId="one" version={1}/>);
  expect(await screen.findByRole('region',{name:'Independent review'})).toBeVisible();
  expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
  expect(screen.queryByText(/case controls|No additional code|Billing rose|Two questions|Restricted evidence|Simulated payments|Recommendation and exports/)).not.toBeInTheDocument();
  expect(screen.queryByText(/Record a decision/)).not.toBeInTheDocument();
});
