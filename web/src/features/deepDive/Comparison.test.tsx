import {render,screen,within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {Comparison,relatedSchema} from './Comparison';

function series(code:string){
  return {code,median:13,pattern:'partial_loss',recovery:code==='97110'?null:'2023-04',
    months:Array.from({length:11},(_,i)=>({month:new Date(Date.UTC(2022,5+i)).toISOString().slice(0,7),
      released_lines:i===9?null:i<6?13:101,identified_lines:i===9?null:i<6?13:1,source_cells:i===9?0:1,
      missing_id_lines:i===9?null:i<6?0:100,invalid_lines:i===9?null:0,follow_up:i>8}))};
}
const pair={episode:'first',series:[series('97530'),series('97110')],comparison:{
  peers:{both_complete:14,both_growth:2,suppressed:false},controls:{
    complete:3,full_surge:2,surge_lines:90,surge_usable:80,incomplete_codes:1,incomplete_surge_missing:3},
    published_codes:6,complete_codes:5}};
const data=relatedSchema.parse({digest:'v1',latest:'v1',linked:null,superseded:false,pairs:[pair],
  provider:{status:'unavailable',cutoff:'2026-12-20',requests:['Ask the payer'],limitations:['Check coverage'],events:[],comparisons:[]}});

it('allows keyboard inspection, changing groups and linking only the frozen edition',async()=>{
  const apply=vi.fn(),user=userEvent.setup();
  render(<Comparison data={data} apply={apply} editable/>);
  await user.click(screen.getByText(/Related codes/));
  expect(screen.getByText('600 of 606')).toBeVisible();
  expect(screen.getByText('2 of 14 grew on both')).toBeVisible();
  await user.click(screen.getByRole('button',{name:'Other codes'}));
  expect(screen.getByText('2 of 14 grew on both')).not.toBeVisible();
  await user.click(screen.getByRole('button',{name:'Other billers'}));
  expect(screen.getByText('2 of 14 grew on both')).toBeVisible();
  screen.getByRole('button',{name:'Inspect Mar 2023'}).focus();
  await user.keyboard('{Enter}');
  expect(within(screen.getByRole('region',{name:'Monthly source check'})).getAllByText(/Unknown usable/)).toHaveLength(2);
  await user.click(screen.getByRole('button',{name:'Link comparison'}));
  expect(apply).toHaveBeenCalledWith('link_pair',{episode:'first',digest:'v1'});
  expect(screen.getByText('Ask the payer')).toBeVisible();
});
it('shows disclosure restrictions, context, dated changes and a second pair',async()=>{
  const next=structuredClone(data);
  next.linked='first';
  next.pairs.push({...next.pairs[0],episode:'second',series:[next.pairs[0].series[0],series('Z0001')]});
  next.pairs[0].comparison.peers={suppressed:true,both_growth:null,both_complete:null};
  next.provider.events=[{event:'Event 1',source:'payer_registry',version:'v1',effective_start:'2020',end_exclusive:null,
    kind:'enrollment',program:'Medicaid',role:'billing',basis:'verified',status:'context',learned_on:'2023',available_on:'2021'}];
  const month={month:'2022-12',lines:140,related_lines:null};
  next.provider.comparisons=[{event:'Event 1',code:'X',before:month,after:month,interpretation:'review',alternatives:['Resubmissions']}];
  render(<Comparison data={next} apply={vi.fn()} editable={false}/>);
  await userEvent.click(screen.getByText(/Related codes/));
  expect(screen.getByText(/Linked to this case/)).toBeVisible();
  expect(screen.getByText(/Comparison withheld/)).toBeVisible();
  expect(screen.getByText(/Resubmissions/)).toBeVisible();
  await userEvent.selectOptions(screen.getByLabelText('Companion code'),'second');
  expect(screen.getByText(/97530 \+ Z0001/)).toBeVisible();
  expect(screen.queryByText('Link comparison')).toBeNull();
});
it('distinguishes no hits and requires deliberate refresh',async()=>{
  const apply=vi.fn();
  const {rerender}=render(<Comparison data={{...data,pairs:[]}} apply={apply} editable/>);
  expect(screen.getByText(/No additional/)).toBeVisible();
  rerender(<Comparison data={{...data,superseded:true,latest:'v2'}} apply={apply} editable/>);
  await userEvent.click(screen.getByText(/Related codes/));
  await userEvent.click(screen.getByText('Review new comparison'));
  expect(apply).toHaveBeenCalledWith('refresh_pair',{latest:'v2'});
});
