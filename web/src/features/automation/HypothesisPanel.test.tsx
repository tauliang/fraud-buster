import {render, screen} from '@testing-library/react';
import {it, expect} from 'vitest';
import {HypothesisPanel} from './HypothesisPanel';

it('shows independent explanations, gaps and opposing citations',()=>{
  const check={kind:'conversion',question:'identifiers',code:'97530',month:'2022-12',payer:'Payer 1',
    reason:'Loss at conversion',status:'supported',evidence_refs:['ref'],contrary_refs:['ref2'],
    required:['payer logs'],id:'q'};
  render(<HypothesisPanel hypotheses={{checks:[check,{...check,question:'volume',kind:'staffing',
    reason:'Obtain schedules',id:'q2',payer:null,status:'missing_evidence'}],
    metrics:{executed:1,applicable:2,skipped:1,overrides:0}}}/>);
  expect(screen.getByText(/obtain schedules/i)).toBeInTheDocument();
  expect(screen.getAllByRole('link')[0]).toHaveAttribute('href','#ref');
  expect(screen.getByText(/Payer 1/)).toBeInTheDocument();
});
it('renders no unvalidated result',()=>{
  render(<HypothesisPanel hypotheses={null}/>);
  expect(screen.getByText(/unavailable/i)).toBeInTheDocument();
});
