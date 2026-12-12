import {fireEvent,render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {CaseWorklist,RelatedCases} from './CaseWorklist';
import {envelope,reviewCase} from '../../test/fixtures';
function fixture(){
 const state={fail:false,empty:false,more:true,urls:[] as string[]};
 vi.stubGlobal('fetch',vi.fn(async(url:string)=>{state.urls.push(url);return state.fail?Response.json({code:'dependency_unavailable'},{status:503}):Response.json(envelope({items:state.empty?[]:[{...reviewCase(),priority:'normal'}],total:state.empty?0:2,next_cursor:state.more?'signed-cursor':null}));}));return state;
}
it('filters assigned work, paginates stably and follows an actual case link',async()=>{
 const s=fixture(),open=vi.fn();render(<CaseWorklist onCaseOpened={open}/>);
 await screen.findByText('2 authorized cases');expect(screen.getByText(/Individual lead provider\/code\/window filters/)).toBeVisible();expect(s.urls[0]).toContain('view=mine');
 await userEvent.click(screen.getByRole('button',{name:'Next case page'}));expect(s.urls.at(-1)).toContain('cursor=signed-cursor');
 await userEvent.click(screen.getByRole('button',{name:'First case page'}));
 await userEvent.selectOptions(screen.getByLabelText('Worklist view'),'unassigned');await userEvent.selectOptions(screen.getByLabelText('Case state'),'closed');await userEvent.selectOptions(screen.getByLabelText('Work priority'),'high');await userEvent.selectOptions(screen.getByLabelText('Case disposition'),'no_issue');
 await userEvent.selectOptions(screen.getByLabelText('Case disposition'),'data_defect');await userEvent.type(screen.getByLabelText('Billing NPI'),'1234567893');await userEvent.type(screen.getByLabelText('HCPCS code'),'A0001');await userEvent.type(screen.getByLabelText('Window end month'),'2018-09');await userEvent.click(screen.getByRole('button',{name:'Apply case filters'}));
 expect(s.urls.at(-1)).toContain('view=unassigned');expect(s.urls.at(-1)).toContain('priority=high');expect(s.urls.at(-1)).toContain('billing_npi=1234567893');expect(s.urls.at(-1)).toContain('disposition=data_defect');
 await userEvent.click(screen.getByRole('link',{name:'Count investigation'}));expect(open).toHaveBeenCalledWith(reviewCase().case_id);
});
it('handles unavailable, empty and awaiting-review work and explicit assignee filters',async()=>{
 const s=fixture();s.fail=true;render(<CaseWorklist/>);await screen.findByRole('alert');s.fail=false;s.empty=true;s.more=false;await userEvent.click(screen.getByRole('button',{name:'Retry worklist'}));await screen.findByText('No authorized cases match these filters.');
 await userEvent.selectOptions(screen.getByLabelText('Worklist view'),'awaiting-review');await userEvent.type(screen.getByLabelText('Case assignee'),'reviewer');await userEvent.click(screen.getByRole('button',{name:'Apply case filters'}));expect(s.urls.at(-1)).toContain('assignee=reviewer');
 await userEvent.selectOptions(screen.getByLabelText('Worklist view'),'');await userEvent.clear(screen.getByLabelText('Case assignee'));await userEvent.click(screen.getByRole('button',{name:'Apply case filters'}));expect(s.urls.at(-1)).not.toContain('view=');
});
it('uses scoped related links for signals and dossiers with retry and pagination',async()=>{
 const s=fixture();s.fail=true;const view=render(<RelatedCases signalId={'a'.repeat(64)}/>);await screen.findByRole('alert');s.fail=false;await userEvent.click(screen.getByRole('button',{name:'Retry related cases'}));await screen.findByRole('link',{name:'Count investigation'});await userEvent.click(screen.getByRole('button',{name:'More related cases'}));expect(s.urls.at(-1)).toContain('cursor=');
 view.unmount();s.empty=true;s.more=false;render(<RelatedCases dossierId={'d'.repeat(64)}/>);await screen.findByText('No related authorized cases.');expect(s.urls.at(-1)).toContain('dossier_id=');
});
it('leaves modified and auxiliary related-case link activation to the browser',async()=>{
 fixture();const opened=vi.fn();render(<RelatedCases signalId={'a'.repeat(64)} onCaseOpened={opened}/>);const link=await screen.findByRole('link',{name:'Count investigation'});
 for(const options of [{ctrlKey:true},{metaKey:true},{shiftKey:true},{altKey:true},{button:1}]){expect(fireEvent.click(link,options)).toBe(true);expect(opened).not.toHaveBeenCalled();}
 expect(link).toHaveAttribute('href','#cases/'+reviewCase().case_id);await userEvent.click(link);expect(opened).toHaveBeenCalledWith(reviewCase().case_id);
});
