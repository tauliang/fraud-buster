import {useEffect,useState} from 'react';
import {z} from 'zod';
import {request} from './api/client';
const points=z.object({snapshot_id:z.string().regex(/^[0-9a-f]{64}$/),proposal_id:z.string().regex(/^[0-9a-f]{64}$/)});
const base={enabled:z.literal(true),personas:z.tuple([z.literal('analyst'),z.literal('reviewer')]).optional(),starting_points:points.nullable().optional()};
const demoConfig=z.preprocess(value=>typeof value==='object'&&value!==null&&!('data_provenance' in value)?{...value,data_provenance:'fictional'}:value,z.discriminatedUnion('data_provenance',[
 z.object({...base,data_provenance:z.literal('fictional'),fictional:z.literal(true).optional()}),
 z.object({...base,data_provenance:z.literal('actual_public_hhs'),workflow_mode:z.literal('demonstration'),independent_human_review:z.literal(false),fictional:z.literal(false),seeded:z.literal(false),starting_points:z.null()}),
]));
type DemoConfig=z.infer<typeof demoConfig>;
export function DemoSignIn({onToken}:{onToken:(token:string,provenance?:'actual_public_hhs')=>void}){
 const [config,setConfig]=useState<DemoConfig>();const [busy,setBusy]=useState(false);const [error,setError]=useState('');
 useEffect(()=>{const controller=new AbortController();void request('/v1/demo/config',demoConfig,{signal:controller.signal}).then(result=>{if(result.personas)setConfig(result);}).catch(()=>{});return()=>controller.abort();},[]);
 async function select(persona:'analyst'|'reviewer'){
  setBusy(true);setError('');try{const result=await request('/v1/demo/session',z.object({access_token:z.string().min(1),expires_at:z.string()}),{method:'POST',body:JSON.stringify({persona})});if(config?.data_provenance==='actual_public_hhs')onToken(result.access_token,'actual_public_hhs');else onToken(result.access_token);}catch(failure){setError((failure as Error).message);}finally{setBusy(false);}
 }
 if(!config)return null;
 const actual=config.data_provenance==='actual_public_hhs';
 return <section aria-label={actual?'Actual public data demonstration sign-in':'Fictional demo sign-in'}>{actual?<><p>Actual public HHS data. Historical service-month data; no claim about current billing.</p><p>Demonstration workflow actions. No qualified independent human review. Anomalies require investigation; no fraud or loss is established.</p></>:<p>Fictional data for local evaluation. Leads need investigation; they are not findings of fraud.</p>}{(['analyst','reviewer'] as const).map(persona=><button type="button" key={persona} disabled={busy} onClick={()=>void select(persona)}>Try {actual?'demonstration':'fictional'} {persona}</button>)}{error&&<p role="alert">{error}</p>}</section>;
}

export function DemoScenario(){
 const [config,setConfig]=useState<DemoConfig>();
 useEffect(()=>{const controller=new AbortController();void request('/v1/demo/config',demoConfig,{signal:controller.signal}).then(setConfig).catch(()=>{});return()=>controller.abort();},[]);
 if(config?.data_provenance==='actual_public_hhs')return <aside aria-label="Actual public data demonstration"><p>Actual public HHS historical aggregates · demonstration workflow actions · no qualified independent human review.</p><p>Open a case to inspect the evidence, or explore Provider dossiers. To find work to claim, choose Unassigned and select Apply case filters. Label each action and reason as a demonstration. Draft records requests stay in the workspace.</p><p>Payer state, adjudication, service units and current billing remain unknown. Provider/code source windows and later context exhibits remain separate. Anomalies do not establish fraud or loss.</p></aside>;
 if(!config?.starting_points)return null;
 return <aside aria-label="Fictional demo starting points"><p>Fictional local evaluation; leads require investigation.</p><p>Proposal ID: {config.starting_points.proposal_id}</p><p>Product graph: prescribing NPI 1999999984, raw NDC 00123456789, February 2020.</p></aside>;
}
