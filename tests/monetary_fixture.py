"""Fictional operator approvals; no HHS payment interpretation or live rate."""
from datetime import datetime,timezone
from pathlib import Path
import hashlib
from fiscal_sentry.contracts.identity import canonical_id,canonical_json
from fiscal_sentry.storage.artifacts import commit_artifact

SCOPE={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','revision_ids':['a'*64],'cohort':'fictional-monetary'}

def artifact(tmp_path,name,payload):
    root=tmp_path/'objects';root.mkdir(exist_ok=True)
    path=tmp_path/name;path.write_bytes(canonical_json(payload))
    return commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest())

def approved(tmp_path,**changes):
    policy={'contract_version':1,'version':'fictional-money-v1','scope':SCOPE,'activation':'fixture','code':'A0001',
        'source_interpretation':'fictional adjudicated signed USD amounts','currency':'USD','units':'fictional approved service units',
        'payer':'fictional-payer','state':'XX','service_context':'fictional service setting',
        'adjustment_treatment':'retain_signed','unresolved_value_handling':'exclude_and_disclose',
        'denominator':'documented comparable_units per original cell',
        'comparison':{'method':'approved_unit_rate','unit_rate':'2.00','rate_basis':'fictional externally approved rate'}}|changes
    binding={'policy_hash':canonical_id('monetary_policy',policy),'scope_hash':canonical_id('quality_scope',policy['scope']),'activation':'fixture'}
    methodology=artifact(tmp_path,'methodology.json',binding|{'fictional':True,'interpretation':'test-only methodology'})
    rate=artifact(tmp_path,'rate.json',binding|{'fictional':True,'unit_rate':'2.00','units':policy['units']})
    approval=artifact(tmp_path,'approval.json',{'contract_version':1,'kind':'monetary_policy_approval',
        'policy_hash':canonical_id('monetary_policy',policy),'scope_hash':canonical_id('quality_scope',policy['scope']),
        'methodology_sha256':methodology['sha256'],'rate_evidence_sha256':rate['sha256'],
        'reviewer':'fictional-reviewer','authority':'monetary_policy_reviewer','activation':policy['activation'],
        'approved_at':'2024-01-01T00:00:00Z','expires_at':'2025-01-01T00:00:00Z'})
    evidence={'as_of':'2024-02-01T00:00:00Z','approval':approval,'methodology':methodology,'rate_evidence':rate}
    return policy,evidence
