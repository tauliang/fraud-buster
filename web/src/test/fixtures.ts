import { vi } from 'vitest';
export const SNAPSHOT='a'.repeat(64);
export const scope={dataset:'hcpcs',program:'Medicaid',provider_role:'billing',cohort:'fictional',revision_ids:['e'.repeat(64)]};
const exact=(numerator:number,denominator:number,display:string)=>({numerator,denominator,display});
export function lead(changes:Record<string,unknown>={}){return {contract_version:1,signal_id:'b'.repeat(64),lead_family_id:'f'.repeat(64),rule_id:'R001',rule_hash:'1'.repeat(64),config_hash:'2'.repeat(64),source_revision_ids:scope.revision_ids,subject:{npi:'1234567893',role:'billing',program:'Medicaid',code:'A0001',code_system:'HCPCS'},scope,start_month:'2018-01',end_month:'2018-09',eligibility:'available',coverage:{},reason_codes:['persistent_growth'],trigger:{baseline_counts:[20,22,24,26,28,30],scoring_counts:[101,120,150],baseline_median:exact(25,1,'25'),scoring_ratios:[exact(101,25,'4.040000'),exact(24,5,'4.800000'),exact(6,1,'6.000000')],ratio_multiplier:'4',minimum_lines:100,comparison:'strict_greater_than',monthly_passes:[true,true,true]},priority_factors:{persistence:3,total_scoring_lines:371},benign_explanations:['A billing change can affect released counts.'],additional_evidence_needed:['Review the original records.'],...changes};}
export function health({outcome='completed_with_signals',capability='available'}:{outcome?:string,capability?:string}={}){return {checks:{contract:'passed'},ledger:{scope,input_rows:10,retained_rows:10,selected_count:10,primary_exclusions:{},flags:{}},capability:{status:capability,reasons:capability==='blocked'?['reference_unqualified']:[],coverage:{}},evaluation:{outcome,reasons:[],counts:outcome==='blocked'?null:{enumerated:10,triggered:outcome==='completed_with_signals'?2:0,nontriggered:0,not_evaluable:8}}};}
export const envelope=(data:unknown)=>({contract_version:1,request_id:'fictional-request',snapshot_id:SNAPSHOT,...data as object});
export function mockApi(changes:Record<string,unknown>={}){
 const state:any={health:health(),leads:[lead()],nextCursor:null,failLeads:false,urls:[],...changes};
 vi.stubGlobal('fetch',vi.fn(async(input:string,init?:RequestInit)=>{
  const url=String(input);state.urls.push(url);
  const requested=url.includes('/quality')?url.split('/')[3]:new URL(url,'http://localhost').searchParams.get('snapshot') || SNAPSHOT;
  const wrap=(data:unknown)=>({...envelope(data),snapshot_id:state.wrongSnapshot?'9'.repeat(64):requested});
  if(url==='/v1/session'&&state.sessionError)return Response.json({code:'dependency_unavailable'},{status:503});
  if(url==='/v1/session')return state.sessionFails?Response.json({code:'unauthenticated'},{status:401}):Response.json(envelope({principal:{sub:'fictional-analyst',roles:['analyst'],data_scopes:[scope]}}));
  if(url==='/v1/snapshots')return state.snapshotsFail?Response.json({code:'dependency_unavailable'},{status:503}):Response.json(envelope({items:state.noSnapshots?[]:[{snapshot_id:SNAPSHOT,scope,channel:'pilot',rule_hash:'1'.repeat(64),config_hash:'2'.repeat(64)}]}));
  if(url.startsWith('/v1/cases?')||url.startsWith('/v1/related-cases?'))return Response.json(envelope({items:[],total:0,next_cursor:null}));
  if(url==='/v1/cases'){state.caseRequests??=[];state.caseRequests.push(init);return state.caseCreationFails?Response.json({code:'dependency_unavailable'},{status:503}):Response.json(envelope(reviewCase()));}
  if(url.includes('/events?'))return Response.json(envelope({items:[],next_after:null}));
  if(url.startsWith('/v1/cases/'))return Response.json(envelope(reviewCase()));
  if(url.startsWith('/v1/analysis-runs/'))return state.runFail?Response.json({code:'not_found'},{status:404}):Response.json(envelope({status:'complete',stage:'complete'}));
  if(url==='/v1/relationship-snapshots')return Response.json(envelope({items:[],qualification_status:'unavailable'}));
  if(url.includes('/status-context'))return Response.json(wrap({items:[],qualification_status:'unavailable',next_after:null}));
  if(url.includes('/quality'))return Response.json(wrap(state.health));
  if(url==='/v1/datasets'&&state.sourcesFail)return Response.json({code:'dependency_unavailable'},{status:503});
  if(url==='/v1/datasets')return Response.json(envelope({items:[{revision_id:scope.revision_ids[0],dataset:'hcpcs',dataset_id:'medicaid-provider-spending',integrity_state:'verified',release_label:'fictional',provenance:{source_dates:{release:'2018-10-01'},schema_version:'1'}}]}));
  if(url.startsWith('/v1/signals?'))return state.failLeads?Response.json({code:'dependency_unavailable',message:'Secret database details',retryable:true},{status:503}):Response.json(wrap({items:state.leads,next_cursor:state.nextCursor}));
  if(url.startsWith('/v1/signals/')&&state.detailFail)return Response.json({code:'integrity_failure'},{status:409});
  if(url.startsWith('/v1/signals/'))return Response.json(envelope(state.detail || {...lead(),snapshot_id:SNAPSHOT,evidence_status:'available',evidence:{bundle_id:'3'.repeat(64),preview_limit:9,files:[{path:'exhibits/source-preview.parquet',rows:9,truncated:true},{path:'lineage/contributing-rows.parquet',rows:12,truncated:false}],scope}}));
  if(url.includes('/history?')&&state.historyFail)return Response.json({code:'dependency_unavailable'},{status:503});
  if(url.includes('/history?'))return Response.json(wrap({scope,coverage:{},items:[{month:'2018-01',released_lines:20,status:'available',reason:null,amount:null,amount_status:'unqualified'},{month:'2018-02',released_lines:null,status:'unknown',reason:'missing_or_suppressed',amount:null,amount_status:'unqualified'}]}));
  return Response.json({code:'not_found',message:'Unavailable'}, {status:404});
 }));
 return state;
}

export function reviewCase(){return {contract_version:1,case_id:'aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa',version:1,state:'open',disposition:null,assignee:'fictional-analyst',title:'Count investigation',signals:[{signal_id:'b'.repeat(64),snapshot_id:SNAPSHOT,bundle_id:'3'.repeat(64),scope,signal:lead(),bundle:{bundle_id:'3'.repeat(64),scope,preview_limit:9,files:[]}}],notes:[],readiness:null,approval_basis_hash:null,last_event_sequence:1};}
