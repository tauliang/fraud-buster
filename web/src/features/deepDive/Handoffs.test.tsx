import {render, screen, within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {expect, it} from 'vitest';
import {Handoffs, handoffTrace} from './Handoffs';

function trace(){
  const months = [74,83,109,50,48,147,569,1065,805].map((lines,i)=>{
    const month = new Date(Date.UTC(2022,5+i)).toISOString().slice(0,7);
    const submission = {lines,usable:lines,missing:0,invalid:0,unmatched:0,withheld:0,
      processed_on:'2023-03-01', record:'private-submission'};
    const converted = {...submission,usable:i>=6?0:lines,missing:i>=6?lines:0,processed_on:'2023-03-02'};
    const contributor = {program:'Program-A',payer:'A',system:'System-Q',submission,conversion:converted,
      publication:{...converted,processed_on:'2023-03-03'},replay:{...submission,processed_on:'2023-03-04'}};
    return {month,released_lines:lines,line_difference:0,publication:converted,contributors:[contributor]};
  });
  return handoffTrace.parse({
    months, classification:'synthetic', mapping_version:'v1', replay_version:'v2', before:{lines:2439,usable:0}, after:{lines:2439,usable:2439},
    line_change:0, restored_ids:2439, residual_lines:2439, monthly_increase:734.5,
    first_loss:{stage:'conversion',from_stage:'submission',month:'2022-12',lost:569,program:'Program-A',payer:'A'},
    comparison:{eligible:3, matching:1, incomplete:2, excluded:4, limitation:null},
    source_record:'private-source',
  });
}

it('shows a full restoration alongside the residual increase and switches service months independently',async()=>{
  render(<Handoffs trace={trace()}/>);
  expect(screen.getByText(/2,439 IDs restored/)).toBeVisible();
  expect(screen.getByText(/2,439 lines remain/)).toBeVisible();
  expect(screen.getByText(/734.5/)).toBeVisible();
  expect(screen.getByText(/569.*submission.*conversion/)).toBeVisible();
  expect(screen.getByText(/1 of 3/)).toHaveTextContent('2 incomplete');
  expect(screen.queryByText(/private-/)).toBeNull();
  expect(screen.getByRole('combobox')).toHaveValue('2022-12');
  const table = screen.getByRole('table');
  expect(within(table).getByText('2023-03-02')).toBeVisible();
  expect(within(table).getAllByText('569').length).toBeGreaterThan(1);
  await userEvent.selectOptions(screen.getByRole('combobox'),'2023-01');
  expect(within(table).getAllByText('1,065').length).toBeGreaterThan(1);
  expect(within(table).queryByText('569')).toBeNull();
});

it('keeps unknown distinct from zero and surfaces unavailable comparisons and replays',()=>{
  const data=trace();
  data.first_loss=null;
  data.classification='historical';
  data.comparison={eligible:0,matching:0,incomplete:1,excluded:2,limitation:'No comparable billers.'};
  data.replay_version=data.after=data.restored_ids=data.line_change=null;
  data.before={lines:null,usable:null};
  data.monthly_increase=data.residual_lines=null;
  const month=data.months[6];
  month.publication=month.line_difference=null;
  month.contributors[0].conversion=null;
  month.contributors[0].submission!.processed_on=null;
  render(<Handoffs trace={data}/>);
  expect(screen.getByText(/earliest loss is unknown/i)).toBeVisible();
  expect(screen.getByText(/No comparable billers/)).toBeVisible();
  expect(screen.getByText(/No replay/)).toBeVisible();
  expect(screen.getByText(/Missing stage/)).toBeVisible();
  expect(within(screen.getByRole('table')).queryByText('Replay')).toBeNull();
  expect(screen.getAllByText(/Unknown/).length).toBeGreaterThan(1);
});

it('marks an upstream gap, a decline in coverage and different contributors',()=>{
  const data=trace();
  data.first_loss!.stage='submission';
  data.first_loss!.from_stage=null;
  data.restored_ids=-1;
  data.months[6].contributors.push({...data.months[6].contributors[0],payer:'B',program:'Program-B'});
  data.months[6].line_difference=-1;
  render(<Handoffs trace={data}/>);
  expect(screen.getByText(/already lacked usable IDs/)).toBeVisible();
  expect(screen.getByText(/1 fewer usable/)).toBeVisible();
  expect(screen.getByText(/Program-B/)).toBeVisible();
  expect(screen.getAllByRole('table')).toHaveLength(2);
});

it('prevents incomplete replays from appearing as zero recovery',()=>{
  const data=trace();
  data.restored_ids=null;
  data.after={lines:null,usable:null};
  render(<Handoffs trace={data}/>);
  expect(screen.getByText(/Replay incomplete/)).toBeVisible();
});

it('keeps the selection on an available service month as evidence changes',()=>{
  const data=trace();
  const view=render(<Handoffs trace={data}/>);
  expect(screen.getByText('Synthetic reporting records')).toBeVisible();
  data.months[6].month='2022-12-revised';
  view.rerender(<Handoffs trace={data}/>);
  expect(screen.getByRole('combobox')).toHaveValue('2022-12-revised');
});
