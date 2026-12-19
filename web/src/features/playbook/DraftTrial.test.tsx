import {cleanup, render, screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach, expect, it, vi} from 'vitest';
import {request} from '../../api/client';
import {DraftTrial} from './DraftTrial';

vi.mock('../../api/client',()=>({request:vi.fn()}));
const post=vi.mocked(request);
const sample={arm:'template',focus:'mix',draft_id:'a'.repeat(64),draft:{
 observation:'Verified counts',alternatives:'Other explanations',question:'Changed mix?',request:'Get history',
 citation:{bundle_id:'b'.repeat(64),revision_id:'c'.repeat(64)}}};
const draft={...sample,choices:{mix:sample.draft,units:{...sample.draft,question:"Did the unit change?"}}};
afterEach(()=>{cleanup();vi.resetAllMocks();});
const mount=()=>render(<DraftTrial caseId="case" version={7}/>);
const click=(name:string)=>userEvent.click(screen.getByRole('button',{name}));

it('keeps edits and decisions inside the trial',async()=>{
 post.mockResolvedValueOnce(draft).mockResolvedValueOnce({outcome:'accept'})
     .mockResolvedValueOnce({...draft,arm:'assistant',final_arm:true}).mockResolvedValueOnce({outcome:'discard'});
 mount();
 expect(post).not.toHaveBeenCalled();
 await click('Open drafting exercise');
 expect(await screen.findByText('Verified counts')).toBeVisible();
 await userEvent.selectOptions(screen.getByLabelText('Edit records request'),'units');
 await click('Accept for trial');
 expect(JSON.parse(post.mock.calls[1][2]!.body as string)).toMatchObject({expected_version:7,focus:'units',outcome:'accept'});
 await click('Open next draft');
 expect(await screen.findByText('Assisted draft')).toBeVisible();
 for(const name of ['Unsupported statement','Incorrect citation','Unauthorized disclosure']){
    await userEvent.click(screen.getByLabelText(name));
 }
 expect(screen.getByRole('button',{name:'Accept for trial'})).toBeDisabled();
 await click('Discard draft');
 expect(await screen.findByText(/Exercise complete/)).toBeVisible();
 expect(JSON.parse(post.mock.calls[3][2]!.body as string)).toMatchObject({unsupported:true,citation_error:true,disclosure:true});
});
it('clears the draft on a stale response and leaves the normal workflow alone',async()=>{
 post.mockResolvedValueOnce(draft).mockRejectedValueOnce(new Error('private'));
 mount();
 await click('Open drafting exercise');
 await click('Discard draft');
 expect(await screen.findByRole('alert')).toHaveTextContent(/unavailable/);
 expect(screen.queryByText('Verified counts')).toBeNull();
 expect(screen.queryByText('private')).toBeNull();
});
