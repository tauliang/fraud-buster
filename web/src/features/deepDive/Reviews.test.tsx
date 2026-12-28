import {render,screen,within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {expect,it,vi} from 'vitest';
import {Reviews,reviewsSchema} from './Reviews';

const material={line_id:'line-A',month:'2022-12',units:4,submissions:2,net_paid_cents:8000,
  adjustment_cents:-10000,allowable_cents:6000,rule_version:'rule-v1',citations:['record','payer'],
  versions:{claims:'v1',growth:'v1',notes:'v1'}};
const empty=reviewsSchema.parse({
  totals:{verified_lines:0,positive_cents:null,negative_cents:null,verified_difference_cents:null,
    pending:1,missing:0,disputed:0,superseded:0},
  rounds:[],eligible_lines:[material],sources:[{question_id:'volume',label:'Notes v1',value:'src'}],
  decisions:{},urgent:[],
});
const pending={round_id:'round',line_id:'line-A',material,can_vote:true,can_adjudicate:false,
  opinions:[],resolutions:[],status:'collecting',disclosed_at:null,difference_cents:null,prior_difference_cents:null};
const vote={slot:1,outcome:'billing_error',rationale:'Checked rule',amount_check:'verified',
  active_seconds:12,citations:['record','payer'],accepted_at:'2026-01-10'};

it('assigns a line and keeps the draft handoff separate from payment verification',async()=>{
  const user=userEvent.setup(),apply=vi.fn();
  render(<Reviews data={empty} apply={apply} editable/>);
  await user.type(screen.getByLabelText('First reviewer'),'r1');
  await user.type(screen.getByLabelText('Second reviewer'),'r2');
  await user.type(screen.getByLabelText('Adjudicator'),'r3');
  await user.click(screen.getByRole('button',{name:'Start independent review'}));
  expect(apply).toHaveBeenCalledWith('review_start',{line_id:'line-A',reviewers:['r1','r2'],adjudicator:'r3'});
  await user.click(screen.getByText('Time-sensitive escalation'));
  await user.selectOptions(screen.getByLabelText('Escalation scope'),'volume');
  await user.type(screen.getByLabelText('Reason for urgency'),'Preserve logs');
  await user.type(screen.getByLabelText('Unresolved items'),'Checks pending');
  await user.click(screen.getByRole('button',{name:'Record urgent handoff'}));
  expect(apply).toHaveBeenCalledWith('review_urgent',{scope:'volume',reason:'Preserve logs',unresolved:'Checks pending'});
});

it('keeps the first opinion private and transmits the confirmed citations',async()=>{
  const user=userEvent.setup(),apply=vi.fn();
  const data=reviewsSchema.parse({...empty,totals:null,rounds:[{...pending,opinions:[vote],ranking:1}]});
  render(<Reviews data={data} apply={apply} editable={false}/>);
  expect(screen.queryByText('Checked rule')).toBeNull();
  expect(screen.queryByText('$20.00')).toBeNull();
  expect(screen.queryByLabelText('Adjudicator')).toBeNull();
  expect(JSON.stringify(data)).not.toContain('ranking');
  await user.click(screen.getByText('Frozen payment and clinical references'));
  expect(screen.getByText('payer')).toBeVisible();
  await user.selectOptions(screen.getByLabelText('Finding on this line'),'billing_error');
  await user.selectOptions(screen.getByLabelText('Amount check'),'verified');
  await user.type(screen.getByLabelText('Active seconds'),'18');
  await user.type(screen.getByLabelText('Review rationale'),'Reviewed the rule');
  await user.click(screen.getByLabelText('I checked the cited records'));
  await user.click(screen.getByRole('button',{name:'Submit first opinion'}));
  expect(apply).toHaveBeenCalledWith('review_vote',{round_id:'round',amount_check:'verified',
    outcome:'billing_error',rationale:'Reviewed the rule',active_seconds:18,citations:['record','payer']});
});

it('discloses both opinions after release and distinguishes superseded and missing determinations',async()=>{
  const user=userEvent.setup(),apply=vi.fn();
  const round={...pending,can_vote:false,can_adjudicate:true,status:'disagreement',disclosed_at:'2026-01-20',
    opinions:[vote,{...vote,slot:2,outcome:'supported_service'}],
    resolutions:[{...vote,slot:3,resolved:false}],material:{...material,allowable_cents:null,rule_version:null}};
  const {rerender}=render(<Reviews data={{...empty,rounds:[round]}} apply={apply} editable={false}/>);
  expect(screen.getByText('Reviewer 2 · supported service')).toBeVisible();
  expect(screen.getByLabelText('Amount check')).toHaveValue('unavailable');
  await user.selectOptions(screen.getByLabelText('Finding on this line'),'missing_evidence');
  await user.type(screen.getByLabelText('Active seconds'),'28');
  await user.type(screen.getByLabelText('Review rationale'),'Check the missing determination');
  await user.click(screen.getByLabelText('I checked the cited records'));
  await user.click(screen.getByLabelText('Resolve disagreement'));
  await user.click(screen.getByRole('button',{name:'Record adjudication'}));
  expect(apply).toHaveBeenCalledWith('review_adjudicate',expect.objectContaining({resolved:true,amount_check:'unavailable'}));
  rerender(<Reviews data={{...empty,rounds:[{...round,status:'superseded',can_adjudicate:false,
    prior_difference_cents:2000}]}} apply={apply} editable/>);
  expect(screen.getByText(/Superseded difference/)).toHaveTextContent('$20.00');
});

it('requires a dated indicator and contrary evidence for a concern on the cited question',async()=>{
  const user=userEvent.setup(),apply=vi.fn();
  const decision={outcome:'investigation_needed',rationale:'Log review',contrary:'Correction recorded',
    indicator:'dated_alteration',indicator_date:'2023-01-02'};
  render(<Reviews data={{...empty,decisions:{volume:decision,identifiers:{...decision,indicator:null}},
    urgent:[{scope:'volume',reason:'Preserve',unresolved:'Records pending',at:'2026-01-10'}]}}
    apply={apply} editable/>);
  expect(screen.getByText(/Urgent handoff/)).toBeVisible();
  await user.click(screen.getByText(/Record a decision/));
  await user.selectOptions(screen.getByLabelText('Question'),'volume');
  await user.selectOptions(screen.getByLabelText('Decision'),'investigation_needed');
  await user.selectOptions(screen.getByLabelText('Current evidence'),'src');
  await user.selectOptions(screen.getByLabelText('Documented conduct'),'dated_alteration');
  await user.type(screen.getByLabelText('Evidence date'),'2023-01-02');
  await user.type(screen.getByLabelText('Supporting findings'),decision.rationale);
  await user.type(screen.getByLabelText('Contrary findings'),decision.contrary);
  await user.click(screen.getByRole('button',{name:'Record decision'}));
  expect(apply).toHaveBeenCalledWith('review_decision',{...decision,question_id:'volume',citation:'src'});
  await user.selectOptions(screen.getByLabelText('Question'),'identifiers');
  expect(within(screen.getByLabelText('Decision')).queryByText('billing error')).toBeNull();
  await user.selectOptions(screen.getByLabelText('Decision'),'missing_evidence');
  await user.click(screen.getByRole('button',{name:'Record decision'}));
  expect(apply).toHaveBeenCalledWith('review_decision',expect.objectContaining({question_id:'identifiers',citation:null}));
});

it('only lets an authorized owner restart the pinned stale line and keeps past votes concealed',async()=>{
  const apply=vi.fn(),user=userEvent.setup();
  const stale={...pending,can_vote:false,status:'stale',opinions:[vote]};
  const data=reviewsSchema.parse({...empty,rounds:[{...stale,can_restart:true}]});
  const {rerender}=render(<Reviews data={data} apply={apply} editable={false}/>);
  expect(screen.queryByLabelText('First reviewer')).toBeNull();
  rerender(<Reviews data={{...empty,rounds:[stale]}} apply={apply} editable/>);
  expect(screen.queryByLabelText('First reviewer')).toBeNull();
  rerender(<Reviews data={data} apply={apply} editable/>);
  expect(screen.queryByLabelText('Examined line')).toBeNull();
  expect(screen.queryByText(vote.rationale)).toBeNull();
  const form=within(screen.getByRole('form',{name:'Restart review of line-A'}));
  await user.type(form.getByLabelText('First reviewer'),'r2');
  await user.type(form.getByLabelText('Second reviewer'),'r3');
  await user.type(form.getByLabelText('Adjudicator'),'r1');
  await user.click(form.getByRole('button',{name:'Restart independent review'}));
  expect(apply).toHaveBeenCalledWith('review_start',{line_id:'line-A',replaces_round_id:'round',reviewers:['r2','r3'],adjudicator:'r1'});
  rerender(<Reviews data={{...empty,rounds:[{...stale,status:'superseded'}]}} apply={apply} editable/>);
  expect(screen.getByText(/ended without disclosure/)).toBeVisible();
  expect(screen.queryByText(vote.rationale)).toBeNull();
});

it('ties a service decision to the selected resolved line and excludes unrelated outcomes',async()=>{
  const apply=vi.fn(),user=userEvent.setup();
  const row={...pending,can_vote:false,status:'resolved',outcome:'billing_error',disclosed_at:'2026-01-20',
    opinions:[vote,{...vote,slot:2}]};
  const data=reviewsSchema.parse({...empty,rounds:[row,{...row,line_id:'line-B',round_id:'B',outcome:'supported_service'}]});
  render(<Reviews data={data} apply={apply} editable/>);
  await user.click(screen.getByText(/Record a decision/));
  await user.selectOptions(screen.getByLabelText('Question'),'volume');
  await user.selectOptions(screen.getByLabelText('Decision'),'billing_error');
  const choice=screen.getByLabelText('Supporting line review');
  expect(within(choice).queryByText(/line-B/)).toBeNull();
  await user.selectOptions(choice,'round');
  await user.selectOptions(screen.getByLabelText('Current evidence'),'src');
  await user.type(screen.getByLabelText('Supporting findings'),'Unit check');
  await user.type(screen.getByLabelText('Contrary findings'),'Care supported');
  await user.click(screen.getByRole('button',{name:'Record decision'}));
  expect(apply).toHaveBeenCalledWith('review_decision',expect.objectContaining({
    review_round_ids:['round'],claim_roots:['line-A'],citation:'src'}));
});
