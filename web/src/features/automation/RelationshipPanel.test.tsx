import {vi,it,expect} from 'vitest';
import {render,fireEvent,screen} from '@testing-library/react';
import {request} from '../../api/client';
import {RelationshipPanel} from './RelationshipPanel';
vi.mock('../../api/client',()=>({request:vi.fn()}));
it('reports unavailable, no matches and a reviewable suggestion',async()=>{
 const link={case_id:'test',kind:'same provider',reason:'overlapping windows',state:'suggested',
    limitations:['no identity conclusion'],evidence_refs:['x','y'],prior_disposition:'duplicate'};
 const props={caseId:'current',onSaved:vi.fn(),version:4};
 const {rerender}=render(<RelationshipPanel {...props} links={null}/>);
 rerender(<RelationshipPanel {...props} links={{matches:[],limitations:[]}}/>);
 expect(screen.getByText(/No comparable/)).toBeVisible();
 rerender(<RelationshipPanel {...props} links={{matches:[link],limitations:[]}}/>);
 const reason=screen.getByLabelText('Relationship rationale');
 fireEvent.change(reason,{target:{value:'coincidence'}});
 vi.mocked(request).mockRejectedValueOnce(new Error()).mockResolvedValueOnce({decision:'dismiss'});
 fireEvent.click(screen.getByText('confirm'));
 expect(await screen.findByText(/Refresh/)).toBeInTheDocument();
 fireEvent.click(screen.getByText('dismiss'));
 expect(await screen.findByText(/Recorded/)).toBeInTheDocument();
 expect(props.onSaved).toHaveBeenCalled();
});
