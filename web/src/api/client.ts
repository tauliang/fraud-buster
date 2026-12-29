/** Same-origin transport; verified claims and drafts stay in memory. */
import { z } from 'zod';
const count=z.number().int().min(0).max(Number.MAX_SAFE_INTEGER);
const hash=z.string().regex(/^[0-9a-f]{64}$/);
export const scopeSchema=z.object({dataset:z.string(),program:z.string(),provider_role:z.string(),cohort:z.string(),revision_ids:z.array(hash).default([])});
export const exactSchema=z.object({numerator:count,denominator:count.min(1),display:z.string()});
export const leadSchema=z.object({signal_id:hash,lead_family_id:hash,rule_id:z.string(),rule_hash:hash,config_hash:hash,source_revision_ids:z.array(hash),subject:z.object({npi:z.string(),role:z.string(),program:z.string(),code:z.string()}),scope:scopeSchema,start_month:z.string(),end_month:z.string(),eligibility:z.string(),coverage:z.record(z.string(),z.unknown()),trigger:z.object({baseline_counts:z.array(count.nullable()).length(6),scoring_counts:z.array(count.nullable()).length(3),baseline_median:exactSchema.nullable(),scoring_ratios:z.array(exactSchema),ratio_multiplier:z.string(),minimum_lines:count,comparison:z.string(),monthly_passes:z.array(z.boolean())}),priority_factors:z.record(z.string(),z.unknown()),benign_explanations:z.array(z.string()),additional_evidence_needed:z.array(z.string())});
export const bundleSchema=z.object({bundle_id:hash,scope:scopeSchema,preview_limit:count,files:z.array(z.object({path:z.string(),rows:count.nullable().optional(),truncated:z.boolean().optional()}))});
export const detailSchema=leadSchema.extend({snapshot_id:hash,evidence_status:z.string(),evidence:bundleSchema});
export const healthSchema=z.object({checks:z.record(z.string(),z.unknown()),ledger:z.object({scope:scopeSchema}).passthrough(),capability:z.object({status:z.enum(['available','exploratory','blocked']),reasons:z.array(z.string()),coverage:z.record(z.string(),z.unknown())}),evaluation:z.object({outcome:z.enum(['completed_with_signals','completed_without_signals','not_evaluable','blocked','failed']),reasons:z.array(z.string()),counts:z.object({enumerated:count,triggered:count,nontriggered:count,not_evaluable:count}).nullable()})});
export const datasetsSchema=z.object({items:z.array(z.object({revision_id:hash,dataset:z.string(),integrity_state:z.string(),release_label:z.string(),provenance:z.record(z.string(),z.unknown())}))});
export const historySchema=z.object({scope:scopeSchema,coverage:z.record(z.string(),z.unknown()),items:z.array(z.object({month:z.string(),released_lines:count.nullable(),status:z.enum(['available','unknown']),reason:z.string().nullable(),amount:z.string().nullable(),amount_status:z.string()}))});
export const principalSchema=z.object({sub:z.string(),roles:z.array(z.enum(['analyst','reviewer','administrator'])),data_scopes:z.array(scopeSchema)});
export const snapshotsSchema=z.object({items:z.array(z.object({snapshot_id:hash,scope:scopeSchema,channel:z.string(),rule_hash:hash,config_hash:hash}))});
export type Lead=z.infer<typeof leadSchema>;
export type Health=z.infer<typeof healthSchema>;
export type Principal=z.infer<typeof principalSchema>;
const envelopeSchema=z.object({contract_version:z.literal(1),request_id:z.string().min(1)});
let token='';
export function setToken(value:string){token=value;}
export class APIError extends Error {
 constructor(public code:string,public status:number){
  const labels:Record<string,string>={stale_version:'Case changed; review the latest version',forbidden:'You do not have access to this scope or action',unauthenticated:'Sign in again to continue',integrity_failure:'Evidence unavailable or failed integrity verification',capability_blocked:'Analysis blocked',capacity_exceeded:'Request exceeds the configured service capacity',idempotency_conflict:'Request conflicts with a recorded decision',invalid_input:'Request fields are invalid',invalid_response:'Response is unavailable'};
  super(labels[code] || (status===503?'Service temporarily unavailable':'Request could not be completed'));
 }
}
export async function authenticatedFetch(path:string,init:RequestInit={}):Promise<Response>{
 if(!path.startsWith('/v1/'))throw new APIError('invalid_input',400);
 let response:Response;
 try{response=await fetch(path,{...init,cache:'no-store',credentials:'same-origin',headers:{'Content-Type':'application/json',...init.headers,...(token?{Authorization:'Bearer '+token}:{})}});}catch(error){if(error instanceof DOMException&&error.name==='AbortError')throw error;throw new APIError('dependency_unavailable',503);}
 if(!response.ok){
  let code='internal_failure';try{const value=await response.json();if(typeof value.code==='string')code=value.code;}catch{/* safe fallback */}
  if(response.status===401){setToken('');window.dispatchEvent(new Event('fraud-buster-session-expired'));}
  throw new APIError(code,response.status);
 }
 return response;
}
export async function request<T>(path:string,schema:z.ZodType<T>,init:RequestInit={},expectedSnapshot?:string):Promise<T>{
 const response=await authenticatedFetch(path,init);
 try{const value=await response.json();envelopeSchema.parse(value);if(expectedSnapshot&&value.snapshot_id!==expectedSnapshot)throw new Error('Wrong snapshot');return schema.parse(value);}catch{throw new APIError('invalid_response',503);}
}
export const api={
 session:(signal?:AbortSignal)=>request('/v1/session',z.object({principal:principalSchema,draft_trial:z.boolean().optional()}),{signal}),
 snapshots:(signal?:AbortSignal)=>request('/v1/snapshots',snapshotsSchema,{signal}),
 health:(id:string,signal?:AbortSignal)=>request(`/v1/snapshots/${encodeURIComponent(id)}/quality`,healthSchema,{signal},id),
 datasets:(signal?:AbortSignal)=>request('/v1/datasets',datasetsSchema,{signal}),
 leads:(id:string,filters:Record<string,string>,signal?:AbortSignal)=>request('/v1/signals?'+new URLSearchParams({snapshot:id,limit:'50',...filters}),z.object({items:z.array(leadSchema),next_cursor:z.string().nullable()}),{signal},id),
 detail:(id:string,signal?:AbortSignal)=>request('/v1/signals/'+encodeURIComponent(id),detailSchema,{signal}),
 history:(npi:string,params:Record<string,string>,signal?:AbortSignal)=>request(`/v1/providers/${encodeURIComponent(npi)}/history?`+new URLSearchParams(params),historySchema,{signal},params.snapshot),
};
