import {fireEvent,render,screen} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import {Brief} from './Brief';

const draft={brief_id:'a'.repeat(64),template:'v1',reason:'disabled',suggestion:null,lines:[
  {heading:'Observation',text:'Counts are incomplete.',evidence_refs:['cite']},
],choices:{template:'Review limits.', records:'Verify the record.'}};
afterEach(()=>vi.unstubAllGlobals());

it('renders citations, compares edits and records only a deliberate review',async()=>{
  const send=vi.fn().mockResolvedValue(Response.json({contract_version:1,request_id:'r',review:{action:'attest'}}));
  vi.stubGlobal('fetch',send);
  render(<Brief data={draft} caseId="case" editable/>);
  expect(screen.getByRole('link')).toHaveAttribute('href','#cite');
  fireEvent.change(screen.getByRole('combobox'),{target:{value:'records'}});
  expect(screen.getByText(/Verify the record/)).toBeVisible();
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:/Attest/}));
  expect(await screen.findByText(/Recorded.*attest/)).toBeVisible();
  expect(JSON.parse(send.mock.calls[0][1].body)).toMatchObject({action:'attest',choice:'records'});
});

it('withholds drafts and reports revocation without retaining an actionable draft',async()=>{
  const {rerender}=render(<Brief data={null} caseId="case" editable/>);
  expect(screen.queryByRole('button')).toBeNull();
  rerender(<Brief data={{...draft,suggestion:'Compare units.'}} caseId="case" editable={false}/>);
  expect(screen.getByText(/Compare units/)).toBeVisible();
  expect(screen.queryByRole('button')).toBeNull();
  vi.stubGlobal('fetch',vi.fn().mockRejectedValue(new Error('private')));
  rerender(<Brief data={draft} caseId="case" editable/>);
  fireEvent.click(screen.getByRole('button',{name:/Reject/}));
  expect(await screen.findByRole('alert')).toBeVisible();
  expect(screen.queryByRole('button')).toBeNull();
});
