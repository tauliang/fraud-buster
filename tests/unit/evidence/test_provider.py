from copy import deepcopy
import json
import pytest
from provider_fixture import provider_input
from fraud_buster.evidence.provider import build_provider_dossier,verify_provider_dossier
from fraud_buster.contracts.errors import IntegrityFailure


def test_isolated_dossier_preserves_original_coordinates_and_exact_rule(provider_input):
    b=build_provider_dossier(**provider_input)
    assert verify_provider_dossier(b)
    assert b['origin']=='standalone_provider' and b['review_status']=='unreviewed'
    assert b['model_context']['status']=='unsupported' and 'signals' not in b and 'graph' not in b
    assert b['calculation']['baseline_counts']==[20,22,24,26,28,30]
    assert b['calculation']['baseline_median']['numerator']==25
    assert b['rows']==9 and b['window']==dict(start_month='2018-01',end_month='2018-09')
    assert b==build_provider_dossier(**provider_input)
    assert not verify_provider_dossier(b|dict(rows=8))

@pytest.mark.parametrize('part',['counts','locator','scope','hash','duplicate','missing','bad_grain','bad_rule','empty_hypothesis'])
def test_builder_rejects_unverified_inputs(provider_input,part):
    p=deepcopy(provider_input)
    if part=='counts':p['monthly_counts']['2018-09']=151
    elif part=='locator':p['locators'][0]['physical_ordinal']=0
    elif part=='scope':p['scope']['program']='Medicare'
    elif part=='hash':p['source']['sha256']='f'*64
    elif part=='duplicate':p['locators'].append(p['locators'][0])
    elif part=='missing':p['locators'].pop()
    elif part=='bad_grain':p['subject']['role']='servicing'
    elif part=='bad_rule':p['rule']['config_hash']='e'*64
    else:p['hypothesis']=' '
    with pytest.raises((IntegrityFailure,ValueError)):build_provider_dossier(**p)


def test_verification_detects_changed_source_and_corrupt_manifest(provider_input):
    b=build_provider_dossier(**provider_input);source=provider_input['artifact_root'].parent/'original.parquet';original=source.read_bytes()
    source.write_bytes(b'X'+original[1:]);assert not verify_provider_dossier(b)
    source.write_bytes(original)
    path=provider_input['artifact_root']/'objects'/'sha256'/b['manifest_artifact']['sha256'][:2]/b['manifest_artifact']['sha256']
    path.chmod(0o600);path.write_bytes(b'{}');assert not verify_provider_dossier(b)


def reseal(bundle,root):
    """A new valid CAS digest must never substitute for source verification."""
    import hashlib
    from fraud_buster.contracts.identity import canonical_id,canonical_json
    from fraud_buster.storage.artifacts import commit_artifact
    payload={k:v for k,v in bundle.items() if k not in {'dossier_id','bundle_id','manifest_artifact'}}
    path=root.parent/'reseal.json';path.write_bytes(canonical_json(payload))
    return payload|dict(dossier_id=canonical_id('provider_dossier',payload),bundle_id=canonical_id('provider_bundle',payload),manifest_artifact=commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest()))

@pytest.mark.parametrize('part',['extra','version','window','required_scopes','rows','calculation','model','peer'])
def test_resigned_dossier_does_not_bypass_original_semantics(provider_input,part):
    b=build_provider_dossier(**provider_input)
    if part=='extra':b['unsupported_assertion']=True
    elif part=='version':b['contract_version']=2
    elif part=='window':b['window']['start_month']='2017-01'
    elif part=='required_scopes':b['required_scopes']=[]
    elif part=='rows':b['rows']=8
    elif part=='calculation':b['calculation']['baseline_counts'][0]=999
    elif part=='model':b['model_context']=dict(status='qualified',probability=.99)
    else:b['peer_context']=dict(status='qualified',percentile=99)
    assert not verify_provider_dossier(reseal(b,provider_input['artifact_root']))

@pytest.mark.parametrize('part',['uri','symlink_root','symlink_file','size','mapping','duplicate_grain','invalid_count','no_rows'])
def test_original_file_validation_rejects_bad_sources(provider_input,part):
    import hashlib
    import pyarrow as pa
    import pyarrow.parquet as pq
    from fraud_buster.contracts.identity import canonical_id
    p=deepcopy(provider_input);path=p['artifact_root'].parent/'original.parquet'
    if part=='uri':p['source']['uri']='file:///outside/original.parquet'
    elif part=='symlink_root':
        link=path.parent/'link';link.symlink_to(path.parent,target_is_directory=True);p['source']['root']=str(link);p['source']['uri']=(link/path.name).as_uri()
    elif part=='symlink_file':
        other=path.parent/'other.parquet';path.rename(other);path.symlink_to(other)
    elif part=='size':p['source']['bytes']+=1
    elif part=='mapping':p['source']['columns']={}
    elif part=='no_rows':p['subject']['npi']='1111111111'
    else:
        rows=pq.read_table(path).to_pylist()
        if part=='duplicate_grain':rows.append(rows[1])
        else:rows[1]['TOTAL_CLAIM_LINES']=-1
        pq.write_table(pa.Table.from_pylist(rows),path,row_group_size=3)
        digest=hashlib.sha256(path.read_bytes()).hexdigest();p['source'].update(sha256=digest,bytes=path.stat().st_size,revision_id=canonical_id('dataset_revision',dict(dataset_id=p['source']['dataset_id'],artifact_hash=digest)));p['scope']['revision_ids']=[p['source']['revision_id']]
    with pytest.raises((IntegrityFailure,ValueError)):build_provider_dossier(**p)

@pytest.mark.parametrize('part',['semantic_mapping','publisher','program','invalid_npi'])
def test_original_source_cannot_be_relabelled_or_reinterpreted(provider_input,part):
    import hashlib
    import pyarrow as pa
    import pyarrow.parquet as pq
    from fraud_buster.contracts.identity import canonical_id
    p=deepcopy(provider_input);path=p['artifact_root'].parent/'original.parquet'
    if part=='semantic_mapping':
        p['source']['columns']=dict(billing_npi='BILLING_PROVIDER_NPI_NUM',servicing_npi='SERVICING_PROVIDER_NPI_NUM',hcpcs='HCPCS_CODE',service_month='CLAIM_FROM_MONTH',released_lines='TOTAL_PATIENTS')
        p['monthly_counts']={m:17 for m in p['monthly_counts']}
    elif part=='publisher':p['source']['dataset_id']='different-publisher'
    elif part=='program':p['subject']['program']='Medicare';p['scope']['program']='Medicare'
    else:
        rows=pq.read_table(path).to_pylist()
        for row in rows[1:]:row['BILLING_PROVIDER_NPI_NUM']='1111111111'
        pq.write_table(pa.Table.from_pylist(rows),path,row_group_size=3);p['subject']['npi']='1111111111'
    digest=hashlib.sha256(path.read_bytes()).hexdigest();revision=canonical_id('dataset_revision',dict(dataset_id=p['source']['dataset_id'],artifact_hash=digest))
    p['source'].update(sha256=digest,bytes=path.stat().st_size,revision_id=revision);p['scope']['revision_ids']=[revision]
    for loc in p['locators']:
        loc['source_revision_id']=revision;loc['source_row_id']=canonical_id('source_row',dict(revision_id=revision,row_group=loc['row_group'],row_in_group=loc['row_in_group']))
    with pytest.raises((IntegrityFailure,ValueError)):build_provider_dossier(**p)


def test_resigned_comparison_does_not_override_observed_peers(provider_input):
    bundle=build_provider_dossier(**provider_input,include_exhibits=True)
    bundle['peer_context']['complete']=25
    assert not verify_provider_dossier(reseal(bundle,provider_input['artifact_root']))
