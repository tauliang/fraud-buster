import {z} from 'zod';
import {leadSchema,bundleSchema,scopeSchema} from '../../api/client';
export const clusterRefSchema=z.object({snapshot_id:z.string(),cluster_id:z.string(),bundle_id:z.string(),bundle:z.object({assessment:z.object({members:z.array(z.string()),member_fact_ids:z.record(z.string(),z.array(z.string()))})})});
export const providerRefSchema=z.object({dossier_id:z.string(),bundle_id:z.string(),subject:z.object({npi:z.string(),role:z.string(),program:z.string(),code:z.string()}),window:z.object({start_month:z.string(),end_month:z.string()}),scope:scopeSchema,required_scopes:z.array(scopeSchema),bundle:z.record(z.string(),z.unknown())});
export const evidenceRequestSchema=z.object({request_id:z.string(),question:z.string(),records:z.string(),owner:z.string(),due_date:z.string().nullable(),created_at:z.string(),created_by:z.string(),status:z.enum(['draft','requested','received','unavailable','resolved']),response_ids:z.array(z.string()),outcome_reason:z.string().nullable()});
export const supplementSchema=z.object({supplement_id:z.string(),title:z.string(),filename:z.string(),media_type:z.string(),publisher:z.string().nullable(),source_url:z.string().nullable(),observed_at:z.string().nullable(),retrieved_at:z.string(),known_at:z.string().nullable(),effective_start:z.string().nullable(),effective_end:z.string().nullable(),applicability:z.string(),applicability_scope:z.object({npi:z.string().nullable(),provider_role:z.string().nullable(),program:z.string().nullable(),state:z.string().nullable(),service:z.string().nullable(),observation_start:z.string().nullable(),observation_end:z.string().nullable()}),conflicts:z.array(z.string()),required_scopes:z.array(scopeSchema),qualification:z.literal('provisional'),attached_by:z.string(),artifact:z.object({sha256:z.string().regex(/^[0-9a-f]{64}$/),bytes:z.number().int().min(1).max(10*1024**2)})});
export type EvidenceRequest=z.infer<typeof evidenceRequestSchema>;
export type Supplement=z.infer<typeof supplementSchema>;
const outcomeSchema=z.enum(['explained','data_defect','unresolved','supported_concern']);
export const observationSchema=z.object({text:z.string(),kind:z.enum(['source_observation','analyst_assertion','supplement_context']),evidence_ids:z.array(z.string())});
export const explanationSchema=z.object({explanation:z.string(),result:z.enum(['supports','does_not_explain','unknown']),rationale:z.string(),evidence_ids:z.array(z.string())});
export const supplementMetricUnitSchema=z.enum(['released_lines_per_beneficiary_source_cell','dimensionless_ratio','released_lines','reported_service_units']);
const assessmentContextSchema=supplementSchema.pick({supplement_id:true,title:true,qualification:true,effective_start:true,effective_end:true,observed_at:true,known_at:true,retrieved_at:true,applicability_scope:true,conflicts:true}).extend({
 scope_checks:z.record(z.string(),z.enum(['matched','mismatch','unknown'])),
 observation_relation:z.enum(['unknown','outside_primary_window','overlaps_primary_window']),
 dossier_window:z.object({start_month:z.string(),end_month:z.string()}),
 scoring_month_action_comparisons:z.array(z.object({month:z.string(),relation:z.enum(['unknown','before_action','after_effective_end','boundary_ambiguity','effective_overlap']),knowledge_status:z.enum(['unknown','later_known_context','known_by_month_end'])})),
});
export const providerAssessmentSchema=z.object({
 dossier_id:z.string(),mechanism:z.string(),mechanism_type:z.enum(['reporting_pattern','action_applicability','improper_payment','other']),
 observed_facts:z.array(observationSchema),interpretation:z.string(),explanation_checks:z.array(explanationSchema),
 context_evidence_ids:z.array(z.string()),reconciliation_rationale:z.string(),requested_outcome:outcomeSchema,outcome:outcomeSchema,suggested_disposition:z.string(),
 unresolved_questions:z.array(z.string()),requested_records:z.array(z.string()),gap_reasons:z.array(z.string()),actor:z.string(),sequence:z.number().int(),
 fraud_conclusion:z.literal('not_established'),monetary_conclusion:z.literal('unqualified'),
 source_measurement:z.object({unit:z.literal('released_lines'),service_units:z.literal('unknown'),beneficiary_ratio_status:z.literal('unavailable'),beneficiary_ratio_reason:z.string(),monthly_counts:z.array(z.object({month:z.string(),released_lines:z.number().int().nullable()}))}),
 supplemental_metrics:z.array(z.object({label:z.string(),value:z.string(),unit:supplementMetricUnitSchema,supplement_id:z.string(),qualification:z.literal('provisional'),assertion_status:z.literal('analyst_transcribed')})),
 reconciliation:z.object({status:z.enum(['provisional','unknown']),source_payer_state:z.null(),source_adjudication:z.literal('unknown'),qualified_reference_status:z.literal('unavailable'),contexts:z.array(assessmentContextSchema)}),
});
export type AssessmentRecord=z.infer<typeof providerAssessmentSchema>;
export type ExplanationCheck=z.infer<typeof explanationSchema>;
export const caseSchema=z.object({
 deep_verified:z.boolean().optional(),
 deep_summary:z.record(z.string(),z.object({status:z.string()})).optional(),
 case_id:z.string().uuid(),version:z.number().int().positive(),state:z.enum(['open','triaged','in_review','ready_for_external_review','closed']),disposition:z.string().nullable(),assignee:z.string(),oig_refs:z.array(z.object({tag:z.string(),bundle_id:z.string(),roles:z.array(z.string()),months:z.array(z.string()),codes:z.array(z.string())})).optional(),priority:z.enum(['normal','low','high','urgent']).optional(),title:z.string(),signals:z.array(z.object({signal_id:z.string(),snapshot_id:z.string(),bundle_id:z.string(),scope:scopeSchema,signal:leadSchema,bundle:bundleSchema})),provider_refs_version:z.literal(1).optional(),provider_refs:z.array(providerRefSchema).optional(),cluster_refs_version:z.literal(1).optional(),cluster_refs:z.array(clusterRefSchema).optional(),evidence_requests:z.array(evidenceRequestSchema).optional(),supplements:z.array(supplementSchema).optional(),provider_assessments:z.array(providerAssessmentSchema).optional(),notes:z.array(z.object({note:z.string(),corrects_sequence:z.number().nullable(),actor:z.string(),sequence:z.number()})),readiness:z.object({submitter:z.string(),conclusion:z.string(),basis_hash:z.string(),evidence_refs:z.array(z.string())}).nullable(),approval_basis_hash:z.string().nullable(),last_event_sequence:z.number().int().positive()}).refine(c=>c.signals.length>0||!!c.oig_refs?.length||!!(c.cluster_refs?.length&&c.cluster_refs_version===1)||!!(c.provider_refs?.length&&c.provider_refs_version===1),"Pinned evidence is required");
export const eventsSchema=z.object({items:z.array(z.object({sequence:z.number(),type:z.string(),actor:z.string(),reason:z.string(),occurred_at:z.string().datetime({offset:true})})),next_after:z.number().nullable()});
export type Case=z.infer<typeof caseSchema>;
export type Command={command_id:string,type:string,expected_version:number,reason:string,evidence_refs:string[],parameters:Record<string,unknown>};
