import { expect,it,vi,afterEach } from 'vitest';
import { z } from 'zod';
import { api,request,setToken,APIError } from './client';
import { envelope, scope, SNAPSHOT } from '../test/fixtures';
afterEach(()=>setToken(''));
it('keeps credentials on the same origin and sends verified session requests',async()=>{
 setToken('fictional-signed-token');let observed:RequestInit|undefined;
 vi.stubGlobal('fetch',async(_url:string,init:RequestInit)=>{observed=init;return Response.json(envelope({principal:{sub:'fictional',roles:['reviewer'],data_scopes:[scope]}}));});
 const result=await api.session();expect(result.principal.roles).toEqual(['reviewer']);
 expect(observed?.headers).toHaveProperty('Authorization','Bearer fictional-signed-token');expect(observed?.cache).toBe('no-store');
 await expect(request('https://other.example/v1/signals',z.object({}))).rejects.toMatchObject({status:400});
});
it.each([['stale_version',412,'Case changed; review the latest version'],['forbidden',403,'You do not have access'],['unauthenticated',401,'Sign in again'],['integrity_failure',409,'Evidence unavailable'],['capability_blocked',422,'Analysis blocked'],['capacity_exceeded',429,'service capacity'],['idempotency_conflict',409,'recorded decision'],['invalid_input',400,'Request fields are invalid'],['unexpected',500,'Request could not be completed'],['dependency_unavailable',503,'Service temporarily unavailable']])('maps %s without leaking server details',async(code,status,text)=>{
 vi.stubGlobal('fetch',async()=>Response.json({code,message:'private SQL and password'}, {status:Number(status)}));
 await expect(api.datasets()).rejects.toThrow(String(text));
});
it('clears identity on authentication expiry',async()=>{
 setToken('expired');let expired=false;const listener=()=>{expired=true;};window.addEventListener('fraud-buster-session-expired',listener);
 vi.stubGlobal('fetch',async()=>Response.json({code:'unauthenticated'},{status:401}));
 await expect(api.session()).rejects.toBeInstanceOf(APIError);expect(expired).toBe(true);window.removeEventListener('fraud-buster-session-expired',listener);
});
it('rejects bad JSON, unsupported contracts and unsafe integer counts',async()=>{
 for(const value of [null,{contract_version:2,request_id:'x'},envelope({items:[{revision_id:'invalid'}]})]){
  vi.stubGlobal('fetch',async()=>Response.json(value));await expect(api.datasets()).rejects.toMatchObject({code:'invalid_response'});
 }
 vi.stubGlobal('fetch',async()=>new Response('not JSON'));await expect(api.datasets()).rejects.toMatchObject({code:'invalid_response'});
 vi.stubGlobal('fetch',async()=>new Response('private error',{status:503}));await expect(api.datasets()).rejects.toThrow('Service temporarily unavailable');
});
it('reports a transport failure and leaves cancellation distinct',async()=>{
 vi.stubGlobal('fetch',async()=>{throw new TypeError('connection failed');});await expect(api.datasets()).rejects.toMatchObject({status:503});
 vi.stubGlobal('fetch',async()=>{throw new DOMException('Cancelled','AbortError');});await expect(api.datasets()).rejects.toMatchObject({name:'AbortError'});
});
it('validates snapshot discovery',async()=>{
 vi.stubGlobal('fetch',async()=>Response.json(envelope({items:[{snapshot_id:SNAPSHOT,scope,channel:'pilot',rule_hash:'1'.repeat(64),config_hash:'2'.repeat(64)}]})));
 expect((await api.snapshots()).items[0].snapshot_id).toBe(SNAPSHOT);
});
