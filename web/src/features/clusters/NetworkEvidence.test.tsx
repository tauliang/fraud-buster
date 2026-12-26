import {render,screen,fireEvent} from '@testing-library/react';
import {it,expect} from 'vitest';
import {NetworkEvidence,networkSchema} from './NetworkEvidence';

const scope={family:'laboratory',service_month:'2022-03'};
const observed={source_npi:'A',target_npi:'B',source_role:'billing',target_role:'servicing',
  hcpcs:'A0001',service_month:scope.service_month,released_lines:40};
const edges=[observed,{...observed,source_npi:'B'}];
const fact={status:'expired',relationship:'common_control',start:'2020-01-01',end:'2021-03-01',
  known_at:'2021-05-04',publisher:'Test publisher',document_sha256:'f'.repeat(64)};
const first={edge_index:0,weight:.45,source_row_id:'c'.repeat(64),source_count:1,
  source_lines:40,reconciled:true,affiliations:[fact,{...fact,status:'verified_for_month',end:null}]};
const second={edge_index:1,weight:null,source_row_id:null,source_count:0,source_lines:null,
  reconciled:false,affiliations:[]};
const hub={hub:'B',share:1,ties:1,largest_before:10,largest_after:1,remaining_pairs:0};
const change={jaccard:.8,retained:['A','B'],entered:['C'],left:['D']};
const context={program:'Medicaid',source_sha256:'d'.repeat(64),usable_lines:80,total_lines:100,
  blocked:null,prior_month:'2022-02',independent_members:[],hub_test:hub,change,
  affiliations_available:true,connections:[first,second]};
function show(patch:object){
  render(<NetworkEvidence scope={scope} edges={edges} context={networkSchema.parse({...context,...patch})}/>);
}

it('explains a legitimate shared service hub and checks direct evidence by date',()=>{
  show({});
  expect(screen.getByText(/shared service could explain/)).toBeVisible();
  expect(screen.getByText(/Candidate for review/)).toBeVisible();
  expect(screen.getByText(/Joined the group — C.*Left the group — D/)).toBeVisible();
  expect(screen.getByText(/billing A → servicing B .* A0001/)).toBeVisible();
  expect(screen.getByText(/weight 0.45000/)).toBeVisible();
  expect(screen.getByText('expired').parentElement).toHaveTextContent('2020-01-01 to 2021-03-01');
  expect(screen.getByText('verified for month').parentElement).toHaveTextContent('open end');
  const input=screen.getByLabelText('Connection number');
  for (const value of ['0','3','1.5'])fireEvent.change(input,{target:{value}});
  expect(screen.getByText(/Source totals agree/)).toBeVisible();
  fireEvent.change(input,{target:{value:'2'}});
  expect(screen.getByText(/Conflicting or missing/)).toBeVisible();
  expect(screen.getByText(/Self-billing/)).toBeVisible();
  expect(screen.getByText(/No direct documented/)).toBeVisible();
  expect(screen.queryByText('expired')).toBeNull();
});

it('describes a stable group without extending independent corroboration to other members',()=>{
  show({hub_test:{...hub,share:.5,ties:3,largest_after:9,remaining_pairs:8},
    change:{...change,jaccard:1,entered:[],left:[]},independent_members:['A'],
    affiliations_available:false,connections:[{...first,affiliations:[]}]});
  expect(screen.getByText(/these members only — A/)).toBeVisible();
  expect(screen.getByText(/100.0%.*Joined the group — none/)).toBeVisible();
  expect(screen.getByText(/Volume tied across 3/)).toBeVisible();
  expect(screen.getByText(/Verified affiliation records unavailable/)).toBeVisible();
});

it('reports unusable identifiers without inventing a relationship or change',()=>{
  show({connections:[],blocked:'no_usable_servicing_lines',usable_lines:0,change:null,hub_test:null});
  expect(screen.getByRole('status')).toHaveTextContent('no usable servicing lines');
  expect(screen.getAllByText(/Insufficient data/)).toHaveLength(2);
  expect(screen.getByText(/No inspectable connection/)).toBeVisible();
});
