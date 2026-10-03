import { renderHook,waitFor } from '@testing-library/react';
import { expect,it } from 'vitest';
import { useResource } from './useResource';
it('does not let late old-snapshot responses replace the selected release',async()=>{
 let resolveOld!:(value:string)=>void;
 const old=new Promise<string>(resolve=>{resolveOld=resolve;});
 const hook=renderHook(({id})=>useResource(id,()=>id==='old'?old:Promise.resolve('new result')),{initialProps:{id:'old'}});
 hook.rerender({id:'new'});await waitFor(()=>expect(hook.result.current.data).toBe('new result'));
 resolveOld('old result');await Promise.resolve();expect(hook.result.current.data).toBe('new result');
});
it('normalizes unexpected rejection without exposing its content',async()=>{
 const hook=renderHook(()=>useResource('key',()=>Promise.reject('private notes')));
 await waitFor(()=>expect(hook.result.current.error?.message).toBe('Response is unavailable'));
});
