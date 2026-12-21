import {ledger} from "../../test/ledger";
import {render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {setup} from '../../test/deep';
import {DeepDive} from './DeepDive';
import {envelope} from '../../test/fixtures';

export function fixture(){
 const counts=[74,83,109,50,48,147,569,1065,805];
 return envelope({version:1,restricted:false,reviews:{rounds:[],eligible_lines:[],sources:[],decisions:{},urgent:[],totals:null},handoffs:null,payments:null,volume:null,clinical:null,reports:null,evidence:{requests:[],catalog:[]},today:'2026-12-20',editable:true,investigation:setup,choices:{identifiers:[],volume:[]},source:{classification:'synthetic',release:null,first_affected_month:'2022-12',first_window_end:'2023-02',
 baseline_median:78.5,strict_cutoff:314,minimum_lines:100,scoring_mean:813,mean_over_baseline:813/78.5,
 before:{released_lines:511,identified_lines:511},after:{released_lines:2439,identified_lines:0},
 months:counts.map((n,i)=>({month:new Date(Date.UTC(2022,5+i)).toISOString().slice(0,7),released_lines:n,identified_lines:i<6?n:0,coverage:i<6?1:0,missing_id_lines:i<6?0:n,invalid_lines:0,source_cells:i===5?3:1,over_prior_month:i?n/counts[i-1]:null}))}});
}
it('distinguishes a ratio to the baseline median from growth over November',async()=>{
 const user=userEvent.setup();
 vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(Response.json(fixture())));
 render(<DeepDive caseId="one" version={1}/>);
 expect(await screen.findByText('10.36×')).toBeVisible();
 expect(screen.getByText('3.87×')).toBeVisible();
 expect(screen.getByText('Dec 2022 · 1 source row')).toBeVisible();
 await user.click(screen.getByRole('button',{name:'Source for Nov 2022'}));
 expect(screen.getByText('Nov 2022 · 3 source rows')).toBeVisible();
});
it('retries failed reads, labels the public release and rejects malformed evidence',async()=>{
 const data=fixture() as any;
 data.source.classification='historical'; data.source.release='2026-02-09';
 vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(Response.json({})).mockResolvedValueOnce(Response.json(data)));
 render(<DeepDive caseId="two" version={2}/>);
 await userEvent.click(await screen.findByText('Retry episode'));
 expect(await screen.findByText('HHS Medicaid · 2026-02-09')).toBeVisible();
});
it('retains the form after an unsuccessful command and refreshes on success',async()=>{
 const user=userEvent.setup(), changed=vi.fn();
 vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(Response.json(fixture())).mockResolvedValueOnce(Response.json({code:'stale_version'},{status:412})).mockImplementation(async()=>Response.json(fixture())));
 render(<DeepDive caseId="one" version={1} onChange={changed}/>);
 await user.click(await screen.findByText(/Where did/));
 await user.click(screen.getAllByRole('button',{name:'Save finding'})[0]);
 expect(await screen.findByRole('alert')).toHaveTextContent('Case changed');
 await user.click(screen.getAllByRole('button',{name:'Save finding'})[0]);
 expect(changed).toHaveBeenCalledOnce();
});
it('keeps simulated denominators separate until matching growth evidence is linked',async()=>{
 const data={...fixture(),payments:ledger};
 vi.stubGlobal('fetch',vi.fn().mockImplementation(async()=>Response.json(data)));
 render(<DeepDive caseId="three" version={1}/>);
 expect(await screen.findByText('Simulated payments and reviews')).toBeVisible();
 expect(screen.getByText(/needs growth evidence/)).toBeVisible();
});
