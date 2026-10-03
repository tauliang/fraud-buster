import {render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi} from 'vitest';
import {EvidenceRows} from './EvidenceRows';
import {envelope,SNAPSHOT,scope} from '../../test/fixtures';
const props={signalId:'b'.repeat(64),snapshotId:SNAPSHOT,npi:'1234567893',role:'billing',dataset:'hcpcs'};
it('shows original values, normalized flags, locators and explicit bounded jobs',async()=>{
 vi.stubGlobal('fetch',vi.fn(async(url:string)=>Response.json(envelope(url.includes('/preview')?{scope,original:[{TOTAL_PAID:'nan',source_row_id:'row-1'}],normalized:[{flags:'amount_nonfinite',physical_ordinal:'1'}],preview_rows:9,evidence_rows:12,truncated:true,limit:100}:url.endsWith('/result')?{items:[{released_lines:101}],rows:1,bytes:12,truncated:false,limits:{}}:{request_id:'job-1',status:'complete'}))));
 render(<EvidenceRows {...props}/>);await userEvent.click(screen.getByRole('button',{name:'Show source preview'}));
 expect(await screen.findByText('nan')).toBeVisible();expect(screen.getByText('amount_nonfinite')).toBeVisible();
 await userEvent.click(screen.getByRole('button',{name:'View contributing rows'}));await userEvent.click(await screen.findByRole('button',{name:'Refresh query'}));
 expect(await screen.findByText('101')).toBeVisible();
});
it('preserves submission identity after lost acknowledgment without a clean result',async()=>{
 const calls:RequestInit[]=[];let fail=true;
 vi.stubGlobal('fetch',vi.fn(async(_url:string,init:RequestInit)=>{if(init.method==='POST'){calls.push(init);if(fail)throw new TypeError('lost');}return Response.json(envelope({request_id:'job-1',status:'failed'}));}));
 render(<EvidenceRows {...props}/>);await userEvent.click(screen.getByRole('button',{name:'View contributing rows'}));await screen.findByRole('alert');fail=false;
 await userEvent.click(screen.getByRole('button',{name:'Retry query'}));expect(calls[0].body).toBe(calls[1].body);expect(calls[0].headers).toEqual(calls[1].headers);
 await userEvent.click(await screen.findByRole('button',{name:'Refresh query'}));expect(await screen.findByRole('alert')).toHaveTextContent('Query failed');
});
it('offers preview retries and caps neighborhood tables with hidden-edge counts',async()=>{
 let fail=true;
 vi.stubGlobal('fetch',vi.fn(async(url:string)=>{if(url.includes('/preview')&&fail)return Response.json({code:'integrity_failure'},{status:409});return Response.json(envelope(url.includes('/preview')?{scope,original:[],normalized:[],preview_rows:0,evidence_rows:12,truncated:true,limit:100}:url.endsWith('/result')?{items:Array.from({length:510},(_,i)=>({billing_npi:String(i),servicing_npi:String(i+1)})),rows:510,bytes:120,truncated:true,limits:{}}:{request_id:'job-1',status:'partial'}));}));
 render(<EvidenceRows {...props}/>);await userEvent.click(screen.getByRole('button',{name:'Show source preview'}));await screen.findByRole('alert');fail=false;await userEvent.click(screen.getByRole('button',{name:'Retry preview'}));await screen.findByText(/Original publisher fields/);
 await userEvent.click(screen.getByRole('button',{name:'View role co-occurrence'}));await userEvent.click(await screen.findByRole('button',{name:'Refresh query'}));
 expect(await screen.findByText(/hidden edges/)).toBeVisible();expect(screen.getByText(/Partial query result/)).toBeVisible();
});
it('shows queued progress and recovers status failures',async()=>{
 let fail=false;vi.stubGlobal('fetch',vi.fn(async(_url:string,init:RequestInit)=>{if(init.method!=='POST'&&fail)throw new Error('failed');return Response.json(envelope({request_id:'job-1',status:'queued'}));}));
 render(<EvidenceRows {...props}/>);await userEvent.click(screen.getByRole('button',{name:'View contributing rows'}));fail=true;await userEvent.click(await screen.findByRole('button',{name:'Refresh query'}));await screen.findByRole('alert');fail=false;await userEvent.click(screen.getByRole('button',{name:'Refresh query'}));expect(await screen.findByText('Query queued')).toBeVisible();
});
it.each([['View contributing rows','View role co-occurrence'],['View role co-occurrence','View contributing rows']])('does not refresh or relabel old evidence after switching from %s to %s fails',async(first,second)=>{
 let fail=false;const requests:any[]=[];
 vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{if(init.method==='POST'){requests.push(JSON.parse(init.body as string));if(fail)throw new TypeError('lost acknowledgment');return Response.json(envelope({request_id:'job-'+requests.length,status:'complete'}));}return Response.json(envelope(url.endsWith('/result')?{items:[{billing_npi:'1234567893',servicing_npi:'1000000004',released_lines:101}],rows:1,bytes:12,truncated:false,limits:{}}:{request_id:'job-'+requests.length,status:'complete'}));}));
 render(<EvidenceRows {...props}/>);await userEvent.click(screen.getByRole('button',{name:first}));await userEvent.click(await screen.findByRole('button',{name:'Refresh query'}));await screen.findByText(/Complete bounded query result/);fail=true;await userEvent.click(screen.getByRole('button',{name:second}));await screen.findByRole('alert');
 expect(screen.queryByRole('button',{name:'Refresh query'})).toBeNull();expect(screen.queryByText(/Complete bounded query result/)).toBeNull();fail=false;await userEvent.click(screen.getByRole('button',{name:'Retry query'}));await userEvent.click(await screen.findByRole('button',{name:'Refresh query'}));expect(await screen.findByRole('table',{name:second==='View role co-occurrence'?'Provider co-occurrence table':'Contributing rows, first 100 returned rows'})).toBeVisible();expect(requests.at(-1)).toEqual(requests.at(-2));
});
