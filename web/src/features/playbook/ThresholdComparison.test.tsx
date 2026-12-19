import {act,render,screen,within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {expect,it,vi} from 'vitest';
import {App} from '../../App';
import {envelope,mockApi} from '../../test/fixtures';
import {ThresholdComparison} from './ThresholdComparison';

const count=(baseline:number,candidate:number)=>({baseline,candidate,delta:candidate-baseline});
const report={
 release:'a'.repeat(64),release_date:'2026-02-09',start_month:'2018-01',end_month:'2023-12',
 baseline_version:'4'.repeat(64),candidate_version:'6'.repeat(64),cutoff:6,preliminary_windows_excluded:7378,
 filters:{code:'',start:'',end:'',coverage:'',category:''},
 windows:count(73466,31143),episodes:count(37694,16580),billers:count(16324,8413),
 lost:21167,retained:16474,shortened:300,split:53,split_parts:106,investigation_benefit:'unmeasured',
};
const original=['2021-11','2021-12','2022-01','2022-02','2022-03'].map(month=>({month,reference:'private-'+month}));
const split={parent:'e'.repeat(64),code:'T1234',coverage:'unknown',category:'split',original,
 surviving:[[original[0]],[original[2]],[original[4]]]};
const answer=(data:unknown)=>Response.json(envelope(data));
const button=(name:string)=>screen.getByRole('button',{name});
async function mount(){
 render(<ThresholdComparison/>);
 await userEvent.click(button('Compare thresholds'));
}

it('keeps private inspection in Runs and cancels a pending download at sign out',async()=>{
 const user=userEvent.setup();
 mockApi({});
 const other=globalThis.fetch;
 let gets=0;
 let pending!:(value:Response)=>void;
 let signal:AbortSignal|undefined;
 const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
 vi.stubGlobal('fetch',vi.fn(async(input:string,init?:RequestInit)=>{
   if(!input.startsWith('/v1/threshold-comparison?'))return other(input,init);
   if(++gets===1)return answer({report});
   signal=init?.signal??undefined;
   return new Promise<Response>(resolve=>{pending=resolve;});
 }));
 render(<App/>);
 await user.click(button('Use configured local identity'));
 await user.click(await screen.findByRole('button',{name:'Runs'}));
 expect(gets).toBe(0);
 await user.click(button('Compare thresholds'));
 await user.click(button('Run comparison'));
 const table=within(await screen.findByRole('table',{name:/Review volume/}));
 expect(table.getByRole('row',{name:/Flagged windows/})).toHaveTextContent('73,46631,143');
 expect(table.getByRole('row',{name:/Episodes/})).toHaveTextContent('37,69416,580');
 expect(table.getByRole('row',{name:/Distinct billing IDs/})).toHaveTextContent('16,3248,413');
 expect(screen.getByText(/21,167 lost/)).toHaveTextContent(/16,474 retained.*53 split.*106/);
 expect(screen.getByText(/unmeasured/)).toBeVisible();
 expect(screen.getByText(/7,378 preliminary/)).toBeVisible();
 expect(screen.getByText(report.candidate_version)).toBeInTheDocument();
 await user.click(button('Download aggregate JSON'));
 await user.click(button('Sign out'));
 expect(signal?.aborted).toBe(true);
 await act(async()=>pending(answer({report})));
 expect(click).not.toHaveBeenCalled();
 expect(screen.queryByText(report.candidate_version)).toBeNull();
});

it('anchors filters to the first window and pages original and surviving month references',async()=>{
 const user=userEvent.setup();
 const filters={code:'T1234',start:'2021-11',end:'2022-03',coverage:'unknown',category:'split'};
 const responses=[
   {report:{...report,cutoff:5,candidate_version:'5'.repeat(64),filters,windows:count(55,33),
     episodes:count(11,33),billers:count(11,11),lost:0,retained:0,shortened:0,split:11,split_parts:33}},
   {items:[split],more:true},{items:[{...split,parent:'d'.repeat(64)}],more:false},{items:[split],more:true},
 ];
 const fetch=vi.fn(async(_url:string)=>answer(responses.shift()));
 vi.stubGlobal('fetch',fetch);
 await mount();
 await user.selectOptions(screen.getByLabelText('Candidate cutoff'),'5');
 await user.type(screen.getByLabelText('Exact HCPCS code'),'t1234');
 await user.type(screen.getByLabelText('First month from'),filters.start);
 await user.type(screen.getByLabelText('First month through'),filters.end);
 await user.selectOptions(screen.getByLabelText('ID coverage'),'unknown');
 await user.selectOptions(screen.getByLabelText('Episode change'),'split');
 await user.click(button('Run comparison'));
 const params=new URL(fetch.mock.calls[0][0],'http://localhost').searchParams;
 expect(Object.fromEntries(params)).toEqual({...filters,cutoff:'5'});
 await user.click(button('Inspect episodes'));
 await user.click(await screen.findByText(/T1234.*Split.*Unknown/));
 expect(screen.getByText(split.parent)).toBeVisible();
 expect(screen.getByText(/Surviving run 3/)).toBeVisible();
 expect(screen.getAllByText('private-2022-01')).toHaveLength(2);
 expect(screen.getAllByText('private-2021-12')).toHaveLength(1);
 await user.click(button('Next page'));
 await screen.findByText('d'.repeat(64));
 expect(fetch.mock.calls[2][0]).toContain('page=2');
 expect(button('Next page')).toBeDisabled();
 await user.click(button('Previous page'));
 await screen.findByText(split.parent);
 await user.selectOptions(screen.getByLabelText('Candidate cutoff'),'8');
 expect(screen.queryByText(split.parent)).toBeNull();
 expect(screen.queryByRole('table')).toBeNull();
});

it('downloads a fresh allowlisted aggregate even after inspecting lost and retained examples',async()=>{
 const user=userEvent.setup();
 const fetch=vi.fn(async(url:string)=>url.includes('page=')?answer({items:[
   {...split,category:'lost',surviving:[]},
   {...split,parent:'a'.repeat(64),category:'retained',surviving:[original.slice(1)]},
   {...split,parent:'b'.repeat(64),category:'retained',surviving:[original]},
 ],more:false}):answer({report:{...report,items:[split],billing_npi:'1234567893'},items:[split]}));
 vi.stubGlobal('fetch',fetch);
 const create=vi.fn((_blob:Blob)=>'blob:example'),revoke=vi.fn();
 vi.stubGlobal('URL',Object.assign(URL,{createObjectURL:create,revokeObjectURL:revoke}));
 vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
 await mount();
 await user.click(button('Run comparison'));
 await user.click(button('Inspect episodes'));
 expect(await screen.findByText('No surviving windows.')).toBeInTheDocument();
 expect(screen.getByText(/Retained.*shortened/)).toBeVisible();
 expect(screen.getByText(/Retained.*unchanged/)).toBeVisible();
 await user.click(button('Download aggregate JSON'));
 expect(fetch.mock.calls[2][0]).toEqual(fetch.mock.calls[0][0]);
 expect(revoke).toHaveBeenCalledWith('blob:example');
 const bytes=await create.mock.calls[0][0].text();
 expect(JSON.parse(bytes)).toEqual(report);
 expect(bytes).not.toMatch(/private-|1234567893|reference|parent/);
});

it.each([
 [403,'forbidden',/access|suppressed/],
 [422,'capability_blocked',/disabled/],
 [422,'invalid_input',/invalid/i],
] as const)('clears stale content after %i %s',async(status,code,message)=>{
 let valid=true;
 vi.stubGlobal('fetch',vi.fn(async()=>valid?answer({report}):Response.json({code},{status})));
 await mount();
 await userEvent.click(button('Run comparison'));
 await screen.findByRole('table');
 valid=false;
 await userEvent.click(button('Inspect episodes'));
 expect(await screen.findByRole('alert')).toHaveTextContent(message);
 expect(screen.queryByRole('table')).toBeNull();
 expect(screen.queryByRole('button',{name:/Download/})).toBeNull();
});

it('fails closed for inconsistent totals, a mismatched release or unexpected filter values',async()=>{
 const responses=[
   {...report,split_parts:105}, {...report,filters:{...report.filters,code:'1234567893'}},
   {...report,filters:{...report.filters,code:'Z1234'}},
   report, {...report,release:'f'.repeat(64)},
 ];
 vi.stubGlobal('fetch',vi.fn(async()=>answer({report:responses.shift()})));
 await mount();
 for(let n=0;n<3;n++){
   await userEvent.click(button('Run comparison'));
   expect(await screen.findByRole('alert')).toHaveTextContent(/unavailable/);
 }
 await userEvent.click(button('Run comparison'));
 await screen.findByRole('table');
 await userEvent.click(button('Download aggregate JSON'));
 expect(await screen.findByRole('alert')).toHaveTextContent(/unavailable/);
 expect(screen.queryByRole('table')).toBeNull();
});

it('rejects contradictory inspection evidence without displaying references',async()=>{
 vi.stubGlobal('fetch',vi.fn(async(url:string)=>url.includes('page=')
   ?answer({items:[{...split,category:'retained',surviving:[]}],more:false})
   :answer({report})));
 await mount();
 await userEvent.click(button('Run comparison'));
 await userEvent.click(button('Inspect episodes'));
 expect(await screen.findByRole('alert')).toHaveTextContent(/unavailable/);
 expect(screen.queryByText(split.parent)).toBeNull();
});

it.each([
 [5,46119,24167,11382,13612,85],
 [8,16883,9084,5253,28628,18],
])('shows the %i× replay with the original episode denominator',async(cutoff,windows,episodes,billers,lost,split)=>{
 const retained=37694-lost-split;
 const value={...report,cutoff,candidate_version:String(cutoff).repeat(64),lost,retained,split,split_parts:episodes-retained,
   windows:count(73466,windows),episodes:count(37694,episodes),billers:count(16324,billers)};
 vi.stubGlobal('fetch',vi.fn(async()=>answer({report:value})));
 await mount();
 await userEvent.selectOptions(screen.getByLabelText('Candidate cutoff'),String(cutoff));
 await userEvent.click(button('Run comparison'));
 expect(await screen.findByText(/original episodes,/)).toHaveTextContent(lost.toLocaleString('en-US')+' lost');
 expect(screen.getByText(/original episodes,/)).toHaveTextContent(split+' split');
 expect(screen.getByText(episodes.toLocaleString('en-US'))).toBeVisible();
});
