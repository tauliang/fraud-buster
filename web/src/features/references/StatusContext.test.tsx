import {render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {StatusContext} from './StatusContext';
import {SNAPSHOT,scope,envelope} from '../../test/fixtures';
const item={exhibit_id:'c'.repeat(64),snapshot_id:SNAPSHOT,subject:{npi:'1234567893',role:'billing'},month:'2020-02',scope,activity:{released_lines:150,allocation_status:'unallocated_across_reference_dates'},reference_scopes:[{...scope,dataset:'revoked',program:'Medicare',provider_role:'provider'}],evaluation:{outcome:'completed_with_signals',temporal_status:'boundary_ambiguity',program_scope_status:'cross_program_context',history_completeness:'unknown',knowledge_status:'later_observed_reference',candidate:{signal_id:'d'.repeat(64),categories:['boundary_ambiguity']},limitations:['Medicare actions do not establish Medicaid improper payment.']},exhibits:[{kind:'action',scope:{...scope,dataset:'revoked',program:'Medicare',provider_role:'provider'},start:'2020-02-15',end_exclusive:null,temporal_relation:'overlap',semantic_status:'revocation',interpretation_status:'interpreted',source_dates:{observed:'2026-03-02',release:null,extract:null},locator:{source_revision_id:'e'.repeat(64),source_row_id:'f'.repeat(64),row_group:0,row_in_group:0},original:{reason:'Synthetic revocation'}}],total_reference_rows:1,truncated:false,case_attachment_status:'supplemental_context_only'};
function mock(data:unknown,status=200){vi.stubGlobal('fetch',vi.fn(async()=>Response.json(status===200?envelope(data):{code:'integrity_failure'},{status})));}
it('shows program distinction, boundary and observation without monetary claims',async()=>{
 mock({items:[item],qualification_status:'available',next_after:null});render(<StatusContext snapshotId={SNAPSHOT}/>);
 expect(await screen.findByText('Medicare · provider')).toBeVisible();
 expect(screen.getByText('Observed: 2026-03-02')).toBeVisible();
 expect(screen.getByText('Released lines for the month: 150 (unallocated across reference dates).')).toBeVisible();
 expect(screen.getByText(/Context categories: boundary_ambiguity/)).toBeVisible();
 expect(screen.getByText(/supplemental context/i)).toBeVisible();
 await userEvent.click(screen.getByText('Original record and physical locator'));
 expect(screen.getByText(/Synthetic revocation/)).toBeVisible();
});
it('keeps missing and restricted context unavailable',async()=>{
 mock({items:[],qualification_status:'restricted',next_after:null});render(<StatusContext snapshotId={SNAPSHOT} npi="1234567893"/>);
 expect(await screen.findByText(/restricted/)).toBeVisible();expect(screen.queryByText('No signals found')).toBeNull();
 expect(String(vi.mocked(fetch).mock.calls[0][0])).toContain('subject=1234567893');
});
it('retries integrity failure and follows explicit pagination',async()=>{
 mock({},409);render(<StatusContext snapshotId={SNAPSHOT}/>);
 expect(await screen.findByRole('alert')).toHaveTextContent('Evidence unavailable');
 mock({items:[{...item,truncated:true,total_reference_rows:150,evaluation:{...item.evaluation,outcome:'not_evaluable',candidate:null}}],qualification_status:'available',next_after:'b'.repeat(64)});
 await userEvent.click(screen.getByRole('button',{name:'Retry status context'}));
 expect(await screen.findByText(/1 of 150/)).toBeVisible();
 await userEvent.click(screen.getByRole('button',{name:'Next context page'}));
 await waitFor(()=>expect(String(vi.mocked(fetch).mock.calls.at(-1)![0])).toContain('after='));
 await userEvent.click(screen.getByRole('button',{name:'First context page'}));
 await waitFor(()=>expect(String(vi.mocked(fetch).mock.calls.at(-1)![0])).not.toContain('after='));
});
it('retains later-only context and unavailable dates',async()=>{
 mock({items:[{...item,evaluation:{...item.evaluation,candidate:null},exhibits:[{...item.exhibits[0],start:null,source_dates:{observed:'2026-03-02',release:'2026-03-02',extract:'2026-02-14'},temporal_relation:'later_context'}]}],qualification_status:'available',next_after:null});
 render(<StatusContext snapshotId={SNAPSHOT}/>);
 expect(await screen.findByText(/later_context/)).toBeVisible();expect(screen.getByText('Unavailable → open or unavailable')).toBeVisible();
});
