import { useEffect,useState } from 'react';
import { z } from 'zod';
import { api, request, setToken, type Principal } from './api/client';
import { useResource } from './api/useResource';
import { LeadQueue } from './features/leads/LeadQueue';
function Runs(){
 const [draft,setDraft]=useState('');const [id,setId]=useState('');
 const run=useResource(id,signal=>id?request('/v1/analysis-runs/'+encodeURIComponent(id),z.object({status:z.string(),stage:z.string()}),{signal}):Promise.resolve(null));
 return <section><h1>Runs</h1><form onSubmit={event=>{event.preventDefault();setId(draft);}}><label>Run ID<input value={draft} onChange={event=>setDraft(event.target.value)} required/></label><button>Open run</button></form>{id&&run.loading&&<p role="status">Loading run…</p>}{run.error&&<p role="alert">{run.error.message}</p>}{run.data&&<><p>Status: {run.data.status}</p><p>Stage: {run.data.stage}</p></>}</section>;
}
export function App(){
 const [session,setSession]=useState<Principal>();const [access,setAccess]=useState('');const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [snapshot,setSnapshot]=useState('');const [view,setView]=useState('Leads');
 const releases=useResource(session?.sub??'',signal=>session?api.snapshots(signal):Promise.resolve(null));
 useEffect(()=>{const expire=()=>{setSession(undefined);setAccess('');setSnapshot('');setError('Sign in again to continue');};window.addEventListener('sentry-session-expired',expire);return()=>window.removeEventListener('sentry-session-expired',expire);},[]);
 useEffect(()=>{if(!snapshot&&releases.data?.items.length)setSnapshot(releases.data.items.find(item=>item.channel!=='historical')?.snapshot_id??releases.data.items[0].snapshot_id);},[releases.data,snapshot]);
 async function signIn(value=access){setBusy(true);setError('');setToken(value);try{const verified=await api.session();setSession(verified.principal);setAccess('');}catch(failure){setError((failure as Error).message);setToken('');}finally{setBusy(false);}}
 if(!session)return <main className="login"><h1>Fiscal Sentry</h1><p>Review count-based investigation leads and their source evidence.</p><form onSubmit={event=>{event.preventDefault();void signIn();}}><label>Access token<input type="password" autoComplete="off" value={access} onChange={event=>setAccess(event.target.value)}/></label><button disabled={busy}>Sign in</button><button type="button" disabled={busy} onClick={()=>{setAccess('');setToken('');void signIn('');}}>Use configured local identity</button></form>{error&&<p role="alert">{error}</p>}</main>;
 return <div className="shell"><header><strong>Fiscal Sentry</strong><p>Signed in as {session.sub}</p><button onClick={()=>{setToken('');setSession(undefined);setAccess('');setSnapshot('');}}>Sign out</button></header><nav aria-label="Primary">{['Data health','Leads','Providers','Runs'].map(name=><button key={name} aria-current={view===name?'page':undefined} onClick={()=>setView(name)}>{name}</button>)}</nav>
 <main>{releases.loading&&<p role="status">Loading authorized snapshots…</p>}{releases.error&&<p role="alert">{releases.error.message}<button onClick={releases.retry}>Retry snapshots</button></p>}
 {releases.data&&!releases.data.items.length&&<p>No authorized published snapshots are available</p>}
 {releases.data?.items.length&&<label>Analytical snapshot<select value={snapshot} onChange={event=>setSnapshot(event.target.value)}>{releases.data.items.map(item=><option key={item.snapshot_id} value={item.snapshot_id}>{item.channel} · {item.scope.program} · {item.scope.provider_role} · {item.snapshot_id}</option>)}</select></label>}
 {view==='Runs'?<Runs/>:snapshot&&<>{view==='Providers'&&<p>Select a signal to inspect role-aware provider history.</p>}<LeadQueue key={snapshot+view} snapshotId={snapshot} initialTab={view==='Data health'?'source':'growth'}/></>}</main></div>;
}
