import {render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {Clinical,clinicalSchema} from './Clinical';

const empty={sample:null,outcomes:[],summary:null};
const sample={
  plan:{sampled_on:'2026-01-15',seed:'demo-97530',per_month:2,high_units:4},
  claims_version:'v1',growth_version:'v1',eligible:2,
  strata:Array.from({length:9},(_,i)=>({
    month:new Date(Date.UTC(2022,5+i,1)).toISOString().slice(0,7),complete:i>0,eligible:i===6?2:0,
    requested:2,drawn:i===6?2:0,shortfall:i===6?0:2,targeted:i===6?2:0,overlap:i===6?2:0,
  })),
  selected:['two','one'].map(line_id=>({line_id,month:'2022-12',random:true,targeted:['high_units']})),
};
const tally={selected:2,examined:2,pending:0,supported:0,unsupported:1,disputed:0,missing:1};
const outcome={
  line_id:'one',source_version:'v1',owner:'Clinical team',next_action:'review_units',
  outcome:'unsupported',care:'supported',units:'contradicted',rule_version:'rule-a',
  citations:['ref-rule-a'],rationale:['Units exceed the rule'],minutes:55,
};

it('freezes the seed and thresholds before examining only a selected alias',async()=>{
  const apply=vi.fn(),user=userEvent.setup();
  const {rerender}=render(<Clinical data={empty} apply={apply}/>);
  expect(screen.queryByRole('button')).toBeNull();
  rerender(<Clinical data={empty} apply={apply} editable/>);
  await user.click(screen.getByRole('button',{name:'Freeze sample'}));
  expect(apply).toHaveBeenCalledWith('sample',{seed:'demo-97530',per_month:2,high_units:4});
  rerender(<Clinical data={{...empty,sample}} apply={apply} editable/>);
  expect(screen.queryByText('Freeze sample')).toBeNull();
  expect(screen.getByLabelText('Sampled line')).toHaveValue('one');
  await user.selectOptions(screen.getByLabelText('Sampled line'),'two');
  await user.click(screen.getByRole('button',{name:'Review sampled line'}));
  expect(apply).toHaveBeenLastCalledWith('assess',{line_id:'two'});
  await user.click(screen.getByText(/Sampling rules/));
  expect(screen.getByRole('table',{name:/strata/})).toHaveTextContent('2022-06 · incomplete');
});

it('separates missing evidence and unsupported units without displaying raw clinical detail',async()=>{
  const data=clinicalSchema.parse({sample,summary:{random:tally,targeted:tally,unique:tally,overlap:2},
    outcomes:[outcome,{...outcome,line_id:'two',outcome:'missing',rule_version:null,care:'unavailable',
      units:'unavailable',citations:[],rationale:['Treatment note unavailable']}]});
  render(<Clinical data={data} editable apply={vi.fn()}/>);
  expect(screen.queryByRole('button',{name:'Review sampled line'})).toBeNull();
  expect(screen.getByText('Care supported · Units contradicted')).toBeVisible();
  expect(screen.getByText('Treatment note unavailable')).toBeVisible();
  expect(screen.getByText(/2 lines belong to both/)).toBeVisible();
  expect(screen.getByText('Distinct lines')).toBeVisible();
  expect(screen.getByText('ref-rule-a')).not.toBeVisible();
  await userEvent.click(screen.getAllByText(/Protected citations/)[0]);
  expect(screen.getByText('ref-rule-a')).toBeVisible();
  expect(JSON.stringify(data)).not.toContain('minutes');
});
