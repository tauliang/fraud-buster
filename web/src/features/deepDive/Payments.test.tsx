import {render,screen,within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect} from 'vitest';
import {Payments,paymentsSchema} from './Payments';

const paid = {
  complete:true, submitted_lines:2, distinct_claims:1, paid_lines:1, distinct_service_dates:1,
  covered_units:4, net_paid_cents:8000, reversed_cents:10000, reversed_lines:0, denied_lines:0,
  voided_lines:0, unresolved_lines:0, unmatched_lines:0,
};
const data = paymentsSchema.parse({
  source_version:'v1', as_of:'2025-12-31',
  months:Array.from({length:9},(_,i)=>{
    const record = i===6?paid:{...paid,complete:false,net_paid_cents:null};
    return {...record,month:new Date(Date.UTC(2022,i+5,1)).toISOString().slice(0,7),
      published_lines:i===6?1:null,published_gap:i===6?0:null,
      release_counts:{included:1,filtered:0,withheld:0,unlinked:0},
      payers:[{...record,program:'A',payer:'B',policy_version:i===6?'edition-1':null}]};
  }),
  lines:[
    {line_id:'one',month:'2022-12',status:'paid',submissions:2,units:4,net_paid_cents:8000,
      adjustment_cents:-10000,reason:null,patient_key:'must-be-removed'},
    {line_id:'two',month:'2023-01',status:'unresolved',submissions:1,units:null,net_paid_cents:null,
      adjustment_cents:null,reason:'broken_lineage'},
  ],
});

it('shows offsets already included in the final balance, hiding protected fields',async()=>{
  const user=userEvent.setup();
  render(<Payments data={data}/>);
  expect(screen.getByRole('table',{name:'Payer decisions for 2022-12'})).toHaveTextContent('$80.00');
  await user.click(screen.getByText(/Final line decisions/));
  const row=within(screen.getByRole('table',{name:'Final decisions by line'}));
  expect(row.getByText('-$100.00')).toBeVisible();
  expect(row.getByText('$80.00')).toBeVisible();
  expect(JSON.stringify(data)).not.toContain('must-be-removed');
  await user.selectOptions(screen.getByLabelText('Service month for payments'),'7');
  expect(screen.getByText(/Incomplete feed/)).toBeVisible();
  expect(screen.getByRole('table',{name:'Payer decisions for 2023-01'})).toHaveTextContent('Unavailable');
  expect(screen.getByText('broken lineage')).toBeVisible();
  expect(screen.queryByText('$80.00')).toBeNull();
});
