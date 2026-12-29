import {render,screen} from '@testing-library/react';
import {it,expect} from 'vitest';
import {EvidencePanel} from './EvidencePanel';

it('opens the cited aggregate without rendering unrestricted payloads', () => {
  const packet = {as_of:'2026-04-01', metrics:{prepared:2,applicable:3,failed:0,unavailable:1},
    gaps:[{kind:'network',reason:'access_denied'}],
    facts:[{id:'ref', kind:'observations', edition:'v1',available_at:'2026-01-01',
      retrieved_at:'2026-04-01', data:{codes:{'97530':{counts:[12,null],units:[1,null]}}}},
      {id:'ref2',kind:'trigger',edition:'v2',available_at:'2026-01-01',
        retrieved_at:'2026-04-01',data:{baseline_median:'78.5'}}]};
  render(<EvidencePanel packet={packet}/>);
  expect(screen.getByText(/network.*access denied/i)).toBeInTheDocument();
  expect(screen.getByText(/78.5/)).toBeInTheDocument();
  expect(screen.getByText(/97530/)).toBeInTheDocument();
  expect(document.querySelectorAll('details')).toHaveLength(2);
});
it('fails closed on a malformed packet', () => {
  render(<EvidencePanel packet={null}/>);
  expect(screen.getByText(/unavailable/i)).toBeInTheDocument();
});
