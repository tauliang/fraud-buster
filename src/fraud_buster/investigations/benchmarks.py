"""Separate documented outcomes from allegations and unverifiable identity matches."""
from fraud_buster.contracts.identity import canonical_id
from datetime import date
from fraud_buster.curation.common import npi
from fraud_buster.investigations.entity_groups import NPI_BASIS, RELATED_BASIS
from fraud_buster.investigations.io import load_json
from fraud_buster.storage.artifacts import verify_artifact
from fraud_buster.storage.mounts import artifact_path


def qualify_cases(records,known_at,seed,*,assign_split=True,as_of=None):
    result=[]
    for record in records:
        reasons=[];identity=record.get('npi');document=record.get('document')
        if npi(identity)[1]!='structurally_valid' or record.get('identity_basis')!='exact_npi':reasons.append('identity_unverified')
        if record.get('disposition') not in ('convicted','guilty_plea'):reasons.append('not_established_fraud_outcome')
        if as_of is not None and known_at>as_of:reasons.append('case_not_known_at_cutoff')
        if not document or not verify_artifact(document) or document.get('bytes',0)>16*1024**2:
            reasons.append('primary_document_unavailable')
        elif identity not in artifact_path(document).read_text(errors='replace'):reasons.append('npi_not_in_document')
        try:
            start=date.fromisoformat(record.get('conduct_start',''));end=date.fromisoformat(record.get('conduct_end',''))
            if start>end:raise ValueError('Conduct interval reversed')
        except (ValueError,TypeError):reasons.append('conduct_interval_unverified')
        if record.get('program')!='Medicaid' or not set(record.get('roles',[]))&{'billing','servicing'}:reasons.append('program_or_role_unqualified')
        if not record.get('hcpcs_codes') and not record.get('families'):reasons.append('service_scope_unqualified')
        key=canonical_id('case_benchmark',{'id':record.get('id'),'npi':identity,'seed':seed})
        result.append(record|{'case_key':key,'known_at':known_at,'eligible':not reasons,'reasons':reasons,'split':'unresolved'})
    return split_cases(result,seed) if assign_split else result


def split_cases(cases,seed,*,related_groups=None):
    """Freeze one split by documented group, falling back to distinct NPIs."""
    related = related_groups or {}
    result=[dict(row) for row in cases]
    eligible=sorted({related.get(r['npi'],r['npi']) for r in result if r['eligible']},
                    key=lambda identity:canonical_id('benchmark_split',{'npi':identity,'seed':seed}))
    test=set(eligible[:max(5,len(eligible)//3)])
    for row in result:
        if row['eligible']:
            row['identity_group']=related.get(row['npi'],row['npi'])
            row['identity_group_basis']=RELATED_BASIS if row['npi'] in related else NPI_BASIS
            row['split']='test' if row['identity_group'] in test else 'development'
    return result
