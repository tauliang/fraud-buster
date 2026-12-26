import {render,screen} from '@testing-library/react';
import {it,expect} from 'vitest';
import {briefSchema,PairedBrief} from './PairedBrief';

const task={question_id:'identifiers',owner:'Owner',status:'draft',custodian:null,payer:null,due_date:null};
const item={code:'97530',identifiers:'unresolved',volume:'unresolved',restored_ids:null,line_change:null,
  possible_duplicates:null,first_change:null};
const pending=briefSchema.parse({classification:'historical',onset:'2022-12',recoveries:['2023-08'],
  questions:['Why?','What?'],conflicting_sources:false,network:{unusable:5315,lines:5363,limitation:'Check records.'},
  request:{delivery:'Unsent draft',codes:['97530','97110'],records:['Request both'],
    first_month:'2022-06',last_month:'2023-08',tasks:[task,{...task,question_id:'volume'}]},
  review:{codes:[item,{...item,code:'97110'}],limitations:['Check counts'],versions:[]}});
it('keeps the historical investigation open with unknown recipients and no send action',()=>{
  render(<PairedBrief data={pending}/>);
  expect(screen.getByText(/5,315 of 5,363/)).toBeVisible();
  expect(screen.getAllByText(/Custodian unknown/)).toHaveLength(2);
  expect(screen.queryByRole('button')).toBeNull();
  expect(screen.getByText(/No approved/)).toBeVisible();
});
it('keeps simulated findings separate, including zero counts and conflicts',()=>{
  const x=structuredClone(pending);
  x.classification='synthetic';
  x.conflicting_sources=true;
  x.recoveries=[];
  Object.assign(x.request.tasks[0],{custodian:'a',payer:'b',due_date:'2027-01-01'});
  x.review.versions=[true,false].map((current,i)=>({version:'v'+(2-i),available_on:'2026-12-20',current}));
  Object.assign(x.review.codes[0],{first_change:{month:'2022-12',stage:'conversion',affected:15},
    restored_ids:15,line_change:0,possible_duplicates:1});
  render(<PairedBrief data={x}/>);
  expect(screen.getByText(/15 restored IDs · Line change 0/)).toBeVisible();
  expect(screen.getByText(/superseded/)).toBeVisible();
  expect(screen.getByText(/Simulation · Unsent draft/)).toBeVisible();
  expect(screen.getByRole('alert')).toBeVisible();
});
