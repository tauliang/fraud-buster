import {useEffect,useState} from 'react';
import {z} from 'zod';
import {request} from './api/client';
export function DemoSignIn({onToken}:{onToken:(token:string)=>void}){
 const [enabled,setEnabled]=useState(false);const [busy,setBusy]=useState(false);const [error,setError]=useState('');
 useEffect(()=>{const controller=new AbortController();void request('/v1/demo/config',z.object({enabled:z.literal(true),personas:z.tuple([z.literal('analyst'),z.literal('reviewer')])}),{signal:controller.signal}).then(()=>setEnabled(true)).catch(()=>{});return()=>controller.abort();},[]);
 async function select(persona:'analyst'|'reviewer'){
  setBusy(true);setError('');try{const result=await request('/v1/demo/session',z.object({access_token:z.string().min(1),expires_at:z.string()}),{method:'POST',body:JSON.stringify({persona})});onToken(result.access_token);}catch(failure){setError((failure as Error).message);}finally{setBusy(false);}
 }
 if(!enabled)return null;
 return <section aria-label="Fictional demo sign-in"><p>Fictional data for local evaluation. Leads need investigation; they are not findings of fraud.</p>{(['analyst','reviewer'] as const).map(persona=><button type="button" key={persona} disabled={busy} onClick={()=>void select(persona)}>Try fictional {persona}</button>)}{error&&<p role="alert">{error}</p>}</section>;
}
