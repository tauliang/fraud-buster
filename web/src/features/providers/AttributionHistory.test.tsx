import {render,screen,within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {episodeSchema,GrowthEpisode} from './GrowthEpisode';
import {AttributionHistory,attributionSchema} from './AttributionHistory';

const months=Array.from({length:9},(_,i)=>({
  month:'2021-0'+(i+1), released_lines:i<6?100:1000,
  identified_lines:i<6?100:0, coverage:i<6?1:0, status:i<6?'full':'none',
  source:{ordinal:i+1,row_group:1,row_in_group:i,cell_count:1,collection_hash:'e'.repeat(64)}
}));
const history=attributionSchema.parse({version:1,pattern:'loss_at_onset',months});
const entry={start_month:'2021-01',end_month:'2021-09',baseline:'100',counts:months.map(m=>m.released_lines),
  calculation:{scoring_ratios:[{display:'10'},{display:'10'},{display:'10'}],
    trigger:{ratio_multiplier:'4',minimum_lines:100}},
  largest_cell_share:1,known_concentration:null,coverage:0,first_row:{physical_ordinal:1,row_group:1,row_in_group:0},
  rows:9,rows_hash:'a'.repeat(64),attribution:history};

it('shows all nine denominator pairs and makes a pinned month reachable from the keyboard',async()=>{
 const user=userEvent.setup();
 const onDraft=vi.fn();
 render(<GrowthEpisode episode={episodeSchema.parse({version:2,windows:[entry]})} id="d" code="A0001" onPrepareRequest={onDraft}/>);
 await user.click(screen.getByText('Growth episode (1 window)'));
 const table=within(screen.getByRole('table',{name:/Servicing ID coverage/}));
 expect(table.getAllByText('Baseline')).toHaveLength(6);
 expect(table.getAllByText('Growth')).toHaveLength(3);
 expect(table.getAllByText('100%')).toHaveLength(6);
 expect(table.getAllByText('0%')).toHaveLength(3);
 expect(screen.getByText(/dated payer submissions/)).toBeVisible();
 expect(screen.getByText(/how many providers/)).toBeVisible();
 await user.tab();
 expect(document.activeElement).toHaveAccessibleName('Source for 2021-01');
 await user.keyboard('{Enter}');
 expect(screen.getByText(/First row at ordinal 1,/)).toBeVisible();
 expect(document.activeElement).toHaveTextContent('2021-01 · 1 source cell');
 expect(screen.getByText('e'.repeat(64))).toBeVisible();
 expect(onDraft).not.toHaveBeenCalled();
 await user.click(screen.getByRole('button',{name:'Prepare records request'}));
 expect(onDraft).toHaveBeenCalledWith(expect.objectContaining({
   question:expect.stringMatching(/A0001.*2021-07/),
   records:expect.stringMatching(/payer submissions/)
 }));
});

it('separates an unobserved month, an empty denominator, partial coverage and zero observed coverage',()=>{
 const rows=history.months.slice();
 rows[0]={month:rows[0].month,status:'missing',source:null,coverage:null,released_lines:null,identified_lines:null};
 rows[1]={...rows[1],status:'unavailable',coverage:null,released_lines:0,identified_lines:0};
 rows[2]={...rows[2],status:'partial',coverage:.1,identified_lines:10};
 rows[3]={...rows[3],status:'partial',coverage:.000001,released_lines:1000000,identified_lines:1};
 rows[4]={...rows[4],status:'partial',coverage:.999999,released_lines:1000000,identified_lines:999999};
 render(<AttributionHistory history={{...history,months:rows,pattern:'incomplete'}} code="B"/>);
 const row=(index:number)=>within(screen.getAllByRole('row')[index+1]);
 expect(row(0).getByText('Missing month')).toBeVisible();
 expect(row(0).queryByText('0%')).toBeNull();
 expect(row(0).queryByRole('button')).toBeNull();
 expect(row(1).getByText('No released lines')).toBeVisible();
 expect(row(2).getByText('10%')).toBeVisible();
 expect(row(2).getByText('10')).toBeVisible();
 expect(row(2).getByText('100')).toBeVisible();
 expect(row(3).getByText('<0.01%')).toBeVisible();
 expect(row(4).getByText('>99.99%')).toBeVisible();
 expect(row(7).getByText('0%')).toBeVisible();
 expect(screen.queryByRole('button',{name:'Prepare records request'})).toBeNull();
});

it.each([
 ['complete',/All released lines/],
 ['mixed',/varies by month/],
 ['persistent_absence',/reporting specification/],
] as const)('labels %s histories and prepares a local suggestion only when requested',async(pattern,description)=>{
 const prepare=vi.fn();
 const rows=history.months.map(row=>pattern==='mixed'?row:{
   ...row,coverage:pattern==='complete'?1:0,identified_lines:pattern==='complete'?row.released_lines:0,
   status:pattern==='complete'?'full' as const:'none' as const
 });
 render(<AttributionHistory history={{version:1,pattern,months:rows}} code="B" onPrepareRequest={prepare}/>);
 expect(screen.getByText(description)).toBeVisible();
 expect(prepare).not.toHaveBeenCalled();
 await userEvent.click(screen.getByRole('button',{name:'Prepare records request'}));
 expect(prepare).toHaveBeenCalledOnce();
});

it('exposes the first locator and full collection digest for a multi-cell month',async()=>{
 const rows=history.months.slice();
 rows[0]={...rows[0],source:{...rows[0].source!,cell_count:2},status:'partial',coverage:.5,identified_lines:50};
 render(<AttributionHistory history={{...history,months:rows,pattern:'mixed'}} code="B"/>);
 await userEvent.click(screen.getByRole('button',{name:'Source for 2021-01'}));
 expect(screen.getByText('2021-01 · 2 source cells')).toBeVisible();
 expect(screen.getByText('e'.repeat(64))).toBeVisible();
});

it('rejects unknown versions, truncated histories and malformed source hashes',()=>{
 expect(attributionSchema.safeParse({...history,version:2}).success).toBe(false);
 expect(attributionSchema.safeParse({...history,months:history.months.slice(1)}).success).toBe(false);
 expect(attributionSchema.safeParse({...history,months:months.map(r=>({...r,source:{...r.source,collection_hash:'bad'}}))}).success).toBe(false);
});

it.each([
 [1,'<0.01%'],[99999,'>99.99%'],
] as const)('keeps the final month summary consistent when IDs cover %i of 100,000 lines',async(identified,label)=>{
 const coverage=identified/100000;
 const rows=history.months.slice();
 rows[8]={...rows[8],status:'partial',coverage,identified_lines:identified,released_lines:100000};
 const window={...entry,coverage,counts:rows.map(row=>row.released_lines),
   attribution:{...history,pattern:'mixed',months:rows}};
 render(<GrowthEpisode episode={episodeSchema.parse({version:2,windows:[window]})} id="partial"/>);
 await userEvent.click(screen.getByText('Growth episode (1 window)'));
 expect(within(screen.getByRole('table',{name:/Servicing ID coverage/})).getByText(label)).toBeVisible();
 expect(screen.getByText('Lines with usable servicing IDs').nextElementSibling).toHaveTextContent(label);
});
