import {render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {ExportPanel} from './ExportPanel';
import {envelope} from '../../test/fixtures';
const id='aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa';
it('verifies authenticated bytes, revokes downloads and discloses later edits',async()=>{
 const bytes=new TextEncoder().encode('{"fictional":true}');const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),n=>n.toString(16).padStart(2,'0')).join('');
 vi.stubGlobal('fetch',vi.fn(async(url:string)=>url.endsWith('/download')?new Response(bytes):Response.json(envelope({job_id:id,case_version:1,current_case_version:2,state:url.endsWith('/exports')?'queued':'complete',artifact:{sha256:digest,bytes:bytes.length},error_code:null}))));
 const create=vi.fn(()=> 'blob:synthetic');const revoke=vi.fn();vi.stubGlobal('URL',Object.assign(URL,{createObjectURL:create,revokeObjectURL:revoke}));vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
 render(<ExportPanel caseId={id} caseVersion={1}/>);await userEvent.click(screen.getByRole('button',{name:'Request pinned export'}));await userEvent.click(await screen.findByRole('button',{name:'Refresh export'}));await userEvent.click(await screen.findByRole('button',{name:'Download verified export'}));expect(await screen.findByText('Export verified and downloaded')).toBeVisible();expect(revoke).toHaveBeenCalledWith('blob:synthetic');expect(screen.getByText(/represents an earlier version/)).toBeVisible();
});
it('retains an export version after lost acknowledgment and reports packaging failure',async()=>{
 let fail=true;const bodies:string[]=[];vi.stubGlobal('fetch',vi.fn(async(_url:string,init:RequestInit)=>{if(init.method==='POST'){bodies.push(init.body as string);if(fail)throw new Error('lost');}return Response.json(envelope({job_id:id,case_version:1,state:'failed',artifact:null,error_code:'integrity_failure'}));}));
 const rendered=render(<ExportPanel caseId={id} caseVersion={1}/>);await userEvent.click(screen.getByRole('button',{name:'Request pinned export'}));await screen.findByRole('alert');rendered.rerender(<ExportPanel caseId={id} caseVersion={2}/>);fail=false;await userEvent.click(screen.getByRole('button',{name:'Retry export request'}));expect(bodies).toEqual(['{"expected_version":1}','{"expected_version":1}']);expect(await screen.findByRole('alert')).toHaveTextContent('Export failed');expect(screen.queryByRole('button',{name:'Download verified export'})).toBeNull();
});
it('rejects tampered bytes and recovers status failures',async()=>{
 let fail=true;vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{if(url.endsWith('/download'))return new Response('tampered');if(init.method!=='POST'&&fail)throw new Error('lost');return Response.json(envelope({job_id:id,case_version:1,state:'complete',artifact:{sha256:'0'.repeat(64),bytes:8},error_code:null}));}));
 render(<ExportPanel caseId={id} caseVersion={1}/>);await userEvent.click(screen.getByRole('button',{name:'Request pinned export'}));await userEvent.click(await screen.findByRole('button',{name:'Refresh export'}));await screen.findByRole('alert');fail=false;await userEvent.click(screen.getByRole('button',{name:'Refresh export'}));await userEvent.click(await screen.findByRole('button',{name:'Download verified export'}));expect(await screen.findByRole('alert')).toHaveTextContent('Evidence unavailable');
});
it('verifies and downloads the frozen readable summary with its separate digest',async()=>{
 const bytes=new TextEncoder().encode('<!doctype html><title>Frozen</title>');const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),n=>n.toString(16).padStart(2,'0')).join('');
 const fetcher=vi.fn(async(url:string)=>url.endsWith('/summary')?new Response(bytes):Response.json(envelope({job_id:id,case_version:1,state:'complete',artifact:{sha256:'a'.repeat(64),bytes:42},summary_artifact:{sha256:digest,bytes:bytes.length},error_code:null})));vi.stubGlobal('fetch',fetcher);
 const create=vi.fn(()=> 'blob:summary');const revoke=vi.fn();vi.stubGlobal('URL',Object.assign(URL,{createObjectURL:create,revokeObjectURL:revoke}));const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(function(this:HTMLAnchorElement){expect(this.download).toBe('case-export-'+id+'.html');});
 render(<ExportPanel caseId={id} caseVersion={1}/>);await userEvent.click(screen.getByRole('button',{name:'Request pinned export'}));await userEvent.click(await screen.findByRole('button',{name:'Download verified readable summary'}));expect(await screen.findByText('Readable summary verified and downloaded')).toBeVisible();expect(fetcher).toHaveBeenCalledWith('/v1/exports/'+id+'/summary',expect.anything());expect(revoke).toHaveBeenCalledWith('blob:summary');expect(click).toHaveBeenCalled();
});
it('omits a readable download for a legacy complete JSON packet',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json(envelope({job_id:id,case_version:1,state:'complete',artifact:{sha256:'a'.repeat(64),bytes:42},summary_artifact:null,error_code:null}))));
 render(<ExportPanel caseId={id} caseVersion={1}/>);await userEvent.click(screen.getByRole('button',{name:'Request pinned export'}));expect(await screen.findByRole('button',{name:'Download verified export'})).toBeVisible();expect(screen.queryByRole('button',{name:'Download verified readable summary'})).toBeNull();
});
it.each(['oversize','short','missing','digest'])('rejects %s readable summary bytes before download',async(mode)=>{
 const bytes=new TextEncoder().encode('summary');const fetcher=vi.fn(async(url:string)=>url.endsWith('/summary')?new Response(mode==='missing'?null:bytes):Response.json(envelope({job_id:id,case_version:1,state:'complete',artifact:{sha256:'a'.repeat(64),bytes:42},summary_artifact:{sha256:'0'.repeat(64),bytes:mode==='oversize'?1:mode==='short'?99:bytes.length},error_code:null})));vi.stubGlobal('fetch',fetcher);
 const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});render(<ExportPanel caseId={id} caseVersion={1}/>);await userEvent.click(screen.getByRole('button',{name:'Request pinned export'}));await userEvent.click(await screen.findByRole('button',{name:'Download verified readable summary'}));expect(await screen.findByRole('alert')).toHaveTextContent('Evidence unavailable');expect(click).not.toHaveBeenCalled();
});
