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

export function DemoScenario(){
 const [points,setPoints]=useState<{snapshot_id:string,proposal_id:string}>();
 useEffect(()=>{const controller=new AbortController();void request('/v1/demo/config',z.object({enabled:z.literal(true),starting_points:z.object({snapshot_id:z.string().regex(/^[0-9a-f]{64}$/),proposal_id:z.string().regex(/^[0-9a-f]{64}$/)}).nullable()}),{signal:controller.signal}).then(result=>{if(result.starting_points)setPoints(result.starting_points);}).catch(()=>{});return()=>controller.abort();},[]);
 if(!points)return null;
 return <aside aria-label="Fictional demo starting points"><p>Fictional local evaluation; leads require investigation.</p><p>Proposal ID: {points.proposal_id}</p><p>Product graph: prescribing NPI 1999999984, raw NDC 00123456789, February 2020.</p></aside>;
}
