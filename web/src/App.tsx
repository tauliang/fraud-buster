import {ProviderDossiers} from './features/providers/ProviderDossiers';
import {ClusterWorkspace} from './features/clusters/ClusterWorkspace';
import {DemoSignIn,DemoScenario} from './DemoSignIn';
import { useEffect,useRef,useState } from 'react';
import { z } from 'zod';
import { api, request, setToken, type Principal } from './api/client';
import { useResource } from './api/useResource';
import { CaseWorkspace } from './features/cases/CaseWorkspace';
import {CaseWorklist} from './features/cases/CaseWorklist';
import {caseSchema} from './features/cases/contracts';
import { RelationshipGraph } from './features/providers/RelationshipGraph';
import {LinkReview} from './features/linkage/LinkReview';
import { LeadQueue } from './features/leads/LeadQueue';
import {ThresholdComparison} from './features/playbook/ThresholdComparison';
function Runs(){
 const [draft,setDraft]=useState('');const [id,setId]=useState('');
 const run=useResource(id,signal=>id?request('/v1/analysis-runs/'+encodeURIComponent(id),z.object({status:z.string(),stage:z.string()}),{signal}):Promise.resolve(null));
 return <section><h1>Runs</h1><form onSubmit={event=>{event.preventDefault();setId(draft);}}><label>Run ID<input value={draft} onChange={event=>setDraft(event.target.value)} required/></label><button>Open run</button></form>{id&&run.loading&&<p role="status">Loading run…</p>}{run.error&&<p role="alert">{run.error.message}</p>}{run.data&&<><p>Status: {run.data.status}</p><p>Stage: {run.data.stage}</p></>}
 <ThresholdComparison/>
 </section>;
}
export function App(){
 const [session,setSession]=useState<Principal & {actualDataDemo:boolean}>();
 const [worklistRevision,setWorklistRevision]=useState(0);
 const [access,setAccess]=useState('');const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [snapshot,setSnapshot]=useState('');const [view,setView]=useState('Leads');
 const [caseId,setCaseId]=useState('');const [caseDraft,setCaseDraft]=useState('');const [creationError,setCreationError]=useState('');const [creating,setCreating]=useState(false);const pendingCreation=useRef<{key:string,body:string}|undefined>(undefined);const epoch=useRef(0);
 function openCase(id:string){setCaseId(id);setView('Cases');window.location.hash='cases/'+id;}
 useEffect(()=>{if(!session)return;const follow=()=>{const match=/^#cases\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i.exec(window.location.hash);if(match){setCaseId(match[1]);setView('Cases');}};follow();window.addEventListener('hashchange',follow);return()=>window.removeEventListener('hashchange',follow);},[session]);
 const releases=useResource(session?.sub??'',signal=>session?api.snapshots(signal):Promise.resolve(null));
 useEffect(()=>{const expire=()=>{epoch.current++;setBusy(false);setCreating(false);setCaseId('');setCaseDraft('');setView('Leads');setCreationError('');pendingCreation.current=undefined;setSession(undefined);setAccess('');setSnapshot('');setError('Sign in again to continue');};window.addEventListener('fraud-scout-session-expired',expire);return()=>window.removeEventListener('fraud-scout-session-expired',expire);},[]);
 useEffect(()=>{if(!snapshot&&releases.data?.items.length)setSnapshot(releases.data.items.find(item=>item.channel!=='historical')?.snapshot_id??releases.data.items[0].snapshot_id);},[releases.data,snapshot]);
 async function signIn(value=access,provenance?:'actual_public_hhs'){
  const attempt=++epoch.current;
  setBusy(true);setError('');setToken(value);
  try{
   const verified=await api.session();
   if(attempt!==epoch.current)return;
   const actualDataDemo=provenance==='actual_public_hhs';
   setSession({...verified.principal,actualDataDemo});
   setAccess('');
   setView(actualDataDemo?'Cases':'Leads');
  }catch(failure){
   if(attempt===epoch.current){setError((failure as Error).message);setToken('');}
  }finally{if(attempt===epoch.current)setBusy(false);}
 }
 async function createCase(signalId?:string){if(creating)return;const attempt=epoch.current;if(!pendingCreation.current&&signalId)pendingCreation.current={key:crypto.randomUUID(),body:JSON.stringify({signal_ids:[signalId],title:'Count investigation'})};setCreating(true);setCreationError('');try{const result=await request('/v1/cases',caseSchema,{method:'POST',headers:{'Idempotency-Key':pendingCreation.current!.key},body:pendingCreation.current!.body});if(attempt===epoch.current){pendingCreation.current=undefined;openCase(result.case_id);}}catch(e){if(attempt===epoch.current)setCreationError((e as Error).message);}finally{if(attempt===epoch.current)setCreating(false);}}
 if(!session)return <main className="login"><h1>Fraud Scout</h1><p>Review count-based investigation leads and their source evidence.</p><DemoSignIn onToken={signIn}/><form onSubmit={event=>{event.preventDefault();void signIn();}}><label>Access token<input type="password" autoComplete="off" value={access} onChange={event=>setAccess(event.target.value)}/></label><button disabled={busy}>Sign in</button><button type="button" disabled={busy} onClick={()=>{setAccess('');setToken('');void signIn('');}}>Use configured local identity</button></form>{error&&<p role="alert">{error}</p>}</main>;
 return <div className="shell"><header><strong>Fraud Scout</strong><p>Signed in as {session.sub}</p><button onClick={()=>{epoch.current++;setToken('');setSession(undefined);setAccess('');setSnapshot('');setCaseId('');setCaseDraft('');setView('Leads');setCreationError('');pendingCreation.current=undefined;setCreating(false);}}>Sign out</button></header><nav aria-label="Primary">{['Data health','Leads','Providers','Provider dossiers','Clusters','Cases','Runs','Link review'].map(name=><button key={name} aria-current={view===name?'page':undefined} onClick={()=>setView(name)}>{name}</button>)}</nav>
 <main><DemoScenario/>{releases.loading&&<p role="status">Loading authorized snapshots…</p>}{releases.error&&<p role="alert">{releases.error.message}<button onClick={releases.retry}>Retry snapshots</button></p>}
 {['Leads','Data health','Providers','Clusters'].includes(view)&&releases.data&&!releases.data.items.length&&<p>No authorized published snapshots are available for count analysis</p>}
 {releases.data&&releases.data.items.length>0&&<label>Analytical snapshot<select value={snapshot} onChange={event=>setSnapshot(event.target.value)}>{releases.data.items.map(item=><option key={item.snapshot_id} value={item.snapshot_id}>{item.channel} · {item.scope.program} · {item.scope.provider_role} · {item.snapshot_id}</option>)}</select></label>}
 {creating&&<p role="status">Creating pinned case…</p>}{creationError&&<p role="alert">{creationError}<button disabled={creating} onClick={()=>void createCase()}>Retry case creation</button></p>}
 {view==='Cases'&&<CaseWorklist showAllInitially={session.actualDataDemo} revision={worklistRevision} onCaseOpened={openCase}/>}
 {view==='Cases'&&<form onSubmit={event=>{event.preventDefault();openCase(caseDraft);}}><label>Case ID<input value={caseDraft} onChange={event=>setCaseDraft(event.target.value)} required pattern="[0-9a-fA-F-]{36}"/></label><button>Open case</button></form>}
 {caseId&&<div hidden={view!=='Cases'}><CaseWorkspace key={caseId} caseId={caseId} onCaseUpdated={()=>setWorklistRevision(n=>n+1)}/></div>}
 {view==='Providers'&&<RelationshipGraph/>}
 {view==='Provider dossiers'&&<ProviderDossiers canCreate={session.roles.some(r=>r==='analyst'||r==='reviewer')} onCaseOpened={openCase}/>}
 <div hidden={view!=='Link review'}><LinkReview canReview={session.roles.includes('reviewer')}/></div>
 {view==='Clusters'?<ClusterWorkspace canCreate={session.roles.some(r=>r==='analyst'||r==='reviewer')} onCaseCreated={openCase}/>:view==='Link review'||view==='Cases'||view==='Provider dossiers'?null:view==='Runs'?<Runs/>:snapshot&&<>{view==='Providers'&&<p>Select a signal to inspect role-aware provider history.</p>}<LeadQueue key={snapshot+view} snapshotId={snapshot} onCaseOpened={openCase} onCreateCase={session.roles.some(role=>role==='analyst'||role==='reviewer')&&!creating&&!pendingCreation.current?lead=>void createCase(lead.signal_id):undefined} initialTab={view==='Data health'?'source':'growth'}/></>}</main></div>;
}
