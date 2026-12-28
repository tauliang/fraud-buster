import {createRef} from 'react';
import {render,screen,act} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {EvidenceRequests,type RequestEditor} from './EvidenceRequests';
import {scope} from '../../test/fixtures';
const record:any={request_id:'request-one',question:'Who adjudicated?',records:'Original records',owner:'records team',due_date:null,created_at:'2026-12-11T00:00:00Z',created_by:'analyst',status:'requested',response_ids:[],outcome_reason:null};
const supplement:any={supplement_id:'a'.repeat(64),title:'Later context',filename:'response.html',media_type:'text/html',publisher:'State source',source_url:'https://example.org',observed_at:'2023-05-01',known_at:'2026-12-11',retrieved_at:'2026-12-11',effective_start:null,effective_end:null,applicability:'Payer state unknown',applicability_scope:{npi:null,provider_role:null,program:null,state:null,service:null,observation_start:null,observation_end:null},conflicts:[],required_scopes:[scope],artifact:{sha256:'b'.repeat(64),bytes:20},qualification:'provisional',attached_by:'analyst'};
it('creates tracked drafts and links selected attached responses without sending',async()=>{
 const onCommand=vi.fn();render(<EvidenceRequests caseId="case-one" requests={[record]} supplements={[supplement]} canEdit disabled={false} scopes={[scope]} onCommand={onCommand}/>);
 expect(screen.getByText(/No request or referral is sent/)).toBeVisible();expect(screen.getByText(/Provisional/)).toBeVisible();
 await userEvent.type(screen.getByLabelText('Request question'),'Which payer?');await userEvent.type(screen.getByLabelText('Requested records'),'Adjudication');await userEvent.type(screen.getByLabelText('Request owner'),'records');await userEvent.click(screen.getByRole('button',{name:'Save request draft'}));
 expect(onCommand).toHaveBeenCalledWith('create_evidence_request',expect.objectContaining({question:'Which payer?',owner:'records'}));
 await userEvent.selectOptions(screen.getByLabelText('Request status for Who adjudicated?'),'received');await userEvent.click(screen.getByLabelText('Link response: Later context'));await userEvent.click(screen.getByRole('button',{name:'Update request'}));
 expect(onCommand).toHaveBeenLastCalledWith('update_evidence_request',expect.objectContaining({status:'received',response_ids:['a'.repeat(64)]}));
 expect(screen.getByRole('button',{name:'Download response.html'})).toBeEnabled();
});
it('labels unavailable records as a remaining evidence gap and keeps readers read only',()=>{
 render(<EvidenceRequests caseId="case-one" requests={[{...record,status:'unavailable',outcome_reason:'Source unavailable'}]} supplements={[]} canEdit={false} disabled={false} scopes={[scope]} onCommand={vi.fn()}/>);
 expect(screen.getByText(/Remaining evidence gap/)).toBeVisible();expect(screen.queryByRole('button')).toBeNull();
});
it('authenticates supplemental downloads',async()=>{
 const fetcher=vi.fn(async()=>new Response('Source response'));vi.stubGlobal('fetch',fetcher);
 render(<EvidenceRequests caseId="case-one" requests={[]} supplements={[supplement]} canEdit={false} disabled={false} scopes={[scope]} onCommand={vi.fn()}/>);
 await userEvent.click(screen.getByRole('button',{name:'Download response.html'}));expect(fetcher).toHaveBeenCalled();
});
it('admits selected bounded bytes and explicit source scope with unknown fields',async()=>{
 const onCommand=vi.fn();render(<EvidenceRequests caseId="case-one" requests={[{...record,status:'received',response_ids:[supplement.supplement_id]}]} supplements={[{...supplement,publisher:null,source_url:null,observed_at:null,known_at:null,conflicts:['Conflicting scope']}]} canEdit disabled={false} scopes={[scope]} onCommand={onCommand}/>);
 const file=new File(['Evidence'], 'evidence.txt',{type:'text/plain'});Object.defineProperty(file,'arrayBuffer',{value:async()=>new TextEncoder().encode('Evidence').buffer});
 await userEvent.upload(screen.getByLabelText('Supplement file'),file);
 await userEvent.type(screen.getByLabelText('Supplement title'),'Context');await userEvent.type(screen.getByLabelText('Source publisher (blank means unknown)'),'Publisher');await userEvent.type(screen.getByLabelText('Source HTTP(S) URL'),'https://example.org/source');
 for(const label of ['Source observed date','First known date','Retrieval date','Effective start','Effective end','Applicable observation start (blank means unknown)','Applicable observation end (blank means unknown)'])await userEvent.type(screen.getByLabelText(label),'2026-12-11');
 for(const [field,value] of Object.entries({npi:'1851726731',provider_role:'provider',program:'Medicaid',state:'NY',service:'T1021'}))await userEvent.type(screen.getByLabelText('Applicable '+field.replaceAll('_',' ')+' (blank means unknown)'),value);
 await userEvent.type(screen.getByLabelText('Applicability and limitations'),'Payer state unknown');await userEvent.type(screen.getByLabelText('Conflicting source fields (one per line)'),'Missing adjudication');
 const sourceScope=screen.getByLabelText([scope.dataset,scope.program,scope.provider_role,scope.cohort].join(' · '));await userEvent.click(sourceScope);await userEvent.click(sourceScope);await userEvent.click(sourceScope);
 await userEvent.click(screen.getByRole('button',{name:'Attach supplemental record'}));
 expect(onCommand).toHaveBeenCalledWith('attach_supplement',expect.objectContaining({filename:'evidence.txt',content_base64:btoa('Evidence'),applicability_scope:expect.objectContaining({npi:'1851726731',state:'NY'})}));
 await userEvent.type(screen.getByLabelText('Owner for Who adjudicated?'),' changed');await userEvent.type(screen.getByLabelText('Due date for Who adjudicated?'),'2027-01-02');await userEvent.type(screen.getByLabelText('Outcome reason for Who adjudicated?'),'Records answer question');
 await userEvent.click(screen.getByLabelText('Link response: Later context'));await userEvent.click(screen.getByLabelText('Link response: Later context'));await userEvent.selectOptions(screen.getByLabelText('Request status for Who adjudicated?'),'resolved');await userEvent.click(screen.getByRole('button',{name:'Update request'}));
 expect(onCommand).toHaveBeenLastCalledWith('update_evidence_request',expect.objectContaining({status:'resolved',outcome_reason:'Records answer question'}));
});
it('rejects empty selected files and preserves upload errors',async()=>{
 render(<EvidenceRequests caseId="case-one" requests={[]} supplements={[]} canEdit disabled={false} scopes={[scope]} onCommand={vi.fn()}/>);
 await userEvent.upload(screen.getByLabelText('Supplement file'),new File([], 'empty.txt'));
 await userEvent.type(screen.getByLabelText('Supplement title'),'Context');await userEvent.type(screen.getByLabelText('Retrieval date'),'2026-12-11');await userEvent.type(screen.getByLabelText('Applicability and limitations'),'Unknown');await userEvent.click(screen.getByLabelText([scope.dataset,scope.program,scope.provider_role,scope.cohort].join(' · ')));
 await userEvent.click(screen.getByRole('button',{name:'Attach supplemental record'}));expect(await screen.findByRole('alert')).toHaveTextContent('nonempty file');
});
it('downloads exact authenticated bytes as inert attachments and revokes the blob',async()=>{
 const bytes=new TextEncoder().encode('<script>active</script>');const sha256=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),n=>n.toString(16).padStart(2,'0')).join('');
 const fetcher=vi.fn(async()=>new Response(bytes));vi.stubGlobal('fetch',fetcher);
 const create=vi.fn((_blob:Blob)=> 'blob:supplement');const revoke=vi.fn();vi.stubGlobal('URL',Object.assign(URL,{createObjectURL:create,revokeObjectURL:revoke}));const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
 const {setToken}=await import('../../api/client');setToken('test-token');
 render(<EvidenceRequests caseId="case-one" requests={[]} supplements={[{...supplement,artifact:{sha256,bytes:bytes.length}}]} canEdit={false} disabled={false} scopes={[scope]} onCommand={vi.fn()}/>);
 await userEvent.click(screen.getByRole('button',{name:'Download response.html'}));await vi.waitFor(()=>expect(revoke).toHaveBeenCalledWith('blob:supplement'));
 expect(fetcher).toHaveBeenCalledWith('/v1/cases/case-one/supplements/'+supplement.supplement_id+'/download',expect.objectContaining({headers:expect.objectContaining({Authorization:'Bearer test-token'})}));expect(create.mock.calls[0][0].type).toBe('application/octet-stream');expect(click).toHaveBeenCalled();setToken('');
});
it.each(['digest','oversized','missing','short','network'])('reports %s download failures and allows retry',async(mode)=>{
 let response:Response;
 if(mode==='missing')response=new Response(null);else response=new Response(mode==='oversized'?'way too large':'bad');
 const fetcher=vi.fn(async()=>{if(mode==='network')throw new Error('unavailable');return response;});vi.stubGlobal('fetch',fetcher);
 render(<EvidenceRequests caseId="case-one" requests={[]} supplements={[{...supplement,artifact:{sha256:'0'.repeat(64),bytes:mode==='short'?9:3}}]} canEdit={false} disabled={false} scopes={[scope]} onCommand={vi.fn()}/>);
 await userEvent.click(screen.getByRole('button',{name:'Download response.html'}));expect(await screen.findByRole('alert')).toBeVisible();expect(screen.getByRole('button',{name:'Download response.html'})).toBeEnabled();
});

it('prefills explicitly, protects existing drafts and never records a suggestion on its own',async()=>{
 const editor=createRef<RequestEditor>();
 const props={editor,caseId:'id',requests:[],supplements:[],disabled:false,scopes:[],onCommand:vi.fn()};
 const {rerender}=render(<EvidenceRequests {...props} canEdit={false}/>);
 const draft={question:'What changed?',records:'Dated submissions'};
 act(()=>editor.current!.prepare(draft));
 rerender(<EvidenceRequests {...props} canEdit/>);
 const question=screen.getByLabelText('Request question');
 expect(question).toHaveValue('');
 act(()=>editor.current!.prepare(draft));
 expect(question).toHaveFocus();
 expect(question).toHaveValue(draft.question);
 expect(screen.getByLabelText('Requested records')).toHaveValue(draft.records);
 await userEvent.clear(question);
 act(()=>editor.current!.prepare({question:'Other',records:'Other'}));
 expect(screen.getByRole('status')).toHaveTextContent(/Finish or clear/);
 expect(screen.getByLabelText('Requested records')).toHaveValue(draft.records);
 expect(props.onCommand).not.toHaveBeenCalled();
});

it.each([
 ['draft',['draft','requested','unavailable']],
 ['requested',['requested','received','unavailable']],
 ['received',['received','resolved','unavailable']],
 ['unavailable',['unavailable','requested']],
 ['resolved',['resolved','requested']],
] as const)('shows valid next steps from %s and allows same-status edits',async(status,choices)=>{
 const item={...record,status,response_ids:['received','resolved'].includes(status)?[supplement.supplement_id]:[]};
 const onCommand=vi.fn();
 render(<EvidenceRequests caseId="case" requests={[item]} supplements={[supplement]} canEdit disabled={false} scopes={[scope]} onCommand={onCommand}/>);
 const select=screen.getByLabelText<HTMLSelectElement>('Request status for Who adjudicated?');
 expect([...select.options].map(o=>o.value)).toEqual(choices);
 const save=screen.getByRole('button',{name:'Update request'});
 expect(save).toBeDisabled();
 await userEvent.type(screen.getByLabelText('Due date for Who adjudicated?'),'2027-01-02');
 await userEvent.click(save);
 expect(onCommand).toHaveBeenCalledWith('update_evidence_request',expect.objectContaining({status,due_date:'2027-01-02'}));
});

it('shows how to get a response before marking the request received',async()=>{
 const props={caseId:'case',requests:[record],canEdit:true,disabled:false,scopes:[scope],onCommand:vi.fn()};
 const {rerender}=render(<EvidenceRequests {...props} supplements={[]}/>);
 await userEvent.selectOptions(screen.getByLabelText('Request status for Who adjudicated?'),'received');
 const save=screen.getByRole('button',{name:'Update request'});
 expect(save).toBeDisabled();
 expect(save).toHaveAccessibleDescription(/Attach a supplemental record/);
 rerender(<EvidenceRequests {...props} supplements={[supplement]}/>);
 expect(save).toHaveAccessibleDescription(/Link at least one response/);
 await userEvent.click(screen.getByLabelText('Link response: Later context'));
 expect(save).toBeEnabled();
 await userEvent.clear(screen.getByLabelText('Owner for Who adjudicated?'));
 expect(save).toBeDisabled();
 expect(save).toHaveAccessibleDescription(/owner/);
});

it('prevents reusing a prior outcome automatically when reopening a resolved request',async()=>{
 const item={...record,status:'resolved',response_ids:[supplement.supplement_id],outcome_reason:'Records complete'};
 const onCommand=vi.fn();
 render(<EvidenceRequests caseId="case" requests={[item]} supplements={[supplement]} canEdit disabled={false} scopes={[scope]} onCommand={onCommand}/>);
 expect(screen.getByText('Outcome: Records complete')).toBeVisible();
 await userEvent.selectOptions(screen.getByLabelText('Request status for Who adjudicated?'),'requested');
 const save=screen.getByRole('button',{name:'Update request'});
 expect(save).toBeDisabled();
 expect(save).toHaveAccessibleDescription(/reopen/);
 await userEvent.type(screen.getByLabelText('Outcome reason for Who adjudicated?'),'Correction received');
 await userEvent.click(save);
 expect(onCommand).toHaveBeenCalledWith('update_evidence_request',expect.objectContaining({status:'requested',outcome_reason:'Correction received'}));
});

it('accepts an explicit reason for unavailability and never submits a no-op',async()=>{
 const item={...record,status:'draft'};
 const onCommand=vi.fn();
 render(<EvidenceRequests caseId="case" requests={[item]} supplements={[supplement]} canEdit disabled={false} scopes={[scope]} onCommand={onCommand}/>);
 const save=screen.getByRole('button',{name:'Update request'});
 await userEvent.click(screen.getByLabelText('Link response: Later context'));
 expect(save).toBeEnabled();
 await userEvent.click(screen.getByLabelText('Link response: Later context'));
 await userEvent.click(save);
 expect(onCommand).not.toHaveBeenCalled();
 await userEvent.selectOptions(screen.getByLabelText('Request status for Who adjudicated?'),'unavailable');
 expect(save).toBeDisabled();
 expect(save).toHaveAccessibleDescription(/unavailable/);
 await userEvent.type(screen.getByLabelText('Outcome reason for Who adjudicated?'),'Source retired');
 await userEvent.click(save);
 expect(onCommand).toHaveBeenCalledWith('update_evidence_request',expect.objectContaining({status:'unavailable',outcome_reason:'Source retired'}));
});

it('preserves prior reasons on edits and detects response changes even with the same count',async()=>{
 const second={...supplement,supplement_id:'c'.repeat(64),title:'Correction'};
 const item={...record,status:'unavailable',outcome_reason:'Source absent',response_ids:[supplement.supplement_id]};
 const onCommand=vi.fn();
 render(<EvidenceRequests caseId="case" requests={[item]} supplements={[supplement,second]} canEdit disabled={false} scopes={[scope]} onCommand={onCommand}/>);
 const save=screen.getByRole('button',{name:'Update request'});
 await userEvent.type(screen.getByLabelText('Outcome reason for Who adjudicated?'),'Source absent');
 expect(save).toBeDisabled();
 await userEvent.clear(screen.getByLabelText('Outcome reason for Who adjudicated?'));
 await userEvent.click(screen.getByLabelText('Link response: Later context'));
 await userEvent.click(screen.getByLabelText('Link response: Correction'));
 await userEvent.click(save);
 expect(onCommand).toHaveBeenCalledWith('update_evidence_request',expect.objectContaining({response_ids:[second.supplement_id]}));
 expect(onCommand.mock.calls[0][1]).not.toHaveProperty('outcome_reason');
 await userEvent.selectOptions(screen.getByLabelText('Request status for Who adjudicated?'),'requested');
 expect(save).toBeEnabled();
});

it('enforces the response limit while letting an analyst replace a linked file',async()=>{
 const files=Array.from({length:101},(_,i)=>({...supplement,supplement_id:i.toString(16).padStart(64,'0'),title:'Document '+i}));
 const item={...record,status:'received',response_ids:files.slice(0,100).map(s=>s.supplement_id)};
 render(<EvidenceRequests caseId="case" requests={[item]} supplements={files} canEdit disabled={false} scopes={[scope]} onCommand={vi.fn()}/>);
 const add=screen.getByLabelText('Link response: Document 100');
 expect(add).toBeDisabled();
 expect(screen.getByText(/up to 100 responses/)).toBeVisible();
 await userEvent.click(screen.getByLabelText('Link response: Document 0'));
 expect(add).toBeEnabled();
});
