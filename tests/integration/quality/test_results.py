"""Exercise immutable quality/catalog records against real PostgreSQL."""
from datetime import date, datetime, timezone
import hashlib
from pathlib import Path
from urllib.parse import unquote, urlsplit

import psycopg
import pytest

from fiscal_sentry.catalog.revisions import register_revision
from fiscal_sentry.catalog.quality import record_quality_results, read_quality_issues
from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.quality.ledger import build_ledger
from fiscal_sentry.quality.eligibility import evaluate_capability
from fiscal_sentry.storage.artifacts import commit_artifact


@pytest.fixture
def assessment(db,tmp_path):
    root=tmp_path/'artifacts'; root.mkdir()
    source=tmp_path/'source'; source.write_bytes(b'fictional source')
    artifact=commit_artifact(source,root,hashlib.sha256(source.read_bytes()).hexdigest())
    revision=register_revision(db,{'dataset_id':'hcpcs','artifact_hash':artifact['sha256'],'artifact_uri':artifact['uri'],
        'observed_bytes':artifact['bytes'],'expected_bytes':artifact['bytes'],'format':'binary','release_label':'fixture',
        'schema_hash':'d'*64,'schema_version':'1','mapping_version':'1','manifest_uri':(root/'fixture.json').as_uri(),
        'integrity_state':'verified','observed_at':datetime(2024,1,1,tzinfo=timezone.utc),'source_dates':{},'scope':{}})
    revision_id=revision['revision_id']
    scope={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','revision_ids':[revision_id],'cohort':'fictional'}
    row={'source_revision_id':revision_id,'source_row_id':canonical_id('source_row',{'revision_id':revision_id,'row_group':0,'row_in_group':0}),
        'row_group':0,'row_in_group':0,'physical_ordinal':0,'dataset':'hcpcs','program':'Medicaid','policy_hash':'b'*64,
        'billing_npi_raw':'1234567893','servicing_npi_raw':'1234567893','hcpcs':'A0001','service_month':date(2024,1,1),
        'released_lines':21,'beneficiaries':11,'amount_status':'nonfinite','flags':['source_amount:nonfinite']}
    policy={'version':'quality-v1','scope':scope,'minimum_lines':11,'minimum_beneficiaries':11,'suppression_basis':'fixture'}
    ledger=build_ledger([row],'count_history',policy)
    decision=evaluate_capability('count_history',{'ledger':ledger},{'version':'decision-v1','expected_scope':scope})
    snapshot='c'*64
    db.execute("INSERT INTO snapshot(snapshot_id,fingerprint,state) VALUES (%s,%s,'building')",(snapshot,'e'*64))
    return root,snapshot,ledger,decision


def test_quality_and_capability_retries_are_immutable(db,assessment):
    root,snapshot,ledger,decision=assessment
    first=record_quality_results(db,snapshot,ledger,decision,root)
    assert record_quality_results(db,snapshot,ledger,decision,root)==first
    assert db.execute('SELECT count(*) FROM quality_result').fetchone()[0]==1
    assert db.execute('SELECT count(*) FROM capability_result').fetchone()[0]==1
    quality=db.execute('SELECT metrics,rowset_uri FROM quality_result').fetchone()
    assert quality[0]['ledger_id']==ledger['ledger_id']
    assert 'row_sets' not in quality[0]
    assert quality[1]==first['source_issue_artifact']['uri']
    stored=db.execute('SELECT payload FROM capability_result').fetchone()[0]
    assert stored==decision
    issue=read_quality_issues(db,first['quality_ids'][0])
    assert issue['status']=='available' and issue['kind']=='source_quality'
    assert 'candidates' not in issue
    for table in ('quality_result','capability_result'):
        with pytest.raises(psycopg.errors.CheckViolation),db.transaction():
            db.execute(f'DELETE FROM {table}')


def test_changed_decision_version_retains_old_result(db,assessment):
    root,snapshot,ledger,decision=assessment
    first=record_quality_results(db,snapshot,ledger,decision,root)
    new=evaluate_capability('count_history',{'ledger':ledger},{'version':'decision-v2','expected_scope':ledger['scope']})
    second=record_quality_results(db,snapshot,ledger,new,root)
    assert first['capability_id']!=second['capability_id']
    assert first['quality_ids']==second['quality_ids']


@pytest.mark.parametrize('money_first',[False,True])
def test_count_and_monetary_assessments_coexist_and_retry(db,assessment,money_first):
    root,snapshot,count_ledger,count_decision=assessment
    scope=count_ledger['scope']
    row=count_ledger['row_sets']['selected']['locators'][0] | {
        'dataset':'hcpcs','program':'Medicaid','policy_hash':'b'*64,'billing_npi_raw':'1234567893',
        'servicing_npi_raw':'1234567893','hcpcs':'A0001','service_month':date(2024,1,1),
        'released_lines':21,'beneficiaries':11,'amount_status':'nonfinite','flags':['source_amount:nonfinite']}
    policy={'version':'quality-v1','scope':scope,'minimum_lines':11,'minimum_beneficiaries':11,'suppression_basis':'fixture'}
    money_ledger=build_ledger([row],'monetary_comparison',policy)
    money_decision=evaluate_capability('monetary_comparison',{'ledger':money_ledger},{'version':'decision-v1','expected_scope':scope})
    assert count_decision['status']=='available' and money_decision['status']=='blocked'
    pairs=[(count_ledger,count_decision),(money_ledger,money_decision)]
    if money_first:
        pairs.reverse()
    first=[record_quality_results(db,snapshot,ledger,decision,root) for ledger,decision in pairs]
    assert db.execute('SELECT count(*) FROM quality_result').fetchone()[0]==2
    assert db.execute('SELECT count(*) FROM capability_result').fetchone()[0]==2
    assert first==[record_quality_results(db,snapshot,ledger,decision,root) for ledger,decision in pairs]


def test_conflicting_quality_key_is_rejected(db,assessment):
    root,snapshot,ledger,decision=assessment
    record_quality_results(db,snapshot,ledger,decision,root)
    # Different check outcomes under the same quality scope/version cannot
    # replace the first immutable assessment.
    changed=dict(ledger); changed['checks']=dict(ledger['checks']) | {'upstream:schema':'failed'}
    changed['result']='failed'
    changed['ledger_id']=canonical_id('quality_ledger',{k:v for k,v in changed.items() if k!='ledger_id'})
    new=evaluate_capability('count_history',{'ledger':changed},{'version':'decision-v2','expected_scope':ledger['scope']})
    with pytest.raises(IntegrityFailure):
        record_quality_results(db,snapshot,changed,new,root)
    assert db.execute('SELECT count(*) FROM quality_result').fetchone()[0]==1


def test_transaction_failure_does_not_publish_catalog_result(db,assessment):
    root,snapshot,ledger,decision=assessment
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        record_quality_results(db,'f'*64,ledger,decision,root)
    assert db.execute('SELECT count(*) FROM quality_result').fetchone()[0]==0
    assert db.execute('SELECT count(*) FROM capability_result').fetchone()[0]==0


def test_missing_issue_artifact_is_unavailable(db,assessment):
    root,snapshot,ledger,decision=assessment
    result=record_quality_results(db,snapshot,ledger,decision,root)
    Path(unquote(urlsplit(result['source_issue_artifact']['uri']).path)).unlink()
    assert read_quality_issues(db,result['quality_ids'][0])['status']=='unavailable'
    assert read_quality_issues(db,999999)['status']=='unavailable'


def test_tampered_decision_is_rejected(db,assessment):
    root,snapshot,ledger,decision=assessment
    with pytest.raises(ValueError):
        record_quality_results(db,snapshot,ledger,decision | {'status':'blocked'},root)
    assert db.execute('SELECT count(*) FROM quality_result').fetchone()[0]==0
