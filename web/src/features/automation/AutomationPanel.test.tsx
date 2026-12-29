import {it,vi,expect} from 'vitest';
import {render,screen,fireEvent} from '@testing-library/react';
import {AutomationPanel} from './AutomationPanel';
import {request} from '../../api/client';

vi.mock('../../api/client',()=>({request:vi.fn()}));
it('loads grouped alerts and reopens a corrected case only after acknowledgement',async()=>{
 const onSaved=vi.fn();
 vi.mocked(request).mockResolvedValueOnce({version:3,windows:[{signal_id:'sid',action:'linked',reason:'same period',start_month:'2018-01',end_month:'2018-09'}],packet:{},hypotheses:{},requests:[],links:{},quality:{},brief:{}})
 .mockResolvedValueOnce({case_id:'new'});
 render(<AutomationPanel caseId="sample" version={3} onSaved={onSaved}/>);
 expect(await screen.findByText(/same period/)).toBeInTheDocument();
 fireEvent.change(screen.getByLabelText('Reason for separating this window'),{target:{value:'Independent incident'}});
 fireEvent.click(screen.getByText('Separate alert'));
 expect(await screen.findByText(/Created separate case/)).toBeInTheDocument();
 expect(onSaved).toHaveBeenCalledOnce();
});
it('reports a declined correction',async()=>{
 vi.mocked(request).mockResolvedValueOnce({windows:[{signal_id:'id',action:'linked'}],version:4}).mockRejectedValueOnce(new Error());
 render(<AutomationPanel caseId="two" version={4} onSaved={vi.fn()}/>);
 fireEvent.change(await screen.findByLabelText('Reason for separating this window'),{target:{value:'New evidence'}});
 fireEvent.click(screen.getByText('Separate alert'));
 expect(await screen.findByText(/Refresh the case/)).toBeInTheDocument();
});

it('reconciles historical lines without counting exclusions as losses',async()=>{
 const scoring=(released_lines:number,identified_lines:number)=>({scoring:{released_lines,identified_lines,missing_id_lines:released_lines-identified_lines}});
 vi.mocked(request).mockResolvedValueOnce({version:1,windows:[],packet:{classification:'historical',
  facts:[{kind:'comparison',data:{codes:{'97530':scoring(2439,0),'97110':scoring(2924,48)}}}]}});
 render(<AutomationPanel caseId="history" version={1} onSaved={vi.fn()}/>);
 expect(await screen.findByText('5,315 of 5,363')).toBeVisible();
 expect(screen.getByText('2,924')).toBeVisible();
});
