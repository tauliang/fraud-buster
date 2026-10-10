import {useEffect,useState} from 'react';
import {z} from 'zod';
import {request} from './api/client';
const realReport=z.object({cohort_rows:z.number().int(),signals:z.number().int(),screening:z.object({pairs_screened:z.number(),lead_pairs:z.number(),control_pairs:z.number(),period_start:z.string(),period_end:z.string()}),sources:z.array(z.object({title:z.string(),rows:z.number(),release:z.string()}))});
const configSchema=z.object({enabled:z.literal(true),fictional:z.boolean().default(true),starting_points:z.object({snapshot_id:z.string().regex(/^[0-9a-f]{64}$/),proposal_id:z.string().regex(/^[0-9a-f]{64}$/).nullable()}).nullable().optional(),real_data:realReport.nullable().optional()});
export function DemoSignIn({onToken}:{onToken:(token:string)=>void}){
 const [mode,setMode]=useState<'fictional'|'real'>();const [busy,setBusy]=useState(false);const [error,setError]=useState('');
 useEffect(()=>{const controller=new AbortController();void request('/v1/demo/config',configSchema.extend({personas:z.tuple([z.literal('analyst'),z.literal('reviewer')])}),{signal:controller.signal}).then(result=>setMode(result.fictional?'fictional':'real')).catch(()=>{});return()=>controller.abort();},[]);
 async function select(persona:'analyst'|'reviewer'){
  setBusy(true);setError('');try{const result=await request('/v1/demo/session',z.object({access_token:z.string().min(1),expires_at:z.string()}),{method:'POST',body:JSON.stringify({persona})});onToken(result.access_token);}catch(failure){setError((failure as Error).message);}finally{setBusy(false);}
 }
 if(!mode)return null;
 return <section aria-label={mode==='real'?'HHS demo sign-in':'Fictional demo sign-in'}><p>{mode==='real'?'Real HHS public data in a selected local demonstration cohort.':'Fictional data for local evaluation.'} Leads need investigation; they are not findings of fraud.</p>{(['analyst','reviewer'] as const).map(persona=><button type="button" key={persona} disabled={busy} onClick={()=>void select(persona)}>{mode==='real'?`Explore HHS data as ${persona}`:`Try fictional ${persona}`}</button>)}{error&&<p role="alert">{error}</p>}</section>;
}

export function DemoScenario(){
 const [config,setConfig]=useState<z.infer<typeof configSchema>>();
 useEffect(()=>{const controller=new AbortController();void request('/v1/demo/config',configSchema,{signal:controller.signal}).then(setConfig).catch(()=>{});return()=>controller.abort();},[]);
 if(!config?.starting_points)return null;
 if(!config.fictional){
  const report=config.real_data;if(!report)return null;
  return <aside aria-label="Real HHS data demonstration"><h2>Real HHS data demonstration</h2><p>{report.cohort_rows} original source cells; {report.signals} count-based leads. No estimated loss or confirmed fraud.</p><p>{report.screening.period_start} through {report.screening.period_end}: screened {report.screening.pairs_screened} provider/procedure pairs; selected {report.screening.lead_pairs} triggered pairs and {report.screening.control_pairs} unflagged controls.</p><p>This cohort was selected to demonstrate investigation. It does not estimate the prevalence of fraud. Missing months are not zero. Monetary and cross-program eligibility findings are unavailable.</p><ul>{report.sources.map(source=><li key={source.title}>{source.title}: {source.rows.toLocaleString()} source rows, release {source.release}</li>)}</ul><p>Start with Data health and Leads. Open a lead to inspect its rule, baseline and original source cells; use Cases and Queries to document follow-up.</p></aside>;
 }
 return <aside aria-label="Fictional demo starting points"><p>Fictional local evaluation; leads require investigation.</p><p>Proposal ID: {config.starting_points.proposal_id}</p><p>Product graph: prescribing NPI 1999999984, raw NDC 00123456789, February 2020.</p></aside>;
}
