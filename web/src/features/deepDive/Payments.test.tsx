import {render,screen,within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect} from 'vitest';
import {Payments,paymentsSchema} from './Payments';
import {ledger} from "../../test/ledger";
const data=paymentsSchema.parse(ledger);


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
