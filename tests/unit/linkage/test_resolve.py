"""Catch invented identity, lost observations and cross-scope exact matches."""
from copy import deepcopy
import hashlib
from pathlib import Path
import pytest
from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.storage.artifacts import commit_artifact
from fiscal_sentry.linkage.resolve import resolve_entities


def store(root, payload):
    path=root/'fixture.json';data=canonical_json(payload);path.write_bytes(data)
    result=commit_artifact(path,root,hashlib.sha256(data).hexdigest());path.unlink()
    return result


def fixture(tmp_path):
    root=tmp_path/'artifacts';root.mkdir()
    scope={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','cohort':'fictional-linkage','revision_ids':['a'*64]}
    config={'contract_version':1,'activation':'fixture','scope':scope,'as_of':'2024-03-01',
            'policy_version':'linkage-fixture-v1','max_records':100,'max_pairs':100}
    def record(label, raw, **changes):
        value={'record_id':canonical_id('fixture_record',{'label':label}), 'source_revision_id':'a'*64,
               'scope':scope,'observed_at':'2024-01-01','npi_raw':raw,'name':None,'address':None,
               'independent_attributes':{},'activation':'fixture'} | changes
        value['evidence']=store(root,value)
        return value
    records=[record('a',' 1234567893 '),record('b','1234567893'),record('c',None)]
    return records,config,root,record


def repin(row, root):
    row['evidence']=store(root,{k:v for k,v in row.items() if k!='evidence'})


def test_npi_only_records_do_not_infer_missing_identity(tmp_path):
    records,config,_,_=fixture(tmp_path)
    original=deepcopy(records)
    result=resolve_entities(records,config)
    assert result['probabilistic_linkage_status']=='blocked'
    assert result['invented_npis']==[]
    assert result['candidate_links'] is None
    assert len(result['exact_links'])==1
    assert result['exact_links'][0]['npi']=='1234567893'
    assert records==original
    assert next(x for x in result['records'] if x['record_id']==records[2]['record_id'])['npi'] is None
    assert next(x for x in result['records'] if x['record_id']==records[2]['record_id'])['npi_status']=='missing'


def test_scope_and_provenance(tmp_path):
    rows,cfg,_,_=fixture(tmp_path)
    result=resolve_entities(rows,cfg)
    assert result['scope']==cfg['scope']
    assert result['exact_links'][0]['observations']==sorted([
        {'record_id':rows[0]['record_id'],'observed_at':'2024-01-01','evidence':rows[0]['evidence']},
        {'record_id':rows[1]['record_id'],'observed_at':'2024-01-01','evidence':rows[1]['evidence']}],key=lambda x:x['record_id'])
    assert next(x for x in result['records'] if x['record_id']==rows[0]['record_id'])['npi_raw']==' 1234567893 '
    assert result['records'][0]['registry_status']=='unresolved'


@pytest.mark.parametrize('change',['empty','duplicate','scope','revision','future','date','budget','extra','tamper'])
def test_invalid_or_missing_input(tmp_path,change):
    rows,cfg,root,_=fixture(tmp_path)
    if change=='empty': rows=[]
    if change=='duplicate': rows.append(deepcopy(rows[0]))
    if change=='scope': rows[0]['scope']=rows[0]['scope']|{'program':'Medicare'}
    if change=='revision': rows[0]['source_revision_id']='b'*64
    if change=='future': rows[0]['observed_at']='2026-01-01'
    if change=='date': rows[0]['observed_at']='2024-01'
    if change=='budget': cfg['max_records']=1
    if change=='extra': cfg['guess_missing_npis']=True
    if change!='empty': repin(rows[0],root)
    if change=='tamper': rows[0]['name']='Changed without evidence'
    with pytest.raises((ValueError,IntegrityFailure)):
        resolve_entities(rows,cfg)


def test_shared_address_never_overrides_contradictory_npis(tmp_path):
    rows,cfg,root,record=fixture(tmp_path)
    rows=[record('x','1234567893',name='Fictional Practice',address='Shared fixture address',independent_attributes={'phone':'fixture-1'}),
          record('y','1999999984',name='Fictional Practice',address='Shared fixture address',independent_attributes={'phone':'fixture-1'}),
          record('z',None,name='Fictional Practice',address='Shared fixture address',independent_attributes={'phone':'fixture-1'})]
    result=resolve_entities(rows,cfg)
    assert result['exact_links']==[]
    assert result['candidate_links'] is None
    assert any(x['reason']=='contradictory_exact_identifiers' for x in result['uncertainty'])
    assert any(x['reason']=='shared_address_not_identity' for x in result['uncertainty'])
    assert result['invented_npis']==[]


def test_changed_names_do_not_break_exact_identity(tmp_path):
    rows,cfg,root,_=fixture(tmp_path)
    rows[0]['name']='Fictional Old Name';rows[1]['name']='Fictional New Name'
    rows[1]['observed_at']='2024-02-01'
    repin(rows[0],root);repin(rows[1],root)
    result=resolve_entities(rows,cfg)
    assert len(result['exact_links'])==1
    assert next(x for x in result['exact_links'][0]['observations'] if x['record_id']==rows[1]['record_id'])['observed_at']=='2024-02-01'
    assert any(x['reason']=='changed_names' for x in result['uncertainty'])


def test_revisions_and_config_change_identity(tmp_path):
    rows,cfg,_,_=fixture(tmp_path)
    result=resolve_entities(rows,cfg)
    assert resolve_entities(list(reversed(rows)),cfg)['resolution_id']==result['resolution_id']
    cfg['policy_version']='linkage-fixture-v2'
    assert resolve_entities(rows,cfg)['resolution_id']!=result['resolution_id']


@pytest.mark.parametrize('raw,status',[('0000000000','placeholder'),('1234567890','check_digit_failed'),('bad','malformed')])
def test_invalid_npis_remain_original_diagnostics(tmp_path,raw,status):
    rows,cfg,root,_=fixture(tmp_path)
    rows[2]['npi_raw']=raw;repin(rows[2],root)
    result=resolve_entities(rows,cfg)
    item=next(x for x in result['records'] if x['record_id']==rows[2]['record_id'])
    assert item['npi_status']==status
    assert item['npi_raw']==raw
    assert len(result['exact_links'])==1
