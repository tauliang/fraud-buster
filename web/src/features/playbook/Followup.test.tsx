import {cleanup,render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach,expect,it,vi} from 'vitest';
import {authenticatedFetch,request} from '../../api/client';
import {Followup} from './Followup';

vi.mock('../../api/client',()=>({request:vi.fn(),authenticatedFetch:vi.fn()}));
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.resetAllMocks();vi.unstubAllGlobals();});

const base='/v1/cases/test/independent-reviews/two/followup';
const source={
  finding_id:'payer-42',source_record:'ledger-1',authority:'payer',question_id:'q1',
  version:'2',supersedes:'1',outcome:'explained',effective_start:'2020-01-01',
  effective_end:'2020-03-01',available_at:'2022-01-01',classification:'synthetic',
};
const event={...source,actor:'first',received_at:'2022-02-01'};
const item={question_id:'q1',question:'Did billing units change?',outcome:'pending',conflict:false,sources:[]};
const checkpoint={
  status:'pending',days:90,due_at:'2022-03-31',cutoff:'2022-01-01',denominator:1,missing_evidence:1,
  counts:{pending:1,unresolved:0,explained:0,data_defect:0,independently_supported:0},items:[item],
};
const report={
  case_version:7,decision_at:'2021-12-31',timezone:'UTC',can_record:true,classification:null,
  original_opinions:['unresolved','unresolved'],catalog_status:'ready',approved:[{...source,evidence_id:'e1'}],
  current:{...checkpoint,days:null,due_at:null,status:'open'},checkpoints:[checkpoint],
  history:[],audit:{audit_id:'receipt-1',actor:'analyst',action:'view',accessed_at:'2022-01-01'},
};
async function mount(){
  const user=userEvent.setup();
  render(<Followup base={base}/>);
  expect(request).not.toHaveBeenCalled();
  await user.click(screen.getByText('Open evidence follow-up'));
  return user;
}

it('links an approved record by immutable identifier, showing provenance and contradictory evidence',async()=>{
  const current={...report.current,missing_evidence:0,items:[{...item,conflict:true,outcome:'unresolved',sources:[event]}]};
  vi.mocked(request).mockResolvedValueOnce(report).mockResolvedValueOnce({
    ...report,current,history:[event],classification:'synthetic',approved:[],
  });
  const user=await mount();
  expect(screen.getByText('No independent records linked')).toBeInTheDocument();
  expect(screen.getAllByText(/Missing independent evidence/)).toHaveLength(2);
  await user.click(screen.getByText('Link ledger-1 v2'));
  expect(request).toHaveBeenLastCalledWith(base,expect.anything(),{
    method:'POST',body:JSON.stringify({expected_version:7,evidence_id:'e1'}),
  });
  expect(screen.getByRole('alert')).toHaveTextContent('Sources disagree');
  expect(screen.getByText('Synthetic exercise')).toBeInTheDocument();
  expect(screen.getByText('No new records available.')).toBeInTheDocument();
  await user.click(screen.getByText('Evidence history (1)'));
  expect(screen.getByRole('listitem')).toHaveTextContent('replaces v1');
  expect(screen.getByRole('listitem')).toHaveTextContent('Received 2022-02-01 by first');
});

it('clears protected content on a revoked refresh and reports an unavailable approval file',async()=>{
  vi.mocked(request).mockResolvedValueOnce({...report,approved:[],catalog_status:'unavailable'})
    .mockRejectedValueOnce(Error('secret'));
  const user=await mount();
  expect(screen.getByText(/Ask the operator/)).toBeInTheDocument();
  await user.click(screen.getByText('Refresh evidence'));
  expect(screen.getByRole('alert')).toHaveTextContent('Check access');
  expect(screen.queryByText(/receipt-1|secret/)).toBeNull();
});

it('allows an authenticated export without admission rights and clears evidence after access loss',async()=>{
  const create=vi.fn(()=> 'blob:report'),revoke=vi.fn();
  vi.stubGlobal('URL',{createObjectURL:create,revokeObjectURL:revoke});
  const download=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
  vi.mocked(request).mockResolvedValue({...report,classification:'investigator',can_record:false,
    history:[{...event,supersedes:null,classification:'investigator'}]});
  vi.mocked(authenticatedFetch).mockResolvedValueOnce(new Response('{}')).mockRejectedValueOnce(Error('denied'));
  const user=await mount();
  expect(screen.getByText('Investigator evidence')).toBeInTheDocument();
  expect(screen.queryByText('Link ledger-1 v2')).toBeNull();
  await user.click(screen.getByText('Export follow-up JSON'));
  expect(authenticatedFetch).toHaveBeenCalledWith(base+'/export');
  expect(download).toHaveBeenCalledOnce();
  expect(revoke).toHaveBeenCalledWith('blob:report');
  expect(screen.getByRole('status')).toHaveTextContent('exported');
  await user.click(screen.getByText('Export follow-up JSON'));
  expect(screen.getByRole('alert')).toHaveTextContent('Check access');
  expect(screen.queryByText(/Investigator evidence/)).toBeNull();
});
