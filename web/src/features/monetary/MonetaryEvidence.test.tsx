import {render,screen} from '@testing-library/react';
import {describe,it,expect} from 'vitest';
import {MonetaryEvidence} from './MonetaryEvidence';
describe('monetary evidence',()=>{
 it('keeps absent qualification unavailable without measured zeros',()=>{
  render(<MonetaryEvidence/>);
  expect(screen.getByText(/monetary comparison is not qualified/)).toBeVisible();
  expect(screen.queryByText('0.00')).not.toBeInTheDocument();
  expect(screen.getByText('Policy: unavailable')).toBeVisible();
 });
 it('shows signed diagnostics, exposure, difference and exact policy separately',()=>{
  render(<MonetaryEvidence result={{status:'available',activation:'fixture',reasons:[],source_amount:'115.01',qualified_observed_exposure:'15.01',benchmark_amount:'24.00',benchmark_difference:'-8.99',confirmed_improper_payment:null,policy:{version:'fictional-money-v1',units:'fictional units',payer:'fictional-payer',state:'XX',service_context:'fictional setting',denominator:'approved comparable units',currency:'USD'}}}/>);
  expect(screen.getByText('115.01')).toBeVisible();expect(screen.getByText('-8.99')).toBeVisible();
  expect(screen.getByText('fictional-money-v1')).toBeVisible();expect(screen.getByText(/live use remains blocked/)).toBeVisible();
  expect(screen.getByText('Confirmed improper payment')).toBeVisible();expect(screen.getByText('Not established')).toBeVisible();
 });
 it('never displays numeric fields from a blocked result',()=>{
  render(<MonetaryEvidence result={{status:'blocked',activation:'live',reasons:['denominator_unavailable'],source_amount:'0.00',qualified_observed_exposure:'0.00',benchmark_amount:'0.00',benchmark_difference:'0.00',confirmed_improper_payment:null,policy:{version:'blocked-policy'}}}/>);
  expect(screen.getByText('denominator_unavailable')).toBeVisible();expect(screen.queryByText('0.00')).not.toBeInTheDocument();
 });
});
