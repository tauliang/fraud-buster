import {render,screen,within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect} from 'vitest';
import {Volume,volumeSchema} from './Volume';

const baseline={paid_lines:2,standardized_lines:2,covered_units:8,distinct_service_dates:2,recipients:2};
const data=volumeSchema.parse({
  source_version:'v1',claims_version:'v1',baseline,
  months:Array.from({length:9},(_,i)=>({
    ...baseline,month:new Date(Date.UTC(2022,i+5,1)).toISOString().slice(0,7),
    period:i<6?'baseline':'surge',complete:i!==8,submitted_lines:i<6?2:8,paid_lines:i<6?2:8,
    clinician_count:2,clinician_known_lines:2,clinician_denominator:2,net_paid_cents:i===8?null:16000,
    modified_lines:2,modifier_mix_changed:i===8?null:i===7,
    replacement_chains:0,repeated_submissions:0,distinct_same_day:0,bundled_lines:0,duplicate_check_unknown:0,
    payers:i===8?[]:[{program:'A',payer:'B'}],explanation:i===8?'insufficient_evidence':'line_splitting_supported',
    residual_increase_units:i===8?null:0,linked_expansion_units:i===8?undefined:0,
  })),
  duplicates:[],
  alternatives:[{factor:'staffing',status:'unavailable',linked_lines:0},
    {factor:'software',status:'supported',linked_lines:0,effective_start:'2022-12-01',effective_end:'2023-02-28',
      citation:'private'}],
});

it('compares six months against each surge month and preserves unknown values',async()=>{
  const user=userEvent.setup();
  render(<Volume data={data}/>);
  expect(screen.getByText(/2022-12 · Evidence supports line splitting/)).toBeVisible();
  const rows=within(screen.getByRole('table',{name:/Nine-month/})).getAllByRole('row');
  expect(rows).toHaveLength(10);
  expect(rows[9]).toHaveTextContent('Unavailable');
  expect(screen.getByText(/No matching/)).toBeVisible();
  await user.click(screen.getByText(/Line splitting, modifiers/));
  expect(screen.getByText('Yes')).toBeVisible();
  await user.click(screen.getByText(/Alternative explanations/));
  expect(screen.getByText('unavailable')).toBeVisible();
  expect(screen.getByText(/2022-12-01 – 2023-02-28/)).toBeVisible();
  expect(JSON.stringify(data)).not.toContain('private');
});

it('gives the reviewer a reason and a way to disprove a match',()=>{
  render(<Volume data={{...data,duplicates:[{line_ids:['A','B'],reason:'Same service.',could_disprove:'Check reversals.'}]}}/>);
  expect(screen.getByText(/Possible duplicate payments/)).toBeVisible();
  expect(screen.getByText(/Same service. Check reversals./)).toBeVisible();
});
