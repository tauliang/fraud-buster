import {useEffect,useState} from 'react';
import {z} from 'zod';
import {request} from './api/client';
const id=z.string().regex(/^[0-9a-f]{64}$/);
const points=z.object({snapshot_id:id,proposal_id:id});
const count=z.number().int().nonnegative();
const realReport=z.object({
 cohort_rows:count.positive(),signals:count.positive(),
 screening:z.object({pairs_screened:count.positive(),lead_pairs:count.positive(),control_pairs:count,period_start:z.string(),period_end:z.string()}),
 sources:z.array(z.object({title:z.string(),rows:count.positive(),release:z.string()})).nonempty()
});
const base={enabled:z.literal(true),personas:z.tuple([z.literal('analyst'),z.literal('reviewer')]).optional()};
const demoConfig=z.union([
 z.object({...base,data_provenance:z.literal('fictional').optional(),fictional:z.literal(true).optional(),
   starting_points:points.nullable().optional(),real_data:z.null().optional()}),
 z.object({...base,data_provenance:z.literal('actual_public_hhs'),workflow_mode:z.literal('demonstration'),
   independent_human_review:z.literal(false),fictional:z.literal(false),seeded:z.literal(false),starting_points:z.null(),real_data:z.null().optional()}),
 z.object({...base,data_provenance:z.undefined().optional(),fictional:z.literal(false),seeded:z.literal(false),
   independent_human_review:z.literal(false).optional(),starting_points:z.object({snapshot_id:id,proposal_id:z.null()}),real_data:realReport}),
]);
type DemoConfig=z.infer<typeof demoConfig>;
export function DemoSignIn({onToken}:{onToken:(token:string,provenance?:'actual_public_hhs')=>void}){
 const [config,setConfig]=useState<DemoConfig>();const [busy,setBusy]=useState(false);const [error,setError]=useState('');
 useEffect(()=>{const controller=new AbortController();void request('/v1/demo/config',demoConfig,{signal:controller.signal}).then(result=>{if(result.personas)setConfig(result);}).catch(()=>{});return()=>controller.abort();},[]);
 async function select(persona:'analyst'|'reviewer'){
  setBusy(true);setError('');try{const result=await request('/v1/demo/session',z.object({access_token:z.string().min(1),expires_at:z.string()}),{method:'POST',body:JSON.stringify({persona})});if(config?.data_provenance==='actual_public_hhs')onToken(result.access_token,'actual_public_hhs');else onToken(result.access_token);}catch(failure){setError((failure as Error).message);}finally{setBusy(false);}
 }
 if(!config)return null;
 const actual=config.data_provenance==='actual_public_hhs';
 const cohort=!!config.real_data;
 const label=actual?'Actual public data demonstration sign-in':cohort?'HHS demo sign-in':'Fictional demo sign-in';
 return <section aria-label={label}>
  {actual?<><p>Actual public HHS data. Historical service-month data. No claim about current billing.</p><p>Demonstration workflow actions. No qualified independent human review. Anomalies require investigation and establish neither fraud nor loss.</p></>
   :cohort?<p>Explore selected historical HHS records. Both roles are simulated. A lead requires investigation and does not establish fraud or loss.</p>
   :<p>Fictional data for local evaluation. Leads need investigation and do not establish fraud.</p>}
  {(['analyst','reviewer'] as const).map(persona=><button type="button" key={persona} disabled={busy} onClick={()=>void select(persona)}>
    {cohort?`Explore HHS data as ${persona}`:`Try ${actual?'demonstration':'fictional'} ${persona}`}
  </button>)}
  {error&&<p role="alert">{error}</p>}
 </section>;
}

export function DemoScenario(){
 const [config,setConfig]=useState<DemoConfig>();
 useEffect(()=>{const controller=new AbortController();void request('/v1/demo/config',demoConfig,{signal:controller.signal}).then(setConfig).catch(()=>{});return()=>controller.abort();},[]);
 if(config?.data_provenance==='actual_public_hhs')return <aside aria-label="Actual public data demonstration"><p>Actual public HHS historical aggregates · demonstration workflow actions · no qualified independent human review.</p><p>Open a case to inspect the evidence, or explore Provider dossiers. To find work to claim, choose Unassigned and select Apply case filters. Label each action and reason as a demonstration. Draft records requests stay in the workspace.</p><p>Payer state, adjudication, service units and current billing remain unknown. Provider/code source windows and later context exhibits remain separate. Anomalies do not establish fraud or loss.</p></aside>;
 if(!config?.starting_points)return null;
 if(config.real_data){
  const {cohort_rows,signals,screening,sources}=config.real_data;
  return <aside aria-label="Real HHS data demonstration">
   <h2>Real HHS data demonstration</h2>
   <p>{cohort_rows} original source cells yielded {signals} count-based leads. These selected examples cannot establish fraud, loss or prevalence. Both review roles are simulated.</p>
   <p>From {screening.period_start} through {screening.period_end}, the screen examined {screening.pairs_screened.toLocaleString()} provider and procedure pairs. This sample contains {screening.lead_pairs} flagged pairs and {screening.control_pairs} unflagged controls.</p>
   <details><summary>Sources and screening limits</summary>
    <p>Missing months have unknown counts. Payment amounts and cross-program eligibility remain unverified.</p>
    <ul>{sources.map(source=><li key={source.title}>{source.title} · {source.rows.toLocaleString()} rows · released {source.release}</li>)}</ul>
   </details>
  </aside>;
 }
 return <aside aria-label="Fictional demo starting points"><p>Fictional local evaluation; leads require investigation.</p><p>Proposal ID: {config.starting_points.proposal_id}</p><p>Product graph: prescribing NPI 1999999984, raw NDC 00123456789, February 2020.</p></aside>;
}
