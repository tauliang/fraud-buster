import json
from copy import deepcopy
import pytest
from provider_fixture import provider_input
from fraud_buster.evidence.provider import build_provider_dossier
from fraud_buster.cases.provider_cases import create_provider_case,register_provider_dossier
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.cases.export_worker import run_export
from fraud_buster.cases.exports import request_export,download_export


def test_verified_episode_and_peers_survive_export(db,provider_input):
    dossier=build_provider_dossier(**provider_input,include_exhibits=True)
    actor=dict(sub='analyst',roles=['analyst'],data_scopes=[provider_input['scope']])
    settings=dict(artifact_root=provider_input['artifact_root'],provider_source_roots=[provider_input['source']['root']])
    damaged=deepcopy(dossier)
    damaged['episode']['windows'].clear()
    with pytest.raises(IntegrityFailure):
        register_provider_dossier(db,actor,damaged,settings)
    register_provider_dossier(db,actor,dossier,settings)
    case=create_provider_case(db,actor,'timeline',dict(dossier_id=dossier['dossier_id'],title='Check episode'))
    job=request_export(db,case['case_id'],actor,1)
    assert run_export(db,job['job_id'],provider_input['artifact_root'])['state']=='complete'
    item=json.loads(download_export(db,job['job_id'],actor))['machine_manifest']['provider_dossiers'][0]
    assert item['episode']==dossier['episode']
    assert item['peer_context']==dossier['peer_context']


def test_operator_enrichment_keeps_existing_case_and_original_dossier(db,provider_input):
    from fraud_buster.cases.provider_cases import register_growth_exhibits
    p=provider_input
    actor=dict(sub='analyst',roles=['analyst'],data_scopes=[p['scope']])
    settings=dict(artifact_root=p['artifact_root'],provider_source_roots=[p['source']['root']])
    base=build_provider_dossier(**p)
    register_provider_dossier(db,actor,base,settings)
    case=create_provider_case(db,actor,'original',dict(dossier_id=base['dossier_id'],title='Review'))
    new=register_growth_exhibits(db,actor,base['dossier_id'],settings)
    assert new['dossier_id']!=base['dossier_id']
    assert register_growth_exhibits(db,actor,base['dossier_id'],settings)['status']=='already_registered'
    assert create_provider_case(db,actor,'original',dict(dossier_id=base['dossier_id'],title='Review'))==case
    with pytest.raises(ValueError):
        register_growth_exhibits(db,actor,new['dossier_id'],settings)
